"""Database connection helpers. Credentials come only from DATABASE_URL in the
owner's local environment / .env (loaded via python-dotenv). The URL, SQL
parameters and raw exceptions are never printed or logged.
"""
from __future__ import annotations

import os
import re

import psycopg
from dotenv import load_dotenv


class ConfigError(RuntimeError):
    pass


_URL_RE = re.compile(r"\w[\w+.-]*://[^\s'\"]+")


def sanitize(message: str) -> str:
    """Strip URLs/credentials and keep only the first line of an error message."""
    first = str(message).splitlines()[0] if str(message) else ""
    return _URL_RE.sub("<redacted-url>", first)[:200]


def safe_error(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {sanitize(str(exc))}"


def _database_url(env_var: str = "DATABASE_URL", fallback: str | None = None) -> str:
    load_dotenv()  # reads the owner's local .env if present; values are never echoed
    # Single-URL mode (owner decision): any unset role-specific variable falls back to DATABASE_URL.
    url = (os.getenv(env_var, "").strip() or (os.getenv(fallback, "").strip() if fallback else "")
           or os.getenv("DATABASE_URL", "").strip())
    if not url:
        raise ConfigError(f"{env_var} is not set (create .env from .env.example)")
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


def get_connection(autocommit: bool = False, env_var: str = "DATABASE_URL", fallback: str | None = None) -> psycopg.Connection:
    """psycopg connection. TLS is required; set sslmode=verify-full (and
    sslrootcert=system) in the URL for certificate/hostname verification.

    Single-URL mode: the owner uses one DATABASE_URL with full authority for
    everything. MIGRATION_DATABASE_URL / INDEX_DATABASE_URL are optional
    overrides if roles are ever separated. AI queries stay protected by the
    validator, a read-only transaction, timeouts and the sanitized views, not
    by database privileges."""
    url = _database_url(env_var, fallback)
    kwargs = {} if "sslmode=" in url else {"sslmode": "require"}
    return psycopg.connect(url, autocommit=autocommit, connect_timeout=15, **kwargs)


def get_engine():
    """SQLAlchemy engine (read paths / ad-hoc analytics)."""
    from sqlalchemy import create_engine

    url = _database_url().replace("postgresql://", "postgresql+psycopg://", 1)
    connect_args = {} if "sslmode=" in url else {"sslmode": "require"}
    return create_engine(url, connect_args=connect_args, pool_pre_ping=True)
