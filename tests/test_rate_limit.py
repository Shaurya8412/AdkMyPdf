"""Phase 6 (F2): usage limit tests. No network, no database."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core import rate_limit
from app.core.rate_limit import RateLimiter, limit_by_ip, limit_by_user


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_allows_up_to_the_limit_then_blocks():
    clock = FakeClock()
    limiter = RateLimiter(now=clock)
    assert limiter.check("k", 3) == 0
    assert limiter.check("k", 3) == 0
    assert limiter.check("k", 3) == 0
    assert limiter.check("k", 3) > 0  # 4th hit is too many


def test_different_keys_are_counted_separately():
    limiter = RateLimiter(now=FakeClock())
    assert limiter.check("a", 1) == 0
    assert limiter.check("a", 1) > 0
    assert limiter.check("b", 1) == 0  # other person is not blocked


def test_old_hits_stop_counting_after_the_window():
    clock = FakeClock()
    limiter = RateLimiter(now=clock)
    assert limiter.check("k", 1, window_seconds=60) == 0
    assert limiter.check("k", 1, window_seconds=60) > 0
    clock.t += 61  # one minute passes
    assert limiter.check("k", 1, window_seconds=60) == 0


@pytest.fixture(autouse=True)
def clean_limiter():
    rate_limit.limiter.reset()
    yield
    rate_limit.limiter.reset()


def _fake_request(host="1.2.3.4"):
    return SimpleNamespace(client=SimpleNamespace(host=host))


def test_limit_by_ip_blocks_after_the_limit():
    dependency = limit_by_ip("login", 2)
    dependency(request=_fake_request())
    dependency(request=_fake_request())
    with pytest.raises(HTTPException) as exc:
        dependency(request=_fake_request())
    assert exc.value.status_code == 429
    assert "Retry-After" in exc.value.headers


def test_limit_by_user_counts_each_user_separately():
    dependency = limit_by_user("chat", 1)
    user1 = SimpleNamespace(id=1)
    user2 = SimpleNamespace(id=2)
    dependency(user=user1)
    with pytest.raises(HTTPException):
        dependency(user=user1)
    dependency(user=user2)  # a different user is still allowed