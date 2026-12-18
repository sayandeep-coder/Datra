"""Backend settings. Read from environment variables (the owner's local .env is loaded by python-dotenv in the
real process; this module never prints values). Defaults are the safest ones."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "") or default)
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    return default if v is None or v == "" else v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    env: str = "development"                       # BACKEND_ENV: development | production
    store: str = "postgres"                        # BACKEND_STORE: postgres | memory (memory = local dev/tests only)
    chat_schema: str = "datra_app"
    admin_username: str = ""                       # ADMIN_USERNAME (optional; when set, login must supply it)
    admin_password_hash: str = ""                  # ADMIN_PASSWORD_HASH (pbkdf2_sha256$...; see scripts.hash_admin_password)
    session_secret: str = ""                       # SESSION_SECRET (>= 32 chars)
    session_ttl_s: int = 8 * 3600
    cookie_secure: bool = True                     # BACKEND_INSECURE_COOKIES=1 allows plain-http local development
    cookie_samesite: str = "lax"
    cors_origins: tuple = ("http://localhost:3000",)  # FRONTEND_ORIGINS (comma separated)
    docs_enabled: bool = True
    max_body_bytes: int = 16_384
    max_message_chars: int = 600
    login_max_failures: int = 5
    login_window_s: int = 300
    query_rate_per_min: int = 10
    max_concurrent_runs: int = 4
    stale_run_s: int = 180
    heartbeat_s: float = 10.0
    sse_keepalive_s: float = 10.0
    pool_size: int = 5
    default_title: str = "New chat"
    extra: dict = field(default_factory=dict)

    @property
    def production(self) -> bool:
        return self.env == "production"


def load_settings() -> Settings:
    from dotenv import load_dotenv

    load_dotenv()  # reads the owner's local .env into the process environment; values are never echoed
    env = (os.getenv("BACKEND_ENV") or "development").lower()
    origins = tuple(o.strip().rstrip("/") for o in (os.getenv("FRONTEND_ORIGINS") or "http://localhost:3000").split(",") if o.strip())
    pw_hash = os.getenv("ADMIN_PASSWORD_HASH", "")
    plain = os.getenv("ADMIN_PASSWORD", "")
    if not pw_hash and plain:  # owner-supplied plain ADMIN_PASSWORD: hashed in memory at startup, never stored or logged
        from backend.auth import hash_password

        pw_hash = hash_password(plain)
    return Settings(
        env=env,
        admin_username=os.getenv("ADMIN_USERNAME", "").strip(),
        store=(os.getenv("BACKEND_STORE") or "postgres").lower(),
        admin_password_hash=pw_hash,
        session_secret=os.getenv("SESSION_SECRET", ""),
        session_ttl_s=_int("SESSION_TTL_SECONDS", 8 * 3600),
        cookie_secure=not _bool("BACKEND_INSECURE_COOKIES", False),
        cors_origins=origins,
        docs_enabled=_bool("BACKEND_DOCS", env != "production"),
        query_rate_per_min=_int("QUERY_RATE_PER_MIN", 10),
        max_concurrent_runs=_int("MAX_CONCURRENT_RUNS", 4),
        pool_size=_int("CHAT_POOL_SIZE", 5),
    )
