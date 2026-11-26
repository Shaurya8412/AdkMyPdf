import httpx
import pytest

from app.core.config import settings
from app.services import llm_client

MESSAGES = [{"role": "user", "content": "hi"}]


def use_handler(monkeypatch, handler):
    """Route the client's HTTP calls to `handler` instead of the network."""
    monkeypatch.setattr(settings, "llm_api_key", "test-key")

    def factory(timeout = None):
        return httpx.Client(
            base_url="https://llm.test/v1",
            transport=httpx.MockTransport(handler),
            headers={"Authorization": "Bearer test-key"},
        )

    monkeypatch.setattr(llm_client, "_client", factory)


def ok(content="Answer [1]"):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_success_sends_expected_request_and_returns_text(monkeypatch):
    seen = {}

    def handler(request: httpx.Request):
        seen["path"] = request.url.path
        seen["auth"] = request.headers["authorization"]
        seen["body"] = request.read().decode()
        return ok("  Hello [1]  ")

    use_handler(monkeypatch, handler)
    assert llm_client.complete(MESSAGES) == "Hello [1]"
    assert seen["path"] == "/v1/chat/completions"
    assert seen["auth"] == "Bearer test-key"
    assert settings.llm_model in seen["body"] and '"hi"' in seen["body"]


def test_missing_key_raises_not_configured():
    with pytest.raises(llm_client.LLMNotConfigured):
        llm_client.complete(MESSAGES)


@pytest.mark.parametrize("status_code", [401, 403])
def test_rejected_credentials_map_to_not_configured(monkeypatch, status_code):
    use_handler(monkeypatch, lambda r: httpx.Response(status_code))
    with pytest.raises(llm_client.LLMNotConfigured):
        llm_client.complete(MESSAGES)


@pytest.mark.parametrize("status_code", [429, 500, 503])
def test_rate_limit_and_server_errors_map_to_unavailable(monkeypatch, status_code):
    use_handler(monkeypatch, lambda r: httpx.Response(status_code))
    with pytest.raises(llm_client.LLMUnavailable):
        llm_client.complete(MESSAGES)


def test_client_error_maps_to_bad_response(monkeypatch):
    use_handler(
        monkeypatch,
        lambda r: httpx.Response(400, json={"error": {"message": "bad parameter"}}),
    )
    with pytest.raises(llm_client.LLMBadResponse):
        llm_client.complete(MESSAGES)


def test_timeout_maps_to_timeout(monkeypatch):
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    use_handler(monkeypatch, handler)
    with pytest.raises(llm_client.LLMTimeout):
        llm_client.complete(MESSAGES)


def test_connection_failure_maps_to_unavailable(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    use_handler(monkeypatch, handler)
    with pytest.raises(llm_client.LLMUnavailable):
        llm_client.complete(MESSAGES)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={}),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json={"choices": [{"message": {"content": None}}]}),
        httpx.Response(200, json={"choices": [{"message": {"content": "   "}}]}),
    ],
)
def test_malformed_or_empty_responses_map_to_bad_response(monkeypatch, response):
    use_handler(monkeypatch, lambda r: response)
    with pytest.raises(llm_client.LLMBadResponse):
        llm_client.complete(MESSAGES)