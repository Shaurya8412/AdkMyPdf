import pytest
from sqlalchemy import select

from app.db.models import Chunk, Document, User
from app.services import llm_client, retrieval

PASSWORD = "correct-horse-battery"


def make_doc(db, owner_id: int, chunks: list[tuple[int, str]]) -> int:
    """chunks: [(page_number, text)], stored with chunk_index 0, 1, 2, ..."""
    doc = Document(
        owner_id=owner_id,
        original_filename="d.pdf",
        stored_filename="s.pdf",
        size_bytes=1,
        page_count=3,
        chunk_count=len(chunks),
    )
    doc.chunks = [
        Chunk(chunk_index=i, page_number=page, text=text)
        for i, (page, text) in enumerate(chunks)
    ]
    db.add(doc)
    db.commit()
    return doc.id


def hit(doc_id: int, index: int, page: int, score: float = 0.5) -> dict:
    return {
        "document_id": doc_id,
        "filename": "d.pdf",
        "chunk_index": index,
        "page_number": page,
        "score": score,
        "text": f"chunk {index}",
    }


@pytest.fixture()
def doc(testing_session):
    with testing_session() as db:
        user = User(email="u@example.com", hashed_password="x")
        db.add(user)
        db.flush()
        doc_id = make_doc(db, user.id, [(1, "chunk 0"), (1, "chunk 1"), (2, "chunk 2"), (3, "chunk 3")])
    return testing_session, doc_id


def test_next_chunk_is_added_after_a_match(doc):
    session, doc_id = doc
    with session() as db:
        out = retrieval.with_neighbors(db, [hit(doc_id, 0, 1)], 3)
    assert [r["chunk_index"] for r in out] == [0, 1]
    assert out[1]["is_neighbor"] is True and out[1]["score"] is None
    assert out[1]["text"] == "chunk 1" and out[1]["filename"] == "d.pdf"


def test_last_chunk_has_no_neighbor(doc):
    session, doc_id = doc
    with session() as db:
        out = retrieval.with_neighbors(db, [hit(doc_id, 3, 3)], 3)
    assert [r["chunk_index"] for r in out] == [3]


def test_a_neighbor_that_was_also_retrieved_keeps_its_score_and_is_not_duplicated(doc):
    session, doc_id = doc
    results = [hit(doc_id, 0, 1, 0.9), hit(doc_id, 1, 1, 0.8)]
    with session() as db:
        out = retrieval.with_neighbors(db, results, 3)
    assert [r["chunk_index"] for r in out] == [0, 1, 2]  
    assert out[1]["score"] == 0.8 and not out[1].get("is_neighbor")


def test_only_the_best_n_matches_are_expanded(doc):
    session, doc_id = doc
    results = [hit(doc_id, 0, 1), hit(doc_id, 2, 2)]
    with session() as db:
        out = retrieval.with_neighbors(db, results, 1)
    
    assert [r["chunk_index"] for r in out] == [0, 1, 2]


def test_zero_expansion_changes_nothing(doc):
    session, doc_id = doc
    results = [hit(doc_id, 0, 1)]
    with session() as db:
        assert retrieval.with_neighbors(db, results, 0) == results


def test_a_neighbor_on_the_next_page_reports_its_own_page(doc):
    session, doc_id = doc
    with session() as db:
        out = retrieval.with_neighbors(db, [hit(doc_id, 1, 1)], 3)
    assert out[1]["chunk_index"] == 2 and out[1]["page_number"] == 2


def test_chat_gives_the_model_the_chunk_after_the_best_match(client, testing_session, monkeypatch):
    client.post("/auth/register", json={"email": "a@example.com", "password": PASSWORD})
    token = client.post(
        "/auth/login", data={"username": "a@example.com", "password": PASSWORD}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    first = "Three specialist agents then score every listing. The Budget Agent combines"
    second = "The Location Agent scores commute. The Safety Agent applies a checklist."
    with testing_session() as db:
        owner = db.scalar(select(User))
        doc_id = make_doc(db, owner.id, [(6, first), (6, second)])

    def fake_retrieve(db, documents, query_vector, top_k, min_score):
        
        match = {
            "document_id": doc_id, "filename": "d.pdf", "chunk_index": 0,
            "page_number": 6, "score": 0.6, "text": first,
        }
        return [match], []

    sent = {}

    def fake_complete(messages):
        sent["user"] = messages[1]["content"]
        return "Budget, Location and Safety [1][2]."

    monkeypatch.setattr(retrieval, "retrieve", fake_retrieve)
    monkeypatch.setattr(llm_client, "complete", fake_complete)

    r = client.post(
        "/chat",
        headers=headers,
        json={"question": "Which three specialist agent roles?", "document_id": doc_id},
    )
    assert r.status_code == 200
    body = r.json()
    assert "Safety Agent" in sent["user"] 
    assert body["grounded"] is True
    assert [(s["chunk_index"], s["is_neighbor"], s["score"]) for s in body["sources"]] == [
        (0, False, 0.6),
        (1, True, None),
    ]