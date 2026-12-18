"""Business KPIs computed from sanitized processed tables.

Each metric returns (DataFrame, definition). Definitions state denominator,
units, filters, date range and source so results are auditable. No causal
claims; aggregates only; joins are grain-safe (order_items aggregated per
order before joining, never summing order_total across item rows).
"""
from __future__ import annotations

import pandas as pd


def _range(s: pd.Series) -> str:
    return f"{s.min():%Y-%m-%d} to {s.max():%Y-%m-%d}" if len(s) else "n/a"


def _d(metric, definition, denominator, unit, filters, source, dates):
    return {"metric": metric, "definition": definition, "denominator": denominator, "unit": unit,
            "filters": filters, "source": source, "date_range": dates}


def headline(t: dict):
    o = t["orders"]
    delivered = o[o["actual_delivery_time"].notna()]
    n = len(o)
    row = {
        "order_count": n,
        "delivered_sales_inr": round(float(delivered["order_total"].sum()), 2),
        "avg_order_value_inr": round(float(o["order_total"].sum() / n), 2) if n else None,
        "on_time_rate": round(float((o["delivery_status"] == "On Time").sum() / n), 4) if n else None,
    }
    if "customer_feedback" in t and len(t["customer_feedback"]):
        row["avg_rating_1_to_5"] = round(float(t["customer_feedback"]["rating"].mean()), 3)
    mins = (o["actual_delivery_time"] - o["order_date"]).dt.total_seconds() / 60
    row["avg_order_to_delivery_minutes"] = round(float(mins.mean()), 2) if mins.notna().any() else None
    df = pd.DataFrame([row])
    d = _d("headline", "Order count, delivered sales, AOV, on-time rate, avg rating, avg order-to-delivery time",
           "AOV and on-time: all orders; sales: orders with an actual delivery time", "INR / ratio / minutes",
           "No cancellation status exists in the data, so every order with a delivery time is treated as delivered",
           "orders, customer_feedback", _range(o["order_date"]))
    return df, d


def status_distribution(t: dict):
    o = t["orders"]
    df = o["delivery_status"].value_counts().rename_axis("delivery_status").reset_index(name="orders")
    df["share"] = (df["orders"] / len(o)).round(4)
    return df, _d("status_distribution", "Orders by delivery_status", "all orders", "count / share",
                  "Cancellation statuses are not present in the source; cancellation rate is unsupported",
                  "orders", _range(o["order_date"]))


def demand_by_hour(t: dict):
    o = t["orders"]
    df = o.groupby(o["order_date"].dt.hour).size().rename_axis("hour_of_day").reset_index(name="orders")
    return df, _d("demand_by_hour", "Orders by hour of order_date", "all orders", "count", "none", "orders", _range(o["order_date"]))


def demand_by_area(t: dict, top: int = 25):
    o = t["orders"].merge(t["customers"][["customer_id", "area"]], on="customer_id", how="left")
    df = (o.groupby("area", dropna=False).agg(orders=("order_id", "size"), sales_inr=("order_total", "sum"))
          .sort_values("orders", ascending=False).head(top).reset_index())
    df["sales_inr"] = df["sales_inr"].round(2)
    return df, _d("demand_by_area", f"Top {top} areas by orders", "all orders", "count / INR",
                  "Area is the customer's registered area, not a verified delivery location", "orders, customers", _range(t["orders"]["order_date"]))


def category_sales(t: dict):
    items = t["order_items"].merge(t["products"][["product_id", "category"]], on="product_id", how="left")
    items["line_total"] = items["quantity"].astype("float64") * items["unit_price"]
    df = (items.groupby("category", dropna=False).agg(units=("quantity", "sum"), sales_inr=("line_total", "sum"))
          .sort_values("sales_inr", ascending=False).reset_index())
    df["sales_inr"] = df["sales_inr"].round(2)
    o = t["orders"]
    return df, _d("category_sales", "sum(quantity * unit_price) by product category", "n/a (sum)", "INR / units",
                  "Line-level from order_items; order_total is not summed to avoid double counting", "order_items, products", _range(o["order_date"]))


