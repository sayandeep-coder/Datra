"""Transaction-safe staged upsert loader (owner-run).

Per table: COPY processed CSV rows into a temporary staging table, then
INSERT ... ON CONFLICT DO UPDATE (only when a value actually changed).
Dependency order, explicit columns, parameter-free COPY (no SQL string
interpolation of data), no destructive statements. All tables load in a
single transaction; any failure rolls everything back.
"""
from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path

import pandas as pd
from psycopg import sql

from analytics.config import PROCESSED_DIR, SCHEMA, SPECS, TableSpec


def read_rows(path: Path, columns: list) -> list:
    df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""], encoding="utf-8-sig")
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise RuntimeError(f"{path.name}: missing columns {missing}")
    df = df[columns]
    return [tuple(None if pd.isna(v) else v for v in row) for row in df.itertuples(index=False, name=None)]


def upsert_sql(table: str, columns: list, key: tuple) -> sql.Composed:
    ident = sql.Identifier
    cols = sql.SQL(", ").join(map(ident, columns))
    non_key = [c for c in columns if c not in key]
    target = sql.SQL("{}.{}").format(ident(SCHEMA), ident(table))
    stage = ident(f"stg_{table}")
    update = sql.SQL(", ").join(sql.SQL("{c} = EXCLUDED.{c}").format(c=ident(c)) for c in non_key)
    old = sql.SQL(", ").join(sql.SQL("{}.{}").format(target, ident(c)) for c in non_key)
    new = sql.SQL(", ").join(sql.SQL("EXCLUDED.{}").format(ident(c)) for c in non_key)
    return sql.SQL(
        "INSERT INTO {target} ({cols}) SELECT {cols} FROM {stage} "
        "ON CONFLICT ({key}) DO UPDATE SET {update} WHERE ({old}) IS DISTINCT FROM ({new})"
    ).format(target=target, cols=cols, stage=stage, key=sql.SQL(", ").join(map(ident, key)),
             update=update, old=old, new=new)


def load_table(conn, spec: TableSpec, rows: list) -> int:
    ident = sql.Identifier
    columns = spec.out_columns
    stage = ident(f"stg_{spec.name}")
    target = sql.SQL("{}.{}").format(ident(SCHEMA), ident(spec.name))
    col_list = sql.SQL(", ").join(map(ident, columns))
    with conn.cursor() as cur:
        cur.execute(sql.SQL("CREATE TEMP TABLE {} ON COMMIT DROP AS SELECT {} FROM {} WITH NO DATA")
                    .format(stage, col_list, target))
        with cur.copy(sql.SQL("COPY {} ({}) FROM STDIN").format(stage, col_list)) as cp:
            for row in rows:
                cp.write_row(row)
        cur.execute(upsert_sql(spec.name, columns, spec.db_key))
        return cur.rowcount


def load_all(conn, processed_dir: Path = PROCESSED_DIR) -> list:
    manifest = json.loads((processed_dir / "_manifest.json").read_text(encoding="utf-8"))
    run_id = uuid.uuid4().hex
    results = []
    for spec in SPECS:  # dependency order
        if spec.name not in manifest:
            continue
        rows = read_rows(processed_dir / f"{spec.name}.csv", spec.out_columns)
        m = manifest[spec.name]
        if len(rows) != m["accepted_rows"]:
            raise RuntimeError(f"{spec.name}: processed CSV rows ({len(rows)}) != manifest accepted ({m['accepted_rows']}); re-run clean_data")
        upserted = load_table(conn, spec, rows)
        with conn.cursor() as cur:
            cur.execute(
                f"INSERT INTO {SCHEMA}.load_audit (run_id, table_name, source_rows, accepted_rows, rejected_rows, upserted_rows) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (run_id, spec.name, m["source_rows"], m["accepted_rows"], m["rejected_rows"], upserted))
        results.append({"table": spec.name, "accepted": m["accepted_rows"], "upserted": upserted})
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--yes", action="store_true", help="confirm writing to the development database")
    args = ap.parse_args(argv)
    manifest = json.loads((PROCESSED_DIR / "_manifest.json").read_text(encoding="utf-8"))
    print("Planned load (dependency order):")
    for spec in SPECS:
        if spec.name in manifest:
            print(f"  {spec.name}: {manifest[spec.name]['accepted_rows']:,} accepted rows")
    if not args.yes:
        print("Dry run. Re-run with --yes to write to the dev database (single transaction).")
        return 0
    from .connection import get_connection, safe_error

    try:
        with get_connection(env_var="MIGRATION_DATABASE_URL", fallback="DATABASE_URL") as conn:  # commits on clean exit, rolls back on error
            results = load_all(conn)
    except Exception as exc:
        print(f"FAILED (rolled back): {safe_error(exc)}")
        return 1
    for r in results:
        print(f"  {r['table']}: accepted={r['accepted']:,} upserted(inserted or changed)={r['upserted']:,}")
    print("Done. Next: python -m scripts.reconcile")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
