"""Cleaning and row-level validation with quarantine reason codes.

Principles: normalise but never silently impute; questionable rows are
quarantined with reason codes; suspicious-but-possible rows are kept and
marked in ``dq_flags``. PII columns are dropped at ingestion.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from . import config
from .config import SPECS, TableSpec

# ---------------------------------------------------------------- redaction
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL = re.compile(r"https?://\S+|www\.\S+")
_PHONE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{7,}\d(?!\w)")
_LONGNUM = re.compile(r"\b\d{6,}\b")


def redact_text(value):
    """Mask emails, URLs, phone numbers and long digit runs in free text."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return value
    out = _EMAIL.sub("[EMAIL]", value)
    out = _URL.sub("[URL]", out)
    out = _PHONE.sub("[PHONE]", out)
    return _LONGNUM.sub("[NUMBER]", out)


# ---------------------------------------------------------------- parsing
def normalize_text(s: pd.Series) -> pd.Series:
    out = s.astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
    return out.mask(out == "", pd.NA)


def parse_column(series: pd.Series, kind: str):
    """Parse a text column. Returns (parsed, bad_mask); bad = present but invalid."""
    family, _, fmt = kind.partition(":")
    s = normalize_text(series)
    if family == "str":
        return s, pd.Series(False, index=s.index)
    if family in ("int", "id", "num"):
        num = pd.to_numeric(s, errors="coerce")
        bad = s.notna() & num.isna()
        if family in ("int", "id"):
            frac = num.notna() & (num != num.round())
            bad = bad | frac
            num = num.where(~frac).round().astype("Int64")
        return num, bad
    if family in ("date", "ts"):
        parsed = pd.to_datetime(s, format=fmt, errors="coerce")
        return parsed, s.notna() & parsed.isna()
    raise ValueError(f"Unknown kind: {kind}")


class Codes:
    """Accumulates boolean masks per code; renders them as ';'-joined text."""

    def __init__(self, index):
        self.index = index
        self.masks: dict = {}

    def add(self, mask, code: str) -> None:
        mask = pd.Series(mask, index=self.index).fillna(False).astype(bool)
        if mask.any():
            self.masks[code] = self.masks.get(code, pd.Series(False, index=self.index)) | mask

    def render(self) -> pd.Series:
        out = pd.Series("", index=self.index, dtype=object)
        for code, mask in self.masks.items():
            out[mask] = out[mask].map(lambda s, c=code: f"{s};{c}" if s else c)
        return out


# ---------------------------------------------------------------- table-specific rules
def _orders_rules(df, rej: Codes, flg: Codes) -> None:
    rej.add(df["promised_delivery_time"] < df["order_date"], "promised_before_order")
    rej.add(df["actual_delivery_time"] < df["order_date"], "actual_before_order")


def _products_rules(df, rej: Codes, flg: Codes) -> None:
    flg.add(df["price"] > df["mrp"], "price_gt_mrp")
    flg.add(df["min_stock_level"] > df["max_stock_level"], "min_gt_max_stock")


def _inventory_rules(df, rej: Codes, flg: Codes) -> None:
    flg.add(df["damaged_stock"] > df["stock_received"], "damaged_gt_received")


def _marketing_rules(df, rej: Codes, flg: Codes) -> None:
    rej.add(df["clicks"] > df["impressions"], "clicks_gt_impressions")
    rej.add(df["conversions"] > df["clicks"], "conversions_gt_clicks")


EXTRA_RULES = {
    "orders": _orders_rules,
    "products": _products_rules,
    "inventory_daily": _inventory_rules,
    "inventory_alternate": _inventory_rules,
    "marketing_performance": _marketing_rules,
}


class SchemaError(RuntimeError):
    pass


