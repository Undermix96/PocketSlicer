"""Single-user login rules (D52): credential check, login lock and sessions. No I/O.

Sessions live in memory with random tokens, so a restart logs everyone out (and ends the
sessions of an old password). Times come from the caller's clock.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

SESSION_LIFETIME = timedelta(days=30)
MAX_SESSIONS = 50
FREE_FAILURES = 5
FIRST_LOCK = timedelta(seconds=30)
MAX_LOCK = timedelta(minutes=15)


def _digest(value: str) -> bytes:
    # Equal-length inputs for compare_digest, whatever the lengths of the typed values.
    return hashlib.sha256(value.encode("utf-8", "surrogatepass")).digest()


def credentials_match(username: str, password: str, given_user: str, given_password: str) -> bool:
    """Constant-time check of both values; both are always compared."""
    user_ok = hmac.compare_digest(_digest(username), _digest(given_user))
    password_ok = hmac.compare_digest(_digest(password), _digest(given_password))
    return user_ok & password_ok


class LoginLock:
    """Global lock after repeated failures (D52): five free, then 30 s doubling up to 15 min."""

    def __init__(self) -> None:
        self._failures = 0
        self._until: datetime | None = None

    def remaining(self, now: datetime) -> timedelta:
        """Time left before the next attempt is allowed (zero when open)."""
        if self._until is None or now >= self._until:
            return timedelta(0)
        return self._until - now

    def failed(self, now: datetime) -> None:
        self._failures += 1
        extra = self._failures - FREE_FAILURES
        if extra > 0:
            lock = min(FIRST_LOCK * (2 ** min(extra - 1, 20)), MAX_LOCK)
            self._until = now + lock

    def succeeded(self) -> None:
        self._failures = 0
        self._until = None


class Sessions:
    """Random session tokens with an expiry; the oldest goes when too many are open."""

    def __init__(self) -> None:
        self._expiry: dict[str, datetime] = {}

    def create(self, now: datetime) -> str:
        self._expiry = {t: e for t, e in self._expiry.items() if e > now}
        while len(self._expiry) >= MAX_SESSIONS:
            oldest = min(self._expiry, key=self._expiry.__getitem__)
            del self._expiry[oldest]
        token = secrets.token_urlsafe(32)
        self._expiry[token] = now + SESSION_LIFETIME
        return token

    def valid(self, token: str | None, now: datetime) -> bool:
        if not token:
            return False
        expiry = self._expiry.get(token)
        if expiry is None:
            return False
        if expiry <= now:
            del self._expiry[token]
            return False
        return True

    def end(self, token: str | None) -> None:
        if token:
            self._expiry.pop(token, None)

    def __len__(self) -> int:
        return len(self._expiry)
