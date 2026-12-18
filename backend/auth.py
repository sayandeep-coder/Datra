"""Single-administrator authentication. No users table, registration, roles or profiles.

* One configured password hash (ADMIN_PASSWORD_HASH, PBKDF2-HMAC-SHA256; create with `python -m scripts.hash_admin_password`).
* Login issues a random session id kept SERVER-SIDE (in memory, short TTL) and sent only in a signed, HttpOnly cookie.
  A per-session CSRF token must accompany every cookie-authenticated mutation (header X-CSRF-Token).
* Login attempts are throttled per client address; logout destroys the server-side session. Tokens never appear in URLs.
Sessions live in process memory: a restart signs the admin out (documented; run a single worker).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from typing import Optional

ITERATIONS = 600_000
COOKIE_NAME = "datra_session"


def hash_password(password: str, iterations: int = ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iters, salt_b64, dk_b64 = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), base64.b64decode(salt_b64), int(iters))
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except Exception:
        return False


class RateLimiter:
    """Sliding-window limiter keyed by string. `hit` records and returns False when over the limit."""

    def __init__(self, limit: int, window_s: float, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window_s, clock
        self._hits: dict = defaultdict(deque)
        self._lock = threading.Lock()

    def _trim(self, q: deque, now: float) -> None:
        while q and now - q[0] > self.window:
            q.popleft()

    def allowed(self, key: str) -> bool:
        with self._lock:
            q = self._hits[key]
            self._trim(q, self.clock())
            return len(q) < self.limit

    def hit(self, key: str) -> bool:
        with self._lock:
            now = self.clock()
            q = self._hits[key]
            self._trim(q, now)
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True

    def retry_after(self, key: str) -> int:
        with self._lock:
            q = self._hits[key]
            return max(1, int(self.window - (self.clock() - q[0]))) if q else 1

    def clear(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)


class AuthService:
    def __init__(self, password_hash: str, secret: str, ttl_s: int, login_limiter: RateLimiter, clock=time.time, username: str = ""):
        self.username = username
        self.password_hash, self._secret, self.ttl, self.limiter, self.clock = password_hash, secret.encode(), ttl_s, login_limiter, clock
        self._sessions: dict = {}  # sid -> (expires_at, csrf)
        self._lock = threading.Lock()

    @property
    def configured(self) -> bool:
        return bool(self.password_hash) and len(self._secret) >= 32

    def _sign(self, sid: str) -> str:
        return hmac.new(self._secret, sid.encode(), hashlib.sha256).hexdigest()[:40]

    def login(self, password: str, username: str = "") -> Optional[tuple]:
        # Always check both (no early exit) so timing does not reveal which part was wrong.
        user_ok = hmac.compare_digest((username or "").encode(), self.username.encode()) if self.username else True
        pw_ok = verify_password(password, self.password_hash)
        if not (user_ok and pw_ok):
            return None
        sid, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        with self._lock:
            self._purge()
            self._sessions[sid] = (self.clock() + self.ttl, csrf)
        return f"{sid}.{self._sign(sid)}", csrf

    def _purge(self) -> None:
        now = self.clock()
        for k in [k for k, (exp, _) in self._sessions.items() if exp <= now]:
            del self._sessions[k]

    def _sid(self, cookie: Optional[str]) -> Optional[str]:
        if not cookie or "." not in cookie:
            return None
        sid, sig = cookie.rsplit(".", 1)
        return sid if hmac.compare_digest(sig, self._sign(sid)) else None

    def session(self, cookie: Optional[str]) -> Optional[dict]:
        sid = self._sid(cookie)
        if not sid:
            return None
        with self._lock:
            item = self._sessions.get(sid)
            if not item or item[0] <= self.clock():
                self._sessions.pop(sid, None)
                return None
            return {"sid": sid, "csrf": item[1], "expires_in": int(item[0] - self.clock())}

    def logout(self, cookie: Optional[str]) -> None:
        sid = self._sid(cookie)
        if sid:
            with self._lock:
                self._sessions.pop(sid, None)
