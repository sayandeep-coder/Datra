"""Cross-table integrity checks, reconciliation and the data-quality report.

Everything reported is a count or a category: no raw personal data.
"""
from __future__ import annotations

import pandas as pd


def integrity_checks(raw: dict) -> list:
    """FK match rates and grain checks on the *raw* (typed-as-text) tables."""
    out = []

    def fk(child, col, parent, pcol, label):
        if child in raw and parent in raw:
            vals = raw[child][col].dropna()
            hit = int(vals.isin(raw[parent][pcol]).sum())
            out.append({"check": label, "checked": int(len(vals)), "violations": int(len(vals) - hit)})

    fk("orders", "customer_id", "customers", "customer_id", "orders.customer_id -> customers")
    fk("order_items", "order_id", "orders", "order_id", "order_items.order_id -> orders")
    fk("order_items", "product_id", "products", "product_id", "order_items.product_id -> products")
    fk("delivery_performance", "order_id", "orders", "order_id", "delivery_performance.order_id -> orders")
    fk("customer_feedback", "order_id", "orders", "order_id", "customer_feedback.order_id -> orders")
    fk("customer_feedback", "customer_id", "customers", "customer_id", "customer_feedback.customer_id -> customers")
    fk("inventory_daily", "product_id", "products", "product_id", "inventory_daily.product_id -> products")
    fk("inventory_alternate", "product_id", "products", "product_id", "inventory_alternate.product_id -> products")
    if "orders" in raw:
        n = raw["orders"]["store_id"].nunique()
        out.append({"check": "orders.store_id distinct values (no store master exists)", "checked": int(len(raw["orders"])), "violations": 0, "note": f"{n} distinct"})
    return out


def reconcile_counts(manifest: dict, db_counts: dict | None = None) -> list:
    """source = accepted + rejected; optionally compare accepted with DB row counts."""
    rows = []
    for table, m in manifest.items():
        row = {
            "table": table,
            "source": m["source_rows"],
            "accepted": m["accepted_rows"],
            "rejected": m["rejected_rows"],
            "balanced": m["source_rows"] == m["accepted_rows"] + m["rejected_rows"],
        }
        if db_counts is not None:
            row["in_database"] = db_counts.get(table)
            row["db_matches_accepted"] = db_counts.get(table) == m["accepted_rows"]
        rows.append(row)
    return rows


def quality_report_markdown(profiles: list, integrity: list, manifest: dict) -> str:
    L = ["# Data-quality report", "",
         "Synthetic Blinkit-style data; not verified company records. Counts and categories only.", "",
         "## Reconciliation (source = accepted + rejected)", "",
         "| table | source | accepted | rejected | balanced |", "|---|---|---|---|---|"]
    for r in reconcile_counts(manifest):
        L.append(f"| {r['table']} | {r['source']:,} | {r['accepted']:,} | {r['rejected']:,} | {'yes' if r['balanced'] else 'NO'} |")
    L += ["", "## Quarantine reason codes", ""]
    any_rej = False
    for t, m in manifest.items():
        for code, n in m["reject_reasons"].items():
            L.append(f"- `{t}`: `{code}` x {n}")
            any_rej = True
    if not any_rej:
        L.append("- none")
    L += ["", "## Non-blocking flags (rows kept, marked in `dq_flags`)", ""]
    any_flag = False
    for t, m in manifest.items():
        for code, n in m["flags"].items():
            L.append(f"- `{t}`: `{code}` x {n}")
            any_flag = True
    if not any_flag:
        L.append("- none")
    L += ["", "## Cross-table integrity (raw)", "", "| check | checked | violations | note |", "|---|---|---|---|"]
    for c in integrity:
        L.append(f"| {c['check']} | {c['checked']:,} | {c['violations']:,} | {c.get('note', '')} |")
    L += ["", "## Per-file profile summary", "", "| table | rows | full-row dups | key dups |", "|---|---|---|---|"]
    for p in profiles:
        if p.get("rows") is None:
            L.append(f"| {p['table']} | missing file | | |")
        else:
            L.append(f"| {p['table']} | {p['rows']:,} | {p['full_row_duplicates']} | {p['key_duplicates']} |")
    L += ["", "See `data_profile.md` for per-column nulls, distinct counts and ranges.", ""]
    return "\n".join(L)