# ---------------------------------------------------------------- generic cleaner
def clean_table(spec: TableSpec, raw: pd.DataFrame):
    """Return (accepted, rejects). Column names are source names until the end."""
    missing = [c for c in spec.columns if c not in raw.columns]
    if missing:
        raise SchemaError(f"{spec.csv}: missing columns {missing}")

    df = pd.DataFrame(index=raw.index)
    rej, flg = Codes(raw.index), Codes(raw.index)
    for col, kind in spec.columns.items():
        df[col], bad = parse_column(raw[col], kind)
        rej.add(bad, f"invalid_{col}")
    for col in spec.redact:
        df[col] = df[col].map(redact_text)

    for col in spec.required:
        rej.add(df[col].isna() & ~rej_has(rej, f"invalid_{col}"), f"null_{col}")
    for col in spec.nonneg:
        rej.add(df[col] < 0, f"negative_{col}")
    for col in spec.positive:
        rej.add(df[col] <= 0, f"non_positive_{col}")
    for col, (lo, hi) in spec.ranges.items():
        rej.add((df[col] < lo) | (df[col] > hi), f"out_of_range_{col}")
    for col, canon in spec.categories.items():
        lookup = {c.lower(): c for c in canon}
        mapped = df[col].astype("string").str.lower().map(lookup)
        rej.add(df[col].notna() & mapped.isna(), f"invalid_{col}")
        df[col] = mapped.where(mapped.notna(), df[col])
    if spec.key:
        key_ok = df[list(spec.key)].notna().all(axis=1)
        rej.add(key_ok & df.duplicated(list(spec.key), keep="first"), "duplicate_key")
    rule = EXTRA_RULES.get(spec.name)
    if rule:
        rule(df, rej, flg)

    df["dq_flags"] = flg.render()
    df["_src_row"] = np.arange(1, len(df) + 1)
    reasons = rej.render()
    bad_rows = reasons != ""

    drop = [c for c in spec.drop]
    rejects = df.loc[bad_rows].drop(columns=drop)
    rejects.insert(0, "reject_reason", reasons[bad_rows])
    rejects = rejects.rename(columns={"_src_row": "source_row"})

    accepted = df.loc[~bad_rows].drop(columns=drop)
    if spec.keep_source_row:
        accepted = accepted.rename(columns={"_src_row": "source_row"})
    else:
        accepted = accepted.drop(columns="_src_row")
    accepted = accepted.rename(columns=spec.rename)
    base = [c for c in spec.out_columns if c not in spec.derived]
    accepted = accepted[base].reset_index(drop=True)
    return accepted, rejects.rename(columns=spec.rename).reset_index(drop=True)


def rej_has(rej: Codes, code: str):
    return rej.masks.get(code, pd.Series(False, index=rej.index))


# ---------------------------------------------------------------- cross-table stage
def _quarantine(accepted: pd.DataFrame, rejects: pd.DataFrame, mask: pd.Series, code: str):
    """Move rows matching mask from accepted to rejects with a reason code."""
    mask = mask.fillna(False)
    if not mask.any():
        return accepted, rejects
    moved = accepted.loc[mask].copy()
    moved.insert(0, "reject_reason", code)
    rejects = pd.concat([rejects, moved], ignore_index=True)
    return accepted.loc[~mask].reset_index(drop=True), rejects


def _add_flag(df: pd.DataFrame, mask: pd.Series, code: str) -> None:
    mask = mask.fillna(False)
    df.loc[mask, "dq_flags"] = df.loc[mask, "dq_flags"].map(lambda s: f"{s};{code}" if s else code)


def clean_all(raw: dict):
    """Clean every supplied raw table, then apply dependency-aware integrity rules.

    ``raw`` maps table name -> raw DataFrame. Returns (accepted, rejects, manifest).
    """
    acc, rejs, manifest = {}, {}, {}
    for spec in SPECS:
        if spec.name in raw:
            acc[spec.name], rejs[spec.name] = clean_table(spec, raw[spec.name])

    def have(*names):
        return all(n in acc for n in names)

    def keys(name, col):
        return acc[name][col]

    if have("customers", "orders"):
        acc["orders"], rejs["orders"] = _quarantine(
            acc["orders"], rejs["orders"], ~keys("orders", "customer_id").isin(keys("customers", "customer_id")),
            "orphan_customer_id")
    if have("orders", "order_items"):
        acc["order_items"], rejs["order_items"] = _quarantine(
            acc["order_items"], rejs["order_items"], ~keys("order_items", "order_id").isin(keys("orders", "order_id")),
            "orphan_order_id")
    if have("products", "order_items"):
        acc["order_items"], rejs["order_items"] = _quarantine(
            acc["order_items"], rejs["order_items"], ~keys("order_items", "product_id").isin(keys("products", "product_id")),
            "orphan_product_id")
    if have("orders", "delivery_performance"):
        acc["delivery_performance"], rejs["delivery_performance"] = _quarantine(
            acc["delivery_performance"], rejs["delivery_performance"],
            ~keys("delivery_performance", "order_id").isin(keys("orders", "order_id")), "orphan_order_id")
        _flag_delivery(acc["delivery_performance"], acc["orders"])
    if have("orders", "customer_feedback"):
        fb = acc["customer_feedback"]
        acc["customer_feedback"], rejs["customer_feedback"] = _quarantine(
            fb, rejs["customer_feedback"], ~fb["order_id"].isin(keys("orders", "order_id")), "orphan_order_id")
        fb = acc["customer_feedback"]
        owner = fb["order_id"].map(acc["orders"].set_index("order_id")["customer_id"])
        acc["customer_feedback"], rejs["customer_feedback"] = _quarantine(
            fb, rejs["customer_feedback"], owner != fb["customer_id"], "feedback_customer_mismatch")
    if have("customers", "customer_feedback"):
        fb = acc["customer_feedback"]
        acc["customer_feedback"], rejs["customer_feedback"] = _quarantine(
            fb, rejs["customer_feedback"], ~fb["customer_id"].isin(keys("customers", "customer_id")), "orphan_customer_id")
    for inv in ("inventory_daily", "inventory_alternate"):
        if have("products", inv):
            acc[inv], rejs[inv] = _quarantine(
                acc[inv], rejs[inv], ~keys(inv, "product_id").isin(keys("products", "product_id")), "orphan_product_id")
    _apply_corrections(acc)

    for spec in SPECS:
        if spec.name in acc:
            acc[spec.name] = acc[spec.name][spec.out_columns].reset_index(drop=True)
    for spec in SPECS:
        if spec.name not in raw:
            continue
        a, r = acc[spec.name], rejs[spec.name]
        counts = r["reject_reason"].str.split(";").explode().value_counts().to_dict() if len(r) else {}
        flags = a["dq_flags"].str.split(";").explode().replace("", np.nan).dropna().value_counts().to_dict()
        manifest[spec.name] = {
            "source_rows": int(len(raw[spec.name])),
            "accepted_rows": int(len(a)),
            "rejected_rows": int(len(r)),
            "reject_reasons": {k: int(v) for k, v in counts.items()},
            "flags": {k: int(v) for k, v in flags.items()},
        }
    return acc, rejs, manifest


