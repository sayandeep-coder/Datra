"""Owner-run connection validation. Prints redacted status only (never the URL)."""
from __future__ import annotations

from .connection import ConfigError, get_connection, safe_error


def main() -> int:
    try:
        with get_connection(autocommit=True) as conn, conn.cursor() as cur:
            cur.execute("SHOW server_version_num")
            major = int(cur.fetchone()[0]) // 10000
            # Client-side libpq flag: pg_stat_ssl can misreport behind Neon's pooler.
            tls = bool(conn.pgconn.ssl_in_use)
            cur.execute("SELECT EXISTS (SELECT 1 FROM information_schema.schemata WHERE schema_name = 'datra')")
            schema = cur.fetchone()[0]
    except ConfigError as exc:
        print(f"CONFIG: {exc}")
        return 1
    except Exception as exc:
        print(f"FAILED: {safe_error(exc)}")
        return 1
    print(f"OK: connected; server major version {major}; TLS in use: {tls}; schema 'datra' exists: {schema}")
    return 0 if tls else 2


if __name__ == "__main__":
    raise SystemExit(main())
