try:
    import pymupdf as fitz
except ImportError:
    import fitz

from app.core.config import Settings, settings

PASSWORD = "test-password-123"


def make_pdf_bytes(page_count: int) -> bytes:
    doc = fitz.open()
    for i in range(page_count):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {i + 1} talks about Paris.")
    return doc.tobytes()


def register_and_login(client, email: str) -> dict:
    assert client.post(
        "/auth/register", json={"email": email, "password": PASSWORD}
    ).status_code == 201
    response = client.post(
        "/auth/login", data={"username": email, "password": PASSWORD}
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_default_page_limit_is_150():
    assert Settings.model_fields["max_pdf_pages"].default == 150


def test_pdf_over_the_limit_is_refused(client, monkeypatch):
    headers = register_and_login(client, "big@example.com")
    monkeypatch.setattr(settings, "max_pdf_pages", 2)
    response = client.post(
        "/documents",
        files={"file": ("big.pdf", make_pdf_bytes(3), "application/pdf")},
        headers=headers,
    )
    assert response.status_code == 422


def test_pdf_at_the_limit_is_accepted(client, monkeypatch):
    headers = register_and_login(client, "ok@example.com")
    monkeypatch.setattr(settings, "max_pdf_pages", 2)
    response = client.post(
        "/documents",
        files={"file": ("ok.pdf", make_pdf_bytes(2), "application/pdf")},
        headers=headers,
    )
    assert response.status_code == 201
    assert response.json()["page_count"] == 2