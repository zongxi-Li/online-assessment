"""Replaceable in-process limiter for invitation registration attempts."""

from collections import defaultdict, deque
from time import monotonic

from app.core.errors import business_error


class RegistrationRateLimiter:
    def __init__(self, limit: int = 10, window_seconds: int = 60):
        self.limit = limit
        self.window_seconds = window_seconds
        self._attempts: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = monotonic()
        attempts = self._attempts[key]
        while attempts and now - attempts[0] >= self.window_seconds:
            attempts.popleft()
        if len(attempts) >= self.limit:
            raise business_error("RATE_LIMITED", "注册尝试过于频繁，请稍后再试", 429)
        attempts.append(now)

    def clear(self) -> None:
        self._attempts.clear()


registration_limiter = RegistrationRateLimiter()
