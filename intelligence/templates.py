"""Approved parameterized KPI query templates (Phase 1 KPI definitions).

Dates are half-open [start_date, end_date). Template SQL goes through the same
validator as free SQL. Parameter types let the executor bind real dates.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class Param:
    type: str  # date | int | text
    default: object = None
    required: bool = False


@dataclass(frozen=True)
class Template:
    id: str
    description: str
    sql: str
    params: dict
    columns: tuple
    units: dict = field(default_factory=dict)
    chart: dict = field(default_factory=dict)  # hint: {kind, x, y, series}
    notes: str = ""


_P = {"start_date": Param("date", required=True), "end_date": Param("date", required=True)}
_ORDERS_PERIOD = "order_date >= :start_date AND order_date < :end_date"

TEMPLATES: tuple = (
    Template(
        "avg_delivery_time",
        "Average delivery time (order placed to delivered) in minutes, plus order count.",
        f"SELECT ROUND(AVG(order_to_delivery_minutes)::numeric, 2) AS avg_delivery_minutes, COUNT(*) AS orders "
        f"FROM datra.v_ai_orders WHERE {_ORDERS_PERIOD}",
        _P, ("avg_delivery_minutes", "orders"), {"avg_delivery_minutes": "minutes", "orders": "orders"},
        {"kind": "kpi"}, "Denominator: orders in the period with a delivery time.",
    ),
    Template(
        "on_time_rate",
        "Share of orders with delivery_status 'On Time'.",
        f"SELECT ROUND((SUM(CASE WHEN delivery_status = 'On Time' THEN 1 ELSE 0 END) * 1.0 / NULLIF(COUNT(*), 0))::numeric, 4) AS on_time_rate, "
        f"COUNT(*) AS orders FROM datra.v_ai_orders WHERE {_ORDERS_PERIOD}",
        _P, ("on_time_rate", "orders"), {"on_time_rate": "ratio", "orders": "orders"}, {"kind": "kpi"},
        "Denominator: all orders in the period.",
    ),
    Template(
        "order_summary",
        "Order count, total sales (order_total) and average order value for a period.",
        f"SELECT COUNT(*) AS orders, ROUND(SUM(order_total)::numeric, 2) AS total_sales_inr, "
        f"ROUND((SUM(order_total) / NULLIF(COUNT(*), 0))::numeric, 2) AS avg_order_value_inr "
        f"FROM datra.v_ai_orders WHERE {_ORDERS_PERIOD}",
        _P, ("orders", "total_sales_inr", "avg_order_value_inr"),
        {"total_sales_inr": "INR", "avg_order_value_inr": "INR"}, {"kind": "kpi"},
        "Every order has a delivery time, so all orders count as delivered; no cancellations exist.",
    ),
    Template(
        "monthly_revenue_by_category",
        "Monthly revenue (SUM of line_total) by product category.",
        f"SELECT order_month, category, ROUND(SUM(line_total)::numeric, 2) AS revenue_inr "
        f"FROM datra.v_ai_order_items WHERE {_ORDERS_PERIOD} GROUP BY order_month, category ORDER BY order_month, category",
        _P, ("order_month", "category", "revenue_inr"), {"revenue_inr": "INR"},
        {"kind": "line", "x": "order_month", "y": "revenue_inr", "series": "category"},
        "Line-level revenue; order_total is not summed to avoid double counting.",
    ),
    Template(
        "monthly_orders_and_sales",
        "Monthly order count and total sales.",
        f"SELECT order_month, COUNT(*) AS orders, ROUND(SUM(order_total)::numeric, 2) AS total_sales_inr "
        f"FROM datra.v_ai_orders WHERE {_ORDERS_PERIOD} GROUP BY order_month ORDER BY order_month",
        _P, ("order_month", "orders", "total_sales_inr"), {"total_sales_inr": "INR"},
        {"kind": "line", "x": "order_month", "y": "total_sales_inr"},
    ),
    Template(
        "monthly_delivery_time",
        "Average delivery minutes and on-time rate by month.",
        f"SELECT order_month, ROUND(AVG(order_to_delivery_minutes)::numeric, 2) AS avg_delivery_minutes, "
        f"ROUND((SUM(CASE WHEN delivery_status = 'On Time' THEN 1 ELSE 0 END) * 1.0 / NULLIF(COUNT(*), 0))::numeric, 4) AS on_time_rate, "
        f"COUNT(*) AS orders FROM datra.v_ai_orders WHERE {_ORDERS_PERIOD} GROUP BY order_month ORDER BY order_month",
        _P, ("order_month", "avg_delivery_minutes", "on_time_rate", "orders"),
        {"avg_delivery_minutes": "minutes", "on_time_rate": "ratio"},
        {"kind": "line", "x": "order_month", "y": "avg_delivery_minutes"},
    ),
    Template(
        "monthly_avg_rating",
        "Average customer rating (1-5) and feedback count by month.",
        "SELECT feedback_month, ROUND(AVG(rating)::numeric, 3) AS avg_rating, COUNT(*) AS feedback "
        "FROM datra.v_ai_feedback WHERE feedback_date >= :start_date AND feedback_date < :end_date "
        "GROUP BY feedback_month ORDER BY feedback_month",
        _P, ("feedback_month", "avg_rating", "feedback"), {"avg_rating": "1-5"},
        {"kind": "line", "x": "feedback_month", "y": "avg_rating"},
    ),
    Template(
        "monthly_rating_vs_delivery",
        "Monthly average rating next to delivery time and on-time rate (for satisfaction questions; association only).",
        "WITH r AS (SELECT feedback_month AS period_month, AVG(rating) AS avg_rating, COUNT(*) AS feedback FROM datra.v_ai_feedback "
        "WHERE feedback_date >= :start_date AND feedback_date < :end_date GROUP BY feedback_month), "
        "d AS (SELECT order_month AS period_month, AVG(order_to_delivery_minutes) AS avg_delivery_minutes, "
        "SUM(CASE WHEN delivery_status = 'On Time' THEN 1 ELSE 0 END) * 1.0 / NULLIF(COUNT(*), 0) AS on_time_rate FROM datra.v_ai_orders "
        "WHERE order_date >= :start_date AND order_date < :end_date GROUP BY order_month) "
        "SELECT r.period_month, ROUND(r.avg_rating::numeric, 3) AS avg_rating, r.feedback, "
        "ROUND(d.avg_delivery_minutes::numeric, 2) AS avg_delivery_minutes, ROUND(d.on_time_rate::numeric, 4) AS on_time_rate "
        "FROM r JOIN d ON d.period_month = r.period_month ORDER BY r.period_month",
        _P, ("period_month", "avg_rating", "feedback", "avg_delivery_minutes", "on_time_rate"),
        {"avg_rating": "1-5", "avg_delivery_minutes": "minutes", "on_time_rate": "ratio"},
        {"kind": "line", "x": "period_month", "y": "avg_rating"},
        "Feedback month and order month are aligned by calendar month. Co-movement is not evidence of cause.",
    ),
    Template(
        "lowest_rated_areas",
        "Areas with the lowest average rating (minimum feedback count enforced).",
        "SELECT area, ROUND(AVG(rating)::numeric, 3) AS avg_rating, COUNT(*) AS feedback "
        "FROM datra.v_ai_feedback WHERE feedback_date >= :start_date AND feedback_date < :end_date "
        "GROUP BY area HAVING COUNT(*) >= :min_feedback ORDER BY avg_rating ASC, feedback DESC, area ASC LIMIT :limit_n",
        {**_P, "min_feedback": Param("int", 5), "limit_n": Param("int", 10)},
        ("area", "avg_rating", "feedback"), {"avg_rating": "1-5"},
        {"kind": "bar", "x": "area", "y": "avg_rating"},
        "Areas are customers' registered areas. Small samples per area are noisy: min_feedback guards that.",
    ),
    Template(
        "feedback_counts_by_category",
        "Exact feedback counts by category and sentiment (structured labels).",
        "SELECT feedback_category, sentiment, COUNT(*) AS feedback FROM datra.v_ai_feedback "
        "WHERE feedback_date >= :start_date AND feedback_date < :end_date "
        "GROUP BY feedback_category, sentiment ORDER BY feedback_category, sentiment",
        _P, ("feedback_category", "sentiment", "feedback"), {}, {"kind": "bar", "x": "feedback_category", "y": "feedback", "series": "sentiment"},
    ),
    Template(
        "demand_by_hour",
        "Orders by hour of day.",
        f"SELECT order_hour_of_day, COUNT(*) AS orders FROM datra.v_ai_orders WHERE {_ORDERS_PERIOD} "
        "GROUP BY order_hour_of_day ORDER BY order_hour_of_day",
        _P, ("order_hour_of_day", "orders"), {}, {"kind": "bar", "x": "order_hour_of_day", "y": "orders"},
    ),
    Template(
        "marketing_by_channel",
        "Marketing CTR, conversion rate and ROAS by channel (aggregate ratios).",
        "SELECT channel, SUM(impressions) AS impressions, SUM(clicks) AS clicks, SUM(conversions) AS conversions, "
        "ROUND(SUM(spend)::numeric, 2) AS spend_inr, ROUND(SUM(revenue_generated)::numeric, 2) AS revenue_inr, "
        "ROUND((SUM(clicks) * 1.0 / NULLIF(SUM(impressions), 0))::numeric, 4) AS ctr, "
        "ROUND((SUM(revenue_generated) / NULLIF(SUM(spend), 0))::numeric, 3) AS roas "
        "FROM datra.v_ai_marketing WHERE campaign_date >= :start_date AND campaign_date < :end_date GROUP BY channel ORDER BY channel",
        _P, ("channel", "impressions", "clicks", "conversions", "spend_inr", "revenue_inr", "ctr", "roas"),
        {"spend_inr": "INR", "revenue_inr": "INR", "ctr": "ratio", "roas": "ratio"}, {"kind": "bar", "x": "channel", "y": "roas"},
        "Associations only; marketing attribution is not established.",
    ),
)

TEMPLATE_BY_ID = {t.id: t for t in TEMPLATES}


def describe_templates() -> str:
    lines = ["Approved templates (prefer these; params are bound values):"]
    for t in TEMPLATES:
        ps = ", ".join(f"{k}:{p.type}{'' if p.required else '=' + str(p.default)}" for k, p in t.params.items())
        lines.append(f"- {t.id}({ps}): {t.description}")
    return "\n".join(lines)


def bind_params(template: Template, supplied: dict) -> dict:
    """Fill defaults, require mandatory params, coerce types. Raises ValueError (code only)."""
    out = {}
    for name, spec in template.params.items():
        val = supplied.get(name, spec.default)
        if val is None:
            if spec.required:
                raise ValueError("missing_param")
            continue
        if spec.type == "date":
            try:
                out[name] = date.fromisoformat(str(val)[:10])
            except ValueError:
                raise ValueError("bad_date_param") from None
        elif spec.type == "int":
            try:
                out[name] = max(0, min(int(val), 1000))
            except (TypeError, ValueError):
                raise ValueError("bad_int_param") from None
        else:
            out[name] = str(val)[:100]
    return out
