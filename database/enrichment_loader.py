"""Owner-run: write the enrichment columns (migration 008) to the dev database. Update-only, one transaction, no deletes.

Per table: COPY the key + new columns into a temp table, then UPDATE the target by primary key. Only the new
columns are touched; a failure rolls everything back. Dry run unless --yes.
"""
from __future__ import annotations

import argparse

import pandas as pd

from analytics.config import PROCESSED_DIR, SCHEMA

PLAN = [
    ("customers", "customer_id", {"registration_date_corrected": "date", "registration_date_source": "text"}),
    ("delivery_performance", "order_id", {"delay_reason_clean": "text", "delay_reason_source": "text"}),
    ("customer_feedback", "feedback_id", {"feedback_text_enriched": "text", "feedback_topic": "text", "feedback_text_source": "text"}),
]


def _rows(table: str, key: str, cols: list) -> list:
    df = pd.read_csv(PROCESSED_DIR / f"{table}.csv", dtype=str, keep_default_na=False, na_values=[""], encoding="utf-8-sig")
    missing = [c for c in [key] + cols if c not in df.columns]
    if missing:
        raise RuntimeError(f"{table}.csv lacks {missing}: run python -m scripts.enrich_data first")
    return [tuple(None if pd.isna(v) else v for v in r) for r in df[[key] + cols].itertuples(index=False, name=None)]


def load(conn) -> dict:
    counts = {}
    with conn.cursor() as cur:
        for table, key, colmap in PLAN:
            cols = list(colmap)
            stg = f"stg_{table}"
            decl = ", ".join([f"{key} text"] + [f"{c} text" for c in cols])
            cur.execute(f"CREATE TEMP TABLE {stg} ({decl}) ON COMMIT DROP")
            with cur.copy(f"COPY {stg} ({', '.join([key] + cols)}) FROM STDIN") as cp:
                for r in _rows(table, key, cols):
                    cp.write_row(r)
            sets = ", ".join(f"{c} = s.{c}::{colmap[c]}" for c in cols)
            cur.execute(f"UPDATE {SCHEMA}.{table} t SET {sets} FROM {stg} s WHERE t.{key}::text = s.{key}")
            counts[table] = cur.rowcount
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--yes", action="store_true", help="confirm writing to the development database")
    args = ap.parse_args(argv)
    for table, key, colmap in PLAN:
        print(f"Planned: {table}: {len(_rows(table, key, list(colmap)))} rows, columns {list(colmap)}")
    if not args.yes:
        print("Dry run. Apply migration 008 first (python -m scripts.migrate --apply), then re-run with --yes.")
        return 0
    from .connection import get_connection, safe_error

    try:
        with get_connection(env_var="MIGRATION_DATABASE_URL", fallback="DATABASE_URL") as conn:
            print("updated:", load(conn))
    except Exception as exc:
        print(f"FAILED (rolled back): {safe_error(exc)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
