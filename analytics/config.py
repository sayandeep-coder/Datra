"""Paths and table specifications for the Datra Phase 1 pipeline.

Specs describe the verified CSV columns, the target table, the data grain
(key) and the validation rules. Column order in ``columns`` is the source
order. Output (processed CSV / database) names are derived from ``rename``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _find_dir(parent: Path, name: str) -> Path:
    """Case-insensitive directory lookup (the owner's folder may be ``Data``)."""
    if parent.is_dir():
        for p in parent.iterdir():
            if p.is_dir() and p.name.lower() == name:
                return p
    return parent / name


DATA_DIR = _find_dir(ROOT, "data")
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
SUPPLEMENTARY_DIR = DATA_DIR / "supplementary"
REJECTS_DIR = DATA_DIR / "rejects"
REPORTS_DIR = ROOT / "reports"
MIGRATIONS_DIR = ROOT / "database" / "migrations"
SCHEMA = "datra"

TS_FMT = "%Y-%m-%d %H:%M:%S"
DATE_FMT = "%Y-%m-%d"


@dataclass(frozen=True)
class TableSpec:
    name: str  # target table name in the datra schema
    csv: str  # expected CSV file name
    columns: dict  # source column -> kind ("id","int","num","str","date:<fmt>","ts:<fmt>")
    key: tuple  # candidate key, in source column names ("" => synthetic source_row)
    required: tuple = ()
    nonneg: tuple = ()
    positive: tuple = ()
    ranges: dict = field(default_factory=dict)  # col -> (lo, hi) inclusive
    categories: dict = field(default_factory=dict)  # col -> canonical values
    drop: tuple = ()  # PII columns removed at ingestion, never persisted
    rename: dict = field(default_factory=dict)  # source col -> output col
    keep_source_row: bool = False
    redact: tuple = ()  # free-text columns to redact
    derived: dict = field(default_factory=dict)  # output col -> kind; computed in clean_all, source kept alongside

    @property
    def out_columns(self) -> list:
        cols = [self.rename.get(c, c) for c in self.columns if c not in self.drop]
        if self.keep_source_row:
            cols.append("source_row")
        return cols + list(self.derived) + ["dq_flags"]

    @property
    def db_key(self) -> tuple:
        if self.keep_source_row:
            return ("source_row",)
        return tuple(self.rename.get(c, c) for c in self.key)


STATUSES = ("On Time", "Slightly Delayed", "Significantly Delayed")

# Listed in dependency order (parents before children); this is the load order.
SPECS: list = [
    TableSpec(
        name="customers",
        csv="blinkit_customers.csv",
        columns={
            "customer_id": "id", "customer_name": "str", "email": "str", "phone": "str",
            "address": "str", "area": "str", "pincode": "str",
            "registration_date": f"date:{DATE_FMT}", "customer_segment": "str",
            "total_orders": "int", "avg_order_value": "num",
        },
        key=("customer_id",),
        required=("customer_id", "area", "registration_date", "customer_segment"),
        nonneg=("total_orders", "avg_order_value"),
        categories={"customer_segment": ("Regular", "Premium", "New", "Inactive")},
        drop=("customer_name", "email", "phone", "address"),
        derived={"orders_in_dataset": "int", "avg_order_value_in_dataset": "num", "first_order_date": f"date:{DATE_FMT}"},
    ),
    TableSpec(
        name="products",
        csv="blinkit_products.csv",
        columns={
            "product_id": "id", "product_name": "str", "category": "str", "brand": "str",
            "price": "num", "mrp": "num", "margin_percentage": "num",
            "shelf_life_days": "int", "min_stock_level": "int", "max_stock_level": "int",
        },
        key=("product_id",),
        required=("product_id", "product_name", "category", "price"),
        positive=("price", "mrp"),
        nonneg=("margin_percentage", "shelf_life_days", "min_stock_level", "max_stock_level"),
    ),
    TableSpec(
        name="orders",
        csv="blinkit_orders.csv",
        columns={
            "order_id": "id", "customer_id": "id", "order_date": f"ts:{TS_FMT}",
            "promised_delivery_time": f"ts:{TS_FMT}", "actual_delivery_time": f"ts:{TS_FMT}",
            "delivery_status": "str", "order_total": "num", "payment_method": "str",
            "delivery_partner_id": "id", "store_id": "id",
        },
        key=("order_id",),
        required=("order_id", "customer_id", "order_date", "delivery_status", "order_total"),
        nonneg=("order_total",),
        categories={
            "delivery_status": STATUSES,
            "payment_method": ("Card", "Cash", "Wallet", "UPI"),
        },
        derived={"order_total_source": "num"},
    ),
    TableSpec(
        name="order_items",
        csv="blinkit_order_items.csv",
        columns={"order_id": "id", "product_id": "id", "quantity": "int", "unit_price": "num"},
        key=("order_id", "product_id"),
        required=("order_id", "product_id", "quantity", "unit_price"),
        positive=("quantity",),
        nonneg=("unit_price",),
    ),
    TableSpec(
        name="delivery_performance",
        csv="blinkit_delivery_performance.csv",
        columns={
            "order_id": "id", "delivery_partner_id": "id", "promised_time": f"ts:{TS_FMT}",
            "actual_time": f"ts:{TS_FMT}", "delivery_time_minutes": "num",
            "distance_km": "num", "delivery_status": "str", "reasons_if_delayed": "str",
        },
        key=("order_id",),
        required=("order_id", "promised_time", "actual_time", "delivery_status"),
        nonneg=("distance_km",),
        categories={"delivery_status": STATUSES},
    ),
    TableSpec(
        name="customer_feedback",
        csv="blinkit_customer_feedback.csv",
        columns={
            "feedback_id": "id", "order_id": "id", "customer_id": "id", "rating": "int",
            "feedback_text": "str", "feedback_category": "str", "sentiment": "str",
            "feedback_date": f"date:{DATE_FMT}",
        },
        key=("feedback_id",),
        required=("feedback_id", "order_id", "customer_id", "rating", "feedback_date"),
        ranges={"rating": (1, 5)},
        categories={
            "feedback_category": ("Delivery", "Customer Service", "Product Quality", "App Experience"),
            "sentiment": ("Positive", "Neutral", "Negative"),
        },
        rename={"feedback_text": "feedback_text_redacted"},
        redact=("feedback_text",),
    ),
    TableSpec(
        name="inventory_daily",
        csv="blinkit_inventory.csv",
        columns={"product_id": "id", "date": "date:%d-%m-%Y", "stock_received": "int", "damaged_stock": "int"},
        key=("product_id", "date"),
        required=("product_id", "date", "stock_received", "damaged_stock"),
        nonneg=("stock_received", "damaged_stock"),
        rename={"date": "stock_date"},
    ),
    TableSpec(
        name="inventory_alternate",
        csv="blinkit_inventoryNew.csv",
        columns={"product_id": "id", "date": "date:%b-%y", "stock_received": "int", "damaged_stock": "int"},
        key=(),  # monthly grain with repeated (product, month) rows: no natural key
        required=("product_id", "date", "stock_received", "damaged_stock"),
        nonneg=("stock_received", "damaged_stock"),
        rename={"date": "period_month"},
        keep_source_row=True,
    ),
    TableSpec(
        name="marketing_performance",
        csv="blinkit_marketing_performance.csv",
        columns={
            "campaign_id": "id", "campaign_name": "str", "date": f"date:{DATE_FMT}",
            "target_audience": "str", "channel": "str", "impressions": "int", "clicks": "int",
            "conversions": "int", "spend": "num", "revenue_generated": "num", "roas": "num",
        },
        key=("campaign_id",),
        required=("campaign_id", "date", "channel", "impressions", "clicks", "conversions", "spend"),
        nonneg=("impressions", "clicks", "conversions", "spend", "revenue_generated", "roas"),
        categories={
            "target_audience": ("Premium", "Inactive", "New Users", "All"),
            "channel": ("App", "Email", "SMS", "Social Media"),
        },
        rename={"date": "campaign_date"},
        derived={"roas_source": "num"},
    ),
]

SPEC_BY_NAME = {s.name: s for s in SPECS}
