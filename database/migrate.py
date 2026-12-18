"""Apply reviewed SQL migrations in order. Additive only; owner-run.

Default is a dry run that lists migrations offline (no connection). Pass
--apply to connect and apply pending files, each in its own transaction.
Applied files are checksummed; edited applied migrations are refused.
"""
from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path

from analytics.config import MIGRATIONS_DIR

_NAME = re.compile(r"^(\d{3})_[a-z0-9_]+\.sql$")
_FORBIDDEN = re.compile(r"\b(DROP|TRUNCATE)\b", re.IGNORECASE)


def list_migrations(directory: Path = MIGRATIONS_DIR) -> list:
    items = []
    for p in sorted(Path(directory).glob("*.sql")):
        if _NAME.match(p.name):
            sql = p.read_text(encoding="utf-8")
            items.append((p.name, hashlib.sha256(sql.encode()).hexdigest(), sql))
    return items


def forbidden_statements(sql: str) -> list:
    no_comments = re.sub(r"--[^\n]*", "", sql)
    return _FORBIDDEN.findall(no_comments)


def apply_migrations(conn, migrations: list) -> list:
    applied_now = []
    with conn.cursor() as cur:
        cur.execute("CREATE SCHEMA IF NOT EXISTS datra")
        cur.execute("CREATE TABLE IF NOT EXISTS datra.schema_migrations ("
                    "version text PRIMARY KEY, checksum text NOT NULL, applied_at timestamptz NOT NULL DEFAULT now())")
        cur.execute("SELECT version, checksum FROM datra.schema_migrations")
        done = dict(cur.fetchall())
    conn.commit()
    for name, checksum, sql in migrations:
        if name in done:
            if done[name] != checksum:
                raise RuntimeError(f"Migration {name} was edited after being applied; create a new migration instead")
            continue
        bad = forbidden_statements(sql)
        if bad:
            raise RuntimeError(f"Migration {name} contains forbidden statements: {sorted(set(b.upper() for b in bad))}")
        with conn.cursor() as cur:
            cur.execute(sql)
            cur.execute("INSERT INTO datra.schema_migrations (version, checksum) VALUES (%s, %s)", (name, checksum))
        conn.commit()
        applied_now.append(name)
    return applied_now


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true", help="connect and apply pending migrations")
    args = ap.parse_args(argv)
    migrations = list_migrations()
    print(f"{len(migrations)} migration file(s):")
    for name, checksum, sql in migrations:
        print(f"  {name}  sha256:{checksum[:12]}  forbidden-statements:{len(forbidden_statements(sql))}")
    if not args.apply:
        print("Dry run. Review the SQL, then re-run with --apply (writes to the dev database).")
        return 0
    from .connection import get_connection, safe_error

    try:
        with get_connection(env_var="MIGRATION_DATABASE_URL", fallback="DATABASE_URL") as conn:
            applied = apply_migrations(conn, migrations)
    except Exception as exc:  # sanitized: never print raw errors or URLs
        print(f"FAILED: {safe_error(exc)}")
        return 1
    print(f"Applied now: {applied or 'none (already up to date)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