def feedback_patterns(t: dict):
    f = t["customer_feedback"]
    df = (f.groupby(["feedback_category", "sentiment"]).agg(feedback=("feedback_id", "size"), avg_rating=("rating", "mean"))
          .reset_index())
    df["avg_rating"] = df["avg_rating"].round(3)
    return df, _d("feedback_patterns", "Feedback count and mean rating by category and sentiment", "feedback rows", "count / 1-5",
                  "Redacted text is not analysed here", "customer_feedback", _range(f["feedback_date"]))


def inventory_monthly(t: dict):
    out = {}
    if "inventory_daily" in t:
        i = t["inventory_daily"]
        g = i.groupby(i["stock_date"].dt.to_period("M")).agg(stock_received=("stock_received", "sum"), damaged_stock=("damaged_stock", "sum")).reset_index()
        g["stock_date"] = g["stock_date"].astype(str)
        g["damage_rate"] = (g["damaged_stock"] / g["stock_received"]).round(4)
        out["inventory_daily"] = (g.rename(columns={"stock_date": "month"}), _d(
            "inventory_daily_monthly", "Damaged / received units per month", "sum(stock_received)", "ratio",
            "Daily and alternate inventory files are NOT combined; rows where damaged > received are flagged", "inventory_daily", _range(i["stock_date"])))
    if "inventory_alternate" in t:
        a = t["inventory_alternate"]
        g = a.groupby("period_month").agg(stock_received=("stock_received", "sum"), damaged_stock=("damaged_stock", "sum")).reset_index()
        g["damage_rate"] = (g["damaged_stock"] / g["stock_received"]).round(4)
        g["period_month"] = g["period_month"].dt.strftime("%Y-%m")
        out["inventory_alternate"] = (g, _d(
            "inventory_alternate_monthly", "Damaged / received units per month", "sum(stock_received)", "ratio",
            "Monthly grain with repeated (product, month) rows; kept separate from inventory_daily", "inventory_alternate", _range(a["period_month"])))
    return out


def marketing_by_channel(t: dict):
    m = t["marketing_performance"]
    g = m.groupby("channel").agg(impressions=("impressions", "sum"), clicks=("clicks", "sum"), conversions=("conversions", "sum"),
                                 spend_inr=("spend", "sum"), revenue_inr=("revenue_generated", "sum")).reset_index()
    g["ctr"] = (g["clicks"] / g["impressions"]).round(4)
    g["conversion_rate"] = (g["conversions"] / g["clicks"]).round(4)
    g["roas"] = (g["revenue_inr"] / g["spend_inr"]).round(3)
    g[["spend_inr", "revenue_inr"]] = g[["spend_inr", "revenue_inr"]].round(2)
    return g, _d("marketing_by_channel", "CTR = clicks/impressions; conversion rate = conversions/clicks; ROAS = revenue/spend (aggregate ratios, not mean of row ratios)",
                 "impressions / clicks / spend", "ratio", "Associations only; attribution is not established",
                 "marketing_performance", _range(m["campaign_date"]))


def compute_all(t: dict) -> dict:
    """Return {name: (DataFrame, definition)} for every metric the loaded tables support."""
    res = {}
    if "orders" in t:
        res["headline"] = headline(t)
        res["status_distribution"] = status_distribution(t)
        res["demand_by_hour"] = demand_by_hour(t)
        if "customers" in t:
            res["demand_by_area"] = demand_by_area(t)
        if "order_items" in t and "products" in t:
            res["category_sales"] = category_sales(t)
    if "customer_feedback" in t:
        res["feedback_patterns"] = feedback_patterns(t)
    for k, v in inventory_monthly(t).items():
        res[f"{k}_monthly"] = v
    if "marketing_performance" in t:
        res["marketing_by_channel"] = marketing_by_channel(t)
    return res


def _md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for row in df.itertuples(index=False, name=None):
        lines.append("| " + " | ".join(str(v) for v in row) + " |")
    return "\n".join(lines)


def kpi_markdown(results: dict) -> str:
    L = ["# KPI report", "", "Synthetic data; descriptive statistics only, no causal claims.", ""]
    for name, (df, d) in results.items():
        L += [f"## {name}", "", f"- **Definition:** {d['definition']}", f"- **Denominator:** {d['denominator']}",
              f"- **Unit:** {d['unit']}", f"- **Filters/caveats:** {d['filters']}", f"- **Source:** {d['source']}",
              f"- **Date range:** {d['date_range']}", "", _md_table(df), ""]
    return "\n".join(L)
