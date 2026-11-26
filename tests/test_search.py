import pymupdf
import pytest

from app.core.config import settings
from app.db.models import Document
from app.services import embeddings, vector_store

PASSWORD = "correct-horse-battery"
PAGES = [
    "Mitochondria produce energy for the cell.",
    "The treaty of Versailles ended the war.",
    "Photosynthesis happens in chloroplasts.",
]


def make_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=9)
    data = doc.tobytes()
    doc.close()
    return data


def auth(client, email):
    client.post("/auth/register", json={"email": email, "password": PASSWORD})
    token = client.post(
        "/auth/login", data={"username": email, "password": PASSWORD}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def upload(client, headers, pages=PAGES):
    r = client.post(
        "/documents",
        headers=headers,
        files={"file": ("t.pdf", make_pdf(pages), "application/pdf")},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def search(client, headers, query, **extra):
    return client.post("/search", headers=headers, json={"query": query, **extra})


def test_search_returns_best_chunk_with_page_and_sorted_scores(client):
    h = auth(client, "a@example.com")
    doc_id = upload(client, h)
    r = search(client, h, "treaty Versailles", top_k=3)
    assert r.status_code == 200
    results = r.json()["results"]
    assert results[0]["page_number"] == 2
    assert results[0]["document_id"] == doc_id and results[0]["filename"] == "t.pdf"
    assert "Versailles" in results[0]["text"]
    scores = [x["score"] for x in results]
    assert scores == sorted(scores, reverse=True) and scores[0] > 0


def test_top_k_limits_results(client):
    h = auth(client, "a@example.com")
    upload(client, h)
    assert len(search(client, h, "the", top_k=1).json()["results"]) == 1


def test_document_id_restricts_search_to_that_document(client):
    h = auth(client, "a@example.com")
    first = upload(client, h, ["alpha apple"])
    second = upload(client, h, ["alpha banana"])
    both = search(client, h, "alpha", top_k=5).json()["results"]
    assert {r["document_id"] for r in both} == {first, second}
    only = search(client, h, "alpha", top_k=5, document_id=second).json()["results"]
    assert {r["document_id"] for r in only} == {second}


def test_search_merges_documents_by_score(client):
    h = auth(client, "a@example.com")
    upload(client, h, ["alpha beta gamma delta"])
    best = upload(client, h, ["alpha"])
    top = search(client, h, "alpha", top_k=2).json()["results"][0]
    assert top["document_id"] == best  # the exact-match chunk scores higher


def test_users_cannot_search_each_others_documents(client):
    a = auth(client, "a@example.com")
    b = auth(client, "b@example.com")
    doc_id = upload(client, a)
    assert search(client, b, "treaty", document_id=doc_id).status_code == 404
    assert search(client, b, "treaty").json()["results"] == []
    assert len(search(client, a, "treaty").json()["results"]) > 0

def test_search_requires_authentication(client):
    assert client.post("/search", json={"query": "x"}).status_code == 401


@pytest.mark.parametrize(
    "body", [{"query": ""}, {"query": "   "}, {"query": "x", "top_k": 0}, {"query": "x", "top_k": 21}]
)
def test_invalid_search_requests_are_422(client, body):
    h = auth(client, "a@example.com")
    assert client.post("/search", headers=h, json=body).status_code == 422


def test_search_without_documents_is_empty_not_an_error(client):
    h = auth(client, "a@example.com")
    r = search(client, h, "anything")
    assert r.status_code == 200 and r.json()["results"] == []


def test_weak_results_are_filtered_by_min_score(client, monkeypatch):
    monkeypatch.setattr(settings, "min_score", 0.3)
    h = auth(client, "a@example.com")
    upload(client, h)
    assert search(client, h, "zzzz qqqq").json()["results"] == []  # no shared words
    assert len(search(client, h, "chloroplasts").json()["results"]) == 1  # real match


def test_delete_removes_the_index_file(client):
    h = auth(client, "a@example.com")
    doc_id = upload(client, h)
    assert vector_store.index_path(doc_id).exists()
    assert client.delete(f"/documents/{doc_id}", headers=h).status_code == 204
    assert not vector_store.index_path(doc_id).exists()


def test_embedding_failure_saves_nothing(client, monkeypatch):
    def boom(texts):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(embeddings, "embed_texts", boom)
    h = auth(client, "a@example.com")
    r = client.post(
        "/documents",
        headers=h,
        files={"file": ("t.pdf", make_pdf(PAGES), "application/pdf")},
    )
    assert r.status_code == 503
    assert client.get("/documents", headers=h).json() == []
    assert list(settings.upload_dir.rglob("*.pdf")) == []
    assert not settings.index_dir.exists() or list(settings.index_dir.iterdir()) == []


def test_document_from_a_different_model_is_skipped_not_searched(client, testing_session):
    h = auth(client, "a@example.com")
    doc_id = upload(client, h)
    with testing_session() as db:
        db.get(Document, doc_id).embedding_model = "some-other-model"
        db.commit()
    body = search(client, h, "treaty").json()
    assert body["results"] == [] and body["skipped_document_ids"] == [doc_id]


@pytest.mark.slow
def test_real_model_ranks_the_semantically_related_page_first(client):
    h = auth(client, "a@example.com")
    upload(client, h, [
        "The cat slept on the warm windowsill all afternoon.",
        "Quarterly revenue grew by ten percent after the product launch.",
    ])
    top = search(client, h, "financial growth of the company", top_k=2).json()["results"][0]
    assert top["page_number"] == 2