import pymupdf
import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.db.models import Chunk

PASSWORD = "correct-horse-battery"


def make_pdf(pages: list[str], **save_kwargs) -> bytes:
    """Build a small real PDF in memory; an empty string makes a blank page."""
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=9)
    data = doc.tobytes(**save_kwargs)
    doc.close()
    return data


def auth(client, email):
    client.post("/auth/register", json={"email": email, "password": PASSWORD})
    token = client.post(
        "/auth/login", data={"username": email, "password": PASSWORD}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def upload(client, headers, data, name="test.pdf"):
    return client.post(
        "/documents", headers=headers, files={"file": (name, data, "application/pdf")}
    )


def stored_files():
    return list(settings.upload_dir.rglob("*.pdf"))


def test_upload_records_pages_and_chunks(client):
    h = auth(client, "a@example.com")
    r = upload(client, h, make_pdf(["Alpha page one text.", "Beta page two text."]))
    assert r.status_code == 201
    body = r.json()
    assert body["page_count"] == 2 and body["chunk_count"] == 2
    assert body["original_filename"] == "test.pdf" and body["status"] == "ready"
    chunks = client.get(f"/documents/{body['id']}/chunks", headers=h).json()
    assert [c["page_number"] for c in chunks] == [1, 2]
    assert "Alpha" in chunks[0]["text"] and "Beta" in chunks[1]["text"]
    assert len(stored_files()) == 1


def test_long_page_is_split_into_bounded_chunks_on_one_page(client):
    h = auth(client, "a@example.com")
    text = " ".join(f"word{i}" for i in range(400))  # roughly 3000 characters
    body = upload(client, h, make_pdf([text])).json()
    chunks = client.get(f"/documents/{body['id']}/chunks", headers=h).json()
    assert len(chunks) >= 3
    assert all(c["page_number"] == 1 for c in chunks)
    assert all(len(c["text"]) <= settings.chunk_size for c in chunks)
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks)))


def test_blank_pages_are_skipped_but_counted(client):
    h = auth(client, "a@example.com")
    body = upload(client, h, make_pdf(["First page.", "", "Third page."])).json()
    assert body["page_count"] == 3
    chunks = client.get(f"/documents/{body['id']}/chunks", headers=h).json()
    assert [c["page_number"] for c in chunks] == [1, 3]


@pytest.mark.parametrize(
    "data,expected_status",
    [
        (b"", 422),  # empty
        (b"just some text, not a pdf", 415),  # wrong signature
        (b"%PDF-1.4 this is corrupt", 422),  # right signature, unreadable
    ],
)
def test_invalid_uploads_are_rejected_and_cleaned_up(client, data, expected_status):
    h = auth(client, "a@example.com")
    assert upload(client, h, data).status_code == expected_status
    assert stored_files() == []


def test_oversized_upload_is_rejected(client, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_mb", 1)
    h = auth(client, "a@example.com")
    r = upload(client, h, b"%PDF-1.4\n" + b"0" * (1024 * 1024 + 1))
    assert r.status_code == 413
    assert stored_files() == []


def test_pdf_without_text_is_rejected_with_clear_message(client):
    h = auth(client, "a@example.com")
    r = upload(client, h, make_pdf([""]))
    assert r.status_code == 422
    assert "extractable text" in r.json()["detail"]
    assert stored_files() == []


def test_too_many_pages_is_rejected(client, monkeypatch):
    monkeypatch.setattr(settings, "max_pdf_pages", 2)
    h = auth(client, "a@example.com")
    r = upload(client, h, make_pdf(["a", "b", "c"]))
    assert r.status_code == 422
    assert "pages" in r.json()["detail"]


def test_password_protected_pdf_is_rejected(client):
    data = make_pdf(
        ["secret"],
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw="user",
        owner_pw="owner",
    )
    r = upload(client, auth(client, "a@example.com"), data)
    assert r.status_code == 422
    assert "password" in r.json()["detail"].lower()


def test_endpoints_require_authentication(client):
    assert client.get("/documents").status_code == 401
    assert client.get("/documents/1").status_code == 401
    r = client.post("/documents", files={"file": ("a.pdf", b"x", "application/pdf")})
    assert r.status_code == 401


def test_users_cannot_access_each_others_documents(client):
    a = auth(client, "a@example.com")
    b = auth(client, "b@example.com")
    doc_id = upload(client, a, make_pdf(["Private text."])).json()["id"]

    assert client.get(f"/documents/{doc_id}", headers=b).status_code == 404
    assert client.get(f"/documents/{doc_id}/chunks", headers=b).status_code == 404
    assert client.delete(f"/documents/{doc_id}", headers=b).status_code == 404
    assert client.get("/documents", headers=b).json() == []

    assert client.get(f"/documents/{doc_id}", headers=a).status_code == 200
    assert len(client.get("/documents", headers=a).json()) == 1


def test_delete_removes_document_chunks_and_file(client, testing_session):
    h = auth(client, "a@example.com")
    doc_id = upload(client, h, make_pdf(["Some text."])).json()["id"]
    assert len(stored_files()) == 1

    assert client.delete(f"/documents/{doc_id}", headers=h).status_code == 204
    assert client.get(f"/documents/{doc_id}", headers=h).status_code == 404
    assert stored_files() == []
    with testing_session() as db:
        assert db.scalar(select(func.count()).select_from(Chunk)) == 0


def test_client_filename_is_never_used_as_storage_path(client):
    h = auth(client, "a@example.com")
    r = upload(client, h, make_pdf(["Text."]), name="../../evil.pdf")
    assert r.status_code == 201
    files = stored_files()
    assert len(files) == 1
    assert files[0].stem != "evil" and len(files[0].stem) == 32  # random uuid hex
    assert files[0].is_relative_to(settings.upload_dir)