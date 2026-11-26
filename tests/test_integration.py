import pytest

try:
    import pymupdf as fitz
except ImportError:  
    import fitz

from app.services import llm_client, vector_store

PASSWORD = "test-password-123"


def make_pdf_bytes(pages: list[str]) -> bytes:
    """Make a small real PDF, one given text per page."""
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_text((72, 72), text)
    return doc.tobytes()


def register_and_login(client, email: str) -> dict:
    """Register a user and return the login headers for them."""
    response = client.post(
        "/auth/register", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 201
    response = client.post(
        "/auth/login", data={"username": email, "password": PASSWORD}
    )
    assert response.status_code == 200
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def upload_pdf(client, headers, pages: list[str]) -> dict:
    response = client.post(
        "/documents",
        files={"file": ("test.pdf", make_pdf_bytes(pages), "application/pdf")},
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()


def test_full_journey_register_upload_search_chat_delete(client, monkeypatch):
    # Register, duplicate register, wrong password, then a good login.
    response = client.post(
        "/auth/register",
        json={"email": "a@example.com", "password": PASSWORD},
    )
    assert response.status_code == 201
    response = client.post(
        "/auth/register",
        json={"email": "a@example.com", "password": PASSWORD},
    )
    assert response.status_code == 409
    response = client.post(
        "/auth/login",
        data={"username": "a@example.com", "password": "wrong-password"},
    )
    assert response.status_code == 401
    response = client.post(
        "/auth/login", data={"username": "a@example.com", "password": PASSWORD}
    )
    assert response.status_code == 200
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}

    response = client.get("/auth/me", headers=headers)
    assert response.status_code == 200
    assert response.json()["email"] == "a@example.com"

    document = upload_pdf(
        client, headers, ["The capital of France is Paris and Paris is in Europe."]
    )
    assert document["chunk_count"] >= 1
    doc_id = document["id"]

    response = client.get("/documents", headers=headers)
    assert [d["id"] for d in response.json()] == [doc_id]
    response = client.get(f"/documents/{doc_id}", headers=headers)
    assert response.status_code == 200
    response = client.get(f"/documents/{doc_id}/chunks", headers=headers)
    assert response.status_code == 200
    assert len(response.json()) >= 1
    assert response.json()[0]["page_number"] == 1

    response = client.post(
        "/search",
        json={"query": "What is the capital of France?"},
        headers=headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["skipped_document_ids"] == []
    assert len(body["results"]) >= 1
    top = body["results"][0]
    assert top["document_id"] == doc_id
    assert top["page_number"] == 1
    assert top["score"] >= 0.25
    assert "Paris" in top["text"]

    monkeypatch.setattr(
        llm_client,
        "complete",
        lambda messages: "The capital of France is Paris [1]",
    )
    response = client.post(
        "/chat",
        json={"question": "What is the capital of France?"},
        headers=headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["grounded"] is True
    assert body["sources"][0]["page_number"] == 1

    # Delete, and it is gone.
    response = client.delete(f"/documents/{doc_id}", headers=headers)
    assert response.status_code == 204
    response = client.get(f"/documents/{doc_id}", headers=headers)
    assert response.status_code == 404


def test_other_users_document_is_invisible(client):
    headers_a = register_and_login(client, "owner@example.com")
    document = upload_pdf(client, headers_a, ["Secret notes about Paris."])
    headers_b = register_and_login(client, "other@example.com")

    response = client.get(f"/documents/{document['id']}", headers=headers_b)
    assert response.status_code == 404
    response = client.post(
        "/search",
        json={"query": "notes", "document_id": document["id"]},
        headers=headers_b,
    )
    assert response.status_code == 404
    response = client.post(
        "/chat",
        json={
            "question": "What do the notes say?",
            "document_id": document["id"],
        },
        headers=headers_b,
    )
    assert response.status_code == 404


def test_upload_rejects_a_non_pdf(client):
    headers = register_and_login(client, "u@example.com")
    response = client.post(
        "/documents",
        files={"file": ("notes.txt", b"just some text", "text/plain")},
        headers=headers,
    )
    assert response.status_code == 415


def test_chat_with_no_documents_asks_for_an_upload_first(client):
    headers = register_and_login(client, "empty@example.com")
    response = client.post(
        "/chat", json={"question": "Anything at all?"}, headers=headers
    )
    assert response.status_code == 200
    assert response.json()["grounded"] is False


def test_search_with_no_documents_returns_empty_results(client):
    headers = register_and_login(client, "none@example.com")
    response = client.post(
        "/search", json={"query": "Anything at all?"}, headers=headers
    )
    assert response.status_code == 200
    assert response.json()["results"] == []
    assert response.json()["skipped_document_ids"] == []


def test_off_topic_question_is_refused_and_llm_is_not_called(client, monkeypatch):
    headers = register_and_login(client, "o@example.com")
    upload_pdf(client, headers, ["The capital of France is Paris."])

    def forbidden_complete(messages):
        raise AssertionError("LLM must not be called without evidence")

    monkeypatch.setattr(llm_client, "complete", forbidden_complete)
    response = client.post(
        "/chat",
        json={"question": "How do rockets reach the moon?"},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["grounded"] is False
    assert response.json()["sources"] == []


def test_missing_index_file_means_document_is_skipped(client):
    headers = register_and_login(client, "m@example.com")
    document = upload_pdf(client, headers, ["The capital of France is Paris."])

    index_file = vector_store.index_path(document["id"])
    assert index_file.exists()
    index_file.unlink()

    response = client.post(
        "/search",
        json={"query": "What is the capital of France?"},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["results"] == []
    assert document["id"] in response.json()["skipped_document_ids"]

    
    response = client.post(
        "/chat",
        json={"question": "What is the capital of France?"},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["grounded"] is False
    assert document["id"] in response.json()["skipped_document_ids"]


def test_health_and_ready(client):
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200