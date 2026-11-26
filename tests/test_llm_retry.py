"""Phase 6 (F1): retry behaviour of llm_client.complete. LLM is faked."""

import httpx
import pytest

from app.services import llm_client


class FakeResponse:
    def __init__(self, status_code=200, content="hello", headers=None):
        self.status_code = status_code
        self.headers = headers or {}
        self._content = content

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


class FakeClient:
    """Plays back a list of results: a FakeResponse or an exception."""

    def __init__(self, results, counter):
        self._results = results
        self._counter = counter

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, json=None):
        self._counter["calls"] += 1
        result = self._results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture
def fake(monkeypatch):
    counter = {"calls": 0}
    monkeypatch.setattr(llm_client.settings, "llm_api_key", "test-key")
    monkeypatch.setattr(llm_client, "_wait", lambda seconds: None)

    def install(results):
        client = FakeClient(list(results), counter)
        monkeypatch.setattr(llm_client, "_client", lambda timeout: client)
        return counter

    return install


def test_success_first_try(fake):
    counter = fake([FakeResponse(200, "hi")])
    assert llm_client.complete([{"role": "user", "content": "x"}]) == "hi"
    assert counter["calls"] == 1


def test_429_then_success(fake):
    counter = fake([FakeResponse(429), FakeResponse(200, "hi")])
    assert llm_client.complete([{"role": "user", "content": "x"}]) == "hi"
    assert counter["calls"] == 2


def test_timeout_then_success(fake):
    counter = fake([httpx.ConnectTimeout("slow"), FakeResponse(200, "hi")])
    assert llm_client.complete([{"role": "user", "content": "x"}]) == "hi"
    assert counter["calls"] == 2


def test_500_three_times_gives_unavailable(fake):
    counter = fake([FakeResponse(500), FakeResponse(500), FakeResponse(500)])
    with pytest.raises(llm_client.LLMUnavailable):
        llm_client.complete([{"role": "user", "content": "x"}])
    assert counter["calls"] == 3


def test_401_not_retried(fake):
    counter = fake([FakeResponse(401)])
    with pytest.raises(llm_client.LLMNotConfigured):
        llm_client.complete([{"role": "user", "content": "x"}])
    assert counter["calls"] == 1


def test_400_not_retried(fake):
    counter = fake([FakeResponse(400)])
    with pytest.raises(llm_client.LLMBadResponse):
        llm_client.complete([{"role": "user", "content": "x"}])
    assert counter["calls"] == 1
