"""Phase 6 (F3): diary (logging) tests."""

import logging

from fastapi.testclient import TestClient

from app.core.logging_config import get_request_id, new_request_id
from app.main import app

client = TestClient(app, raise_server_exceptions=False)


def test_request_id_is_made_and_changes():
    first = new_request_id()
    assert get_request_id() == first
    second = new_request_id()
    assert second != first


def test_every_response_has_a_request_id_header():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID")


def test_request_line_is_written_without_private_data(caplog):
    secret_question = "my-secret-question-text"
    with caplog.at_level(logging.INFO, logger="app"):
        response = client.post("/chat", json={"question": secret_question})
    # No login, so this is refused - but the diary line is still written.
    assert response.status_code == 401
    assert "/chat" in caplog.text
    assert "status=401" in caplog.text
    assert secret_question not in caplog.text


def test_unexpected_crash_gives_safe_500(caplog):
    @app.get("/boom-test-only")
    def boom():
        raise RuntimeError("private detail that must not leak")

    with caplog.at_level(logging.INFO, logger="app"):
        response = client.get("/boom-test-only")
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    assert "private detail" not in response.text