import math
import threading
import time
from collections import deque

from fastapi import Depends, HTTPException, Request, status

from app.db.models import User
from app.security.auth import get_current_user

WINDOW_SECONDS = 60


class RateLimiter:
    

    def __init__(self, now=time.monotonic):
        self._now = now  
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: int = WINDOW_SECONDS) -> int:
        
        now = self._now()
        cutoff = now - window_seconds
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= limit:
                return max(1, math.ceil(hits[0] + window_seconds - now))
            hits.append(now)
            return 0

    def reset(self) -> None:
        """Forget all hits. Used by tests."""
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def _too_many(retry_after: int) -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        f"Too many requests; try again in {retry_after} seconds",
        headers={"Retry-After": str(retry_after)},
    )


def limit_by_ip(name: str, limit: int, window_seconds: int = WINDOW_SECONDS):
    """Use on routes with no login yet (register, login).

    People are counted by their network address (IP).
    """

    def dependency(request: Request):
        host = request.client.host if request.client else "unknown"
        retry_after = limiter.check(f"{name}:ip:{host}", limit, window_seconds)
        if retry_after:
            raise _too_many(retry_after)

    return dependency


def limit_by_user(name: str, limit: int, window_seconds: int = WINDOW_SECONDS):
    """Use on routes that need login (upload, chat).

    People are counted by their user id, so one user cannot use up
    another user's allowance.
    """

    def dependency(user: User = Depends(get_current_user)):
        retry_after = limiter.check(f"{name}:user:{user.id}", limit, window_seconds)
        if retry_after:
            raise _too_many(retry_after)

    return dependency