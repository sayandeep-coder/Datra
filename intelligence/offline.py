"""Offline stand-ins: a SQLite copy of the v_ai_* views and a runner for it.

Used by tests/evaluation (no database, no credentials). The frames mirror
database/migrations/006_ai_views.sql; tests assert the columns match the catalog.
SQL still passes the same validator; only the final execution differs (Postgres
SQL is transpiled to SQLite).
"""
from __future__ import annotations

import re
import sqlite3
import time

import pandas as pd
import sqlglot

from .catalog import VIEWS
from .settings import Budget
from .sql_executor import QueryError, QueryResult, jsonable
from .sql_validator import ValidatedQuery


def _month(s: pd.Series) -> pd.Series:
    return s.dt.to_period("M").dt.to_timestamp()


def build_ai_frames(t: dict) -> dict:
    """Build v_ai_* frames from cleaned Phase 1 tables (accepted frames)."""
    cust = t["customers"][["customer_id", "area", "customer_segment"]]
    o = t["orders"].merge(cust, on="customer_id")
    d = t["delivery_performance"][["order_id", "delivery_time_minutes", "distance_km"]]
    o = o.merge(d, on="order_id", how="left")
    orders = pd.DataFrame({
        "order_id": o["order_id"], "order_date": o["order_date"], "order_day": o["order_date"].dt.normalize(),
        "order_month": _month(o["order_date"]), "order_hour_of_day": o["order_date"].dt.hour,
        "delivery_status": o["delivery_status"], "order_total": o["order_total"], "payment_method": o["payment_method"],
        "customer_segment": o["customer_segment"], "area": o["area"], "minutes_vs_promise": o["delivery_time_minutes"],
        "order_to_delivery_minutes": (o["actual_delivery_time"] - o["order_date"]).dt.total_seconds() / 60.0,
        "distance_km": o["distance_km"],
    })
    li = t["order_items"].merge(t["orders"][["order_id", "order_date", "customer_id"]], on="order_id") \
        .merge(t["products"][["product_id", "category", "product_name", "brand"]], on="product_id").merge(cust, on="customer_id")
    items = pd.DataFrame({
        "order_id": li["order_id"], "order_date": li["order_date"], "order_month": _month(li["order_date"]),
        "category": li["category"], "product_name": li["product_name"], "brand": li["brand"], "quantity": li["quantity"],
        "unit_price": li["unit_price"], "line_total": li["quantity"].astype("float64") * li["unit_price"],
        "area": li["area"], "customer_segment": li["customer_segment"],
    })
    f = t["customer_feedback"].merge(t["orders"][["order_id", "delivery_status"]], on="order_id").merge(cust, on="customer_id") \
        .merge(d[["order_id", "delivery_time_minutes"]], on="order_id", how="left")
    feedback = pd.DataFrame({
        "feedback_id": f["feedback_id"], "feedback_date": f["feedback_date"], "feedback_month": _month(f["feedback_date"]),
        "rating": f["rating"], "feedback_category": f["feedback_category"], "sentiment": f["sentiment"], "area": f["area"],
        "customer_segment": f["customer_segment"], "delivery_status": f["delivery_status"],
        "minutes_vs_promise": f["delivery_time_minutes"],
        "feedback_topic": f["feedback_topic"] if "feedback_topic" in f.columns else None,
    })
    m = t["marketing_performance"]
    marketing = m.assign(campaign_month=_month(m["campaign_date"]))[
        ["campaign_date", "campaign_month", "campaign_name", "target_audience", "channel", "impressions", "clicks",
         "conversions", "spend", "revenue_generated", "roas"]]
    iv = t["inventory_daily"].merge(t["products"][["product_id", "category", "product_name"]], on="product_id")
    inventory = pd.DataFrame({
        "stock_date": iv["stock_date"], "stock_month": _month(iv["stock_date"]), "category": iv["category"],
        "product_name": iv["product_name"], "stock_received": iv["stock_received"], "damaged_stock": iv["damaged_stock"],
    })
    frames = {"v_ai_orders": orders, "v_ai_order_items": items, "v_ai_feedback": feedback,
              "v_ai_marketing": marketing, "v_ai_inventory_daily": inventory}
    if "order_weather" in t:
        frames["v_ai_order_weather"] = t["order_weather"]
    else:  # empty but correctly shaped
        cols = [c.name for c in next(v for v in VIEWS if v.name == "v_ai_order_weather").columns]
        frames["v_ai_order_weather"] = pd.DataFrame(columns=cols)
    return frames


def to_sqlite(frames: dict) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    for name, df in frames.items():
        out = df.copy()
        for c in out.columns:
            if str(out[c].dtype).startswith("datetime64"):
                fmt = "%Y-%m-%d %H:%M:%S" if c in ("order_date",) else "%Y-%m-%d"
                out[c] = out[c].dt.strftime(fmt)
        out.astype(object).where(out.notna(), None).to_sql(name, conn, index=False)
    return conn


class SqliteRunner:
    """Runs validated (Postgres-dialect) queries on the SQLite copy. Read-only by construction."""

    def __init__(self, conn: sqlite3.Connection, budget: Budget | None = None):
        self.conn = conn
        self.budget = budget or Budget()

    def run(self, query: ValidatedQuery, params: dict) -> QueryResult:
        sql = re.sub(r"%\((\w+)\)s", r":\1", query.sql)
        sql = sqlglot.transpile(sql, read="postgres", write="sqlite")[0].replace("datra.", "")
        bound = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in params.items()}
        t0 = time.perf_counter()
        try:
            cur = self.conn.execute(sql, bound)
            cols = [d[0] for d in cur.description]
            fetched = cur.fetchmany(self.budget.max_rows + 1)
        except sqlite3.Error:
            raise QueryError("database_error") from None
        truncated = len(fetched) > self.budget.max_rows
        rows = [tuple(jsonable(v) for v in r) for r in fetched[: self.budget.max_rows]]
        return QueryResult(cols, rows, truncated, int((time.perf_counter() - t0) * 1000))