def _flag_delivery(dp: pd.DataFrame, orders: pd.DataFrame) -> None:
    o = orders.set_index("order_id")
    oid = dp["order_id"]
    _add_flag(dp, dp["promised_time"] != oid.map(o["promised_delivery_time"]), "promised_time_mismatch")
    _add_flag(dp, dp["actual_time"] != oid.map(o["actual_delivery_time"]), "actual_time_mismatch")
    _add_flag(dp, dp["delivery_status"] != oid.map(o["delivery_status"]), "status_mismatch")
    expected = (dp["actual_time"] - dp["promised_time"]).dt.total_seconds() / 60
    _add_flag(dp, (expected - dp["delivery_time_minutes"]).abs() > 1, "minutes_mismatch")
    _add_flag(dp, (dp["delivery_status"] == "On Time") & dp["reasons_if_delayed"].notna(), "delay_reason_on_time")


def _apply_corrections(acc: dict) -> None:
    """Deterministic corrections for values that are derivable from other columns.

    The source value is always kept in a ``*_source`` column and the row is flagged.
    Nothing is invented: where a correct value cannot be derived, the row is only flagged.
    """
    if "orders" in acc:
        orders = acc["orders"]
        orders["order_total_source"] = orders["order_total"]
        if "order_items" in acc:
            items = acc["order_items"]
            calc = (items["quantity"].astype("float64") * items["unit_price"]).groupby(items["order_id"]).sum()
            expected = orders["order_id"].map(calc).round(2)
            _add_flag(orders, expected.isna(), "no_items")
            wrong = expected.notna() & ((orders["order_total"] - expected).abs() > 0.01)
            orders.loc[wrong, "order_total"] = expected[wrong]
            _add_flag(orders, wrong, "order_total_recomputed")
    if "customers" in acc and "orders" in acc:
        c, o = acc["customers"], acc["orders"]
        g = o.groupby("customer_id").agg(n=("order_id", "size"), avg=("order_total", "mean"), first=("order_date", "min"))
        c["orders_in_dataset"] = c["customer_id"].map(g["n"]).fillna(0).astype("Int64")
        c["avg_order_value_in_dataset"] = c["customer_id"].map(g["avg"]).round(2)
        c["first_order_date"] = c["customer_id"].map(g["first"]).dt.normalize()
        _add_flag(c, c["first_order_date"] < c["registration_date"], "first_order_before_registration")
        reg = o["customer_id"].map(c.set_index("customer_id")["registration_date"])
        _add_flag(o, o["order_date"].dt.normalize() < reg, "ordered_before_registration")
    if "marketing_performance" in acc:
        m = acc["marketing_performance"]
        m["roas_source"] = m["roas"]
        recomputed = (m["revenue_generated"] / m["spend"].where(m["spend"] > 0)).round(2)
        wrong = recomputed.notna() & ((recomputed - m["roas"]).abs() > 0.05)
        m.loc[wrong, "roas"] = recomputed[wrong]
        _add_flag(m, wrong, "roas_recomputed")
    # derived columns must exist even when a parent table was not supplied
    for spec in SPECS:
        if spec.name in acc:
            for col in spec.derived:
                if col not in acc[spec.name].columns:
                    acc[spec.name][col] = pd.NA
