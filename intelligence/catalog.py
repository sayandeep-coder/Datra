"""Approved relations for AI queries: the v_ai_* views (migration 006) only.

This catalog is the single source for (a) what the LLM is told about the schema,
(b) what the SQL validator allows, and (c) which relations the read-only role is
granted. tests/ verify it matches the migration SQL.
"""
from __future__ import annotations

from dataclasses import dataclass, field

SCHEMA = "datra"
DATA_START = "2023-03-16"  # Phase 1 order date range (verify locally after reloads)
DATA_END = "2024-11-04"


@dataclass(frozen=True)
class Col:
    name: str
    type: str  # date | timestamp | int | num | text
    desc: str
    unit: str | None = None


@dataclass(frozen=True)
class View:
    name: str
    grain: str
    desc: str
    columns: tuple
    keywords: tuple = ()
    notes: str = ""

    @property
    def column_names(self) -> frozenset:
        return frozenset(c.name for c in self.columns)


VIEWS: tuple = (
    View(
        "v_ai_orders", "one row per order",
        "Orders with customer segment/area and delivery performance.",
        (
            Col("order_id", "int", "Order identifier (pseudonymous)"),
            Col("order_date", "timestamp", "Order placed time (local, IST assumed)"),
            Col("order_day", "date", "Order date"),
            Col("order_month", "date", "First day of the order month"),
            Col("order_hour_of_day", "int", "Hour 0-23 of order_date"),
            Col("delivery_status", "text", "On Time | Slightly Delayed | Significantly Delayed (no cancellations exist)"),
            Col("order_total", "num", "Order value, corrected = sum(quantity x unit_price)", "INR"),
            Col("payment_method", "text", "Card | Cash | Wallet | UPI"),
            Col("customer_segment", "text", "Regular | Premium | New | Inactive"),
            Col("area", "text", "Customer's registered area (NOT a verified delivery location)"),
            Col("minutes_vs_promise", "num", "actual minus promised delivery time; negative = early", "minutes"),
            Col("order_to_delivery_minutes", "num", "Delivery time: actual delivery minus order time", "minutes"),
            Col("distance_km", "num", "Delivery distance", "km"),
        ),
        ("order", "orders", "revenue", "sales", "delivery", "delivered", "aov", "average order", "on time", "late", "delay",
         "hour", "payment", "segment", "area", "city"),
        "Delivered sales/AOV use order_total over all orders (every order has a delivery time).",
    ),
    View(
        "v_ai_order_items", "one row per (order, product) line",
        "Order lines with product category; use for category/product sales.",
        (
            Col("order_id", "int", "Order identifier"),
            Col("order_date", "timestamp", "Order placed time"),
            Col("order_month", "date", "First day of the order month"),
            Col("category", "text", "Product category"),
            Col("product_name", "text", "Product name"),
            Col("brand", "text", "Brand"),
            Col("quantity", "int", "Units"),
            Col("unit_price", "num", "Price per unit", "INR"),
            Col("line_total", "num", "quantity x unit_price", "INR"),
            Col("area", "text", "Customer's registered area"),
            Col("customer_segment", "text", "Customer segment"),
        ),
        ("category", "product", "brand", "item", "units", "revenue", "sales"),
        "Revenue by category = SUM(line_total). Do not join to v_ai_orders to sum order_total (double counting).",
    ),
    View(
        "v_ai_feedback", "one row per feedback",
        "Customer feedback ratings and structured labels (text excluded; text is in the RAG index).",
        (
            Col("feedback_id", "int", "Feedback identifier"),
            Col("feedback_date", "date", "Feedback date"),
            Col("feedback_month", "date", "First day of the feedback month"),
            Col("rating", "int", "Customer rating 1-5 (5 best)"),
            Col("feedback_category", "text", "Delivery | Customer Service | Product Quality | App Experience"),
            Col("sentiment", "text", "Positive | Neutral | Negative"),
            Col("area", "text", "Customer's registered area"),
            Col("customer_segment", "text", "Customer segment"),
            Col("delivery_status", "text", "Delivery status of the order"),
            Col("minutes_vs_promise", "num", "actual minus promised delivery time", "minutes"),
            Col("feedback_topic", "text", "Theme of the feedback text, e.g. late_delivery, delivery_handling, support_slow, product_damaged, order_missing_item, app_crash (NULL if not enriched)"),
        ),
        ("rating", "ratings", "feedback", "satisfaction", "sentiment", "complaint", "complaints", "review", "unhappy"),
        "Exact complaint counts come from SQL on feedback_category/sentiment, not from vector search.",
    ),
    View(
        "v_ai_marketing", "one row per campaign-day record",
        "Marketing campaign performance.",
        (
            Col("campaign_date", "date", "Date"),
            Col("campaign_month", "date", "First day of the month"),
            Col("campaign_name", "text", "Campaign"),
            Col("target_audience", "text", "Premium | Inactive | New Users | All"),
            Col("channel", "text", "App | Email | SMS | Social Media"),
            Col("impressions", "int", "Impressions"),
            Col("clicks", "int", "Clicks"),
            Col("conversions", "int", "Conversions"),
            Col("spend", "num", "Spend", "INR"),
            Col("revenue_generated", "num", "Revenue attributed by the source", "INR"),
            Col("roas", "num", "Corrected = revenue_generated / spend"),
        ),
        ("marketing", "campaign", "roas", "channel", "spend", "impressions", "clicks", "conversion", "ctr"),
        "Aggregate ratios as SUM(a)/SUM(b), not averages of row ratios. Associations only; attribution not established.",
    ),
    View(
        "v_ai_inventory_daily", "one row per product-day",
        "Daily stock received and damaged by product.",
        (
            Col("stock_date", "date", "Date"),
            Col("stock_month", "date", "First day of the month"),
            Col("category", "text", "Product category"),
            Col("product_name", "text", "Product"),
            Col("stock_received", "int", "Units received", "units"),
            Col("damaged_stock", "int", "Units damaged (can exceed received in source data)", "units"),
        ),
        ("inventory", "stock", "damaged", "damage", "received"),
        "Source data has damaged > received in many rows; report damage rate with that caveat.",
    ),
    View(
        "v_ai_order_weather", "one row per order with verified weather",
        "Order hour weather for areas with unambiguous Open-Meteo matches (about half of orders).",
        (
            Col("order_id", "int", "Order identifier"),
            Col("order_date", "timestamp", "Order placed time"),
            Col("area", "text", "Customer's registered area (matched location)"),
            Col("temperature_c", "num", "Temperature", "C"),
            Col("rainfall_mm", "num", "Hourly precipitation", "mm"),
            Col("humidity_pct", "num", "Relative humidity", "%"),
            Col("wind_speed_kmh", "num", "Wind speed", "km/h"),
            Col("weather_code", "int", "WMO weather code"),
        ),
        ("weather", "rain", "rainfall", "temperature", "humidity", "wind"),
        "Covers only matched areas; join to v_ai_orders on order_id. State the coverage; no causal claims.",
    ),
)

VIEW_BY_NAME = {v.name: v for v in VIEWS}


def relevant_views(question: str, hint: str | None = None, limit: int = 3) -> list:
    """Pick the approved views relevant to a question (keyword score); never invents names."""
    text = f"{question} {hint or ''}".lower()
    scored = []
    for v in VIEWS:
        score = sum(1 for k in v.keywords if k in text)
        scored.append((score, v))
    scored.sort(key=lambda t: -t[0])
    picked = [v for s, v in scored if s > 0][:limit]
    return picked or [VIEW_BY_NAME["v_ai_orders"]]


def render_schema(views) -> str:
    lines = [f"Data range: orders {DATA_START} to {DATA_END}. Schema: {SCHEMA}. Query ONLY these views and columns."]
    for v in views:
        lines.append(f"\nVIEW {SCHEMA}.{v.name}  -- {v.desc} Grain: {v.grain}.")
        if v.notes:
            lines.append(f"  NOTE: {v.notes}")
        for c in v.columns:
            unit = f" [{c.unit}]" if c.unit else ""
            lines.append(f"  - {c.name} ({c.type}){unit}: {c.desc}")
    return "\n".join(lines)
