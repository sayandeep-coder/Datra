"""Reconcile source / accepted / rejected / database row counts (owner-run, read-only)."""
from __future__ import annotations

import json

from analytics.config import PROCESSED_DIR, REPORTS_DIR, SCHEMA, SPECS
from analytics.validation import reconcile_counts


def db_counts(conn) -> dict:
    counts = {}
    with conn.cursor() as cur:
        for spec in SPECS:
            cur.execute(f"SELECT count(*) FROM {SCHEMA}.{spec.name}")  # names from fixed specs, no user input
            counts[spec.name] = cur.fetchone()[0]
    return counts


def to_markdown(rows: list) -> str:
    L = ["# Reconciliation (counts only)", "",
         "| table | source | accepted | rejected | balanced | in database | db = accepted |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['table']} | {r['source']:,} | {r['accepted']:,} | {r['rejected']:,} | {'yes' if r['balanced'] else 'NO'} "
                 f"| {r.get('in_database', 'n/a')} | {'yes' if r.get('db_matches_accepted') else 'NO'} |")
    return "\n".join(L) + "\n"


def main() -> int:
    from .connection import get_connection, safe_error

    manifest = json.loads((PROCESSED_DIR / "_manifest.json").read_text(encoding="utf-8"))
    try:
        with get_connection() as conn:
            counts = db_counts(conn)
    except Exception as exc:
        print(f"FAILED: {safe_error(exc)}")
        return 1
    rows = reconcile_counts(manifest, counts)
    md = to_markdown(rows)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "reconciliation.md").write_text(md, encoding="utf-8")
    print(md)
    return 0 if all(r["balanced"] and r["db_matches_accepted"] for r in rows) else 2


if __name__ == "__main__":
    raise SystemExit(main())
