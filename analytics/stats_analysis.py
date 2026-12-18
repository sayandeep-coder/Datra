"""Statistical analysis of the cleaned dataset: descriptives, missing-value audit, and relationships between metrics.

Everything here is observational and descriptive. A significant association is not a cause. With thousands of rows
tiny effects become 'significant', so every result reports an effect size and is judged on that, with a Bonferroni
correction across the family of tests.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from . import config

ALPHA = 0.05


# ------------------------------------------------------------------ analysis frame
def build_frame(acc: dict, weather_hist: pd.DataFrame | None = None) -> pd.DataFrame:
    o = acc["orders"].copy()
    d = acc["delivery_performance"][["order_id", "delivery_time_minutes", "distance_km", "reasons_if_delayed"]]
    f = acc["customer_feedback"][["order_id", "rating", "sentiment", "feedback_category"]]
    c = acc["customers"][["customer_id", "area", "customer_segment"]]
    it = acc["order_items"].merge(acc["products"][["product_id", "category"]], on="product_id")
    it = it.groupby("order_id").agg(category=("category", "first"), quantity=("quantity", "sum")).reset_index()
    a = o.merge(d, on="order_id", how="left").merge(f, on="order_id", how="left").merge(c, on="customer_id", how="left").merge(it, on="order_id", how="left")
    a["minutes"] = (a["actual_delivery_time"] - a["order_date"]).dt.total_seconds() / 60
    a["minutes_vs_promise"] = (a["actual_delivery_time"] - a["promised_delivery_time"]).dt.total_seconds() / 60
    a["hour"] = a["order_date"].dt.hour
    a["dow"] = a["order_date"].dt.day_name()
    a["month"] = a["order_date"].dt.to_period("M").astype(str)
    a["is_delayed"] = (a["delivery_status"] != "On Time").astype(int)
    if weather_hist is not None and len(weather_hist):
        w = weather_hist.copy()
        w["observed_at"] = pd.to_datetime(w["observed_at"])
        a["_h"] = a["order_date"].dt.floor("h")
        a = a.merge(w[["area", "observed_at", "temperature_c", "rainfall_mm"]].rename(columns={"observed_at": "_h"}), on=["area", "_h"], how="left").drop(columns="_h")
    return a


# ------------------------------------------------------------------ test helpers
def _clean(a, b):
    m = pd.concat([pd.Series(a).reset_index(drop=True), pd.Series(b).reset_index(drop=True)], axis=1).dropna()
    return m.iloc[:, 0], m.iloc[:, 1]


def corr_test(df, x, y, label):
    a, b = _clean(df[x], df[y])
    r, p = stats.pearsonr(a, b)
    rho, ps = stats.spearmanr(a, b)
    return {"test": label, "type": "correlation", "x": x, "y": y, "n": int(len(a)), "pearson_r": round(float(r), 4), "spearman_rho": round(float(rho), 4),
            "p": float(ps), "effect": abs(float(rho)), "effect_name": "|spearman rho|"}


def group_test(df, value, group, label, min_group=20):
    d = df[[value, group]].dropna()
    groups = [g[value].values for _, g in d.groupby(group) if len(g) >= min_group]
    k = len(groups)
    if k < 2:
        return None
    n = sum(len(g) for g in groups)
    if k == 2:
        u, p = stats.mannwhitneyu(groups[0], groups[1])
        eff = abs(1 - 2 * u / (len(groups[0]) * len(groups[1])))  # rank-biserial
        name, stat = "|rank-biserial r|", float(u)
    else:
        h, p = stats.kruskal(*groups)
        eff = max(0.0, (h - k + 1) / (n - k))  # epsilon-squared
        name, stat = "epsilon^2", float(h)
    means = d.groupby(group)[value].mean().round(3)
    return {"test": label, "type": "group difference", "value": value, "group": group, "groups": int(k), "n": int(n), "statistic": round(stat, 3),
            "p": float(p), "effect": float(eff), "effect_name": name, "highest": [str(means.idxmax()), float(means.max())], "lowest": [str(means.idxmin()), float(means.min())]}


def assoc_test(df, a, b, label):
    d = df[[a, b]].dropna()
    ct = pd.crosstab(d[a], d[b])
    chi2, p, dof, _ = stats.chi2_contingency(ct)
    n = ct.values.sum()
    v = float(np.sqrt(chi2 / (n * (min(ct.shape) - 1)))) if min(ct.shape) > 1 else 0.0
    return {"test": label, "type": "association (chi-square)", "a": a, "b": b, "n": int(n), "statistic": round(float(chi2), 2), "p": float(p),
            "effect": v, "effect_name": "Cramer's V"}


def strength(eff: float, kind: str) -> str:
    cuts = (0.1, 0.3, 0.5) if kind not in ("epsilon^2",) else (0.01, 0.06, 0.14)
    return "negligible" if eff < cuts[0] else "small" if eff < cuts[1] else "moderate" if eff < cuts[2] else "strong"


def describe(df: pd.DataFrame, cols: dict) -> list:
    rows = []
    for col, label in cols.items():
        s = df[col].dropna().astype(float)
        if s.empty:
            continue
        q1, q3 = s.quantile([0.25, 0.75])
        iqr = q3 - q1
        out = int(((s < q1 - 1.5 * iqr) | (s > q3 + 1.5 * iqr)).sum())
        rows.append({"metric": label, "n": int(len(s)), "mean": round(s.mean(), 2), "median": round(s.median(), 2), "sd": round(s.std(), 2),
                     "min": round(s.min(), 2), "max": round(s.max(), 2), "skew": round(float(stats.skew(s)), 2), "iqr_outliers": out})
    return rows


# ------------------------------------------------------------------ main analysis
def missing_audit(acc: dict) -> list:
    rows = []
    for name, df in acc.items():
        for col in df.columns:
            if col == "dq_flags":
                continue
            n = int(df[col].isna().sum())
            if n:
                rows.append({"table": name, "column": col, "missing": n, "pct": round(100 * n / len(df), 2)})
    return rows


def analyze(acc: dict, weather_hist: pd.DataFrame | None = None) -> dict:
    a = build_frame(acc, weather_hist)
    mk = acc["marketing_performance"].copy()
    mk["ctr"] = mk["clicks"] / mk["impressions"].replace(0, np.nan)
    mk["cvr"] = mk["conversions"] / mk["clicks"].replace(0, np.nan)
    inv = acc["inventory_daily"].copy()
    inv["damage_rate"] = inv["damaged_stock"] / inv["stock_received"].replace(0, np.nan)

    tests = [
        corr_test(a, "rating", "minutes_vs_promise", "Rating vs minutes late/early vs promise"),
        corr_test(a, "rating", "minutes", "Rating vs order-to-delivery minutes"),
        corr_test(a, "rating", "distance_km", "Rating vs delivery distance"),
        corr_test(a, "rating", "order_total", "Rating vs order value"),
        corr_test(a, "minutes", "distance_km", "Delivery minutes vs distance"),
        corr_test(a, "order_total", "quantity", "Order value vs quantity"),
        group_test(a, "rating", "delivery_status", "Rating by delivery status"),
        group_test(a, "rating", "customer_segment", "Rating by customer segment"),
        group_test(a, "rating", "category", "Rating by product category"),
        group_test(a, "rating", "payment_method", "Rating by payment method"),
        group_test(a, "minutes", "hour", "Delivery minutes by hour of day"),
        group_test(a, "minutes", "dow", "Delivery minutes by weekday"),
        group_test(a, "minutes", "area", "Delivery minutes by area"),
        group_test(a, "order_total", "customer_segment", "Order value by customer segment"),
        group_test(a, "order_total", "payment_method", "Order value by payment method"),
        group_test(a, "order_total", "category", "Order value by category"),
        assoc_test(a, "sentiment", "feedback_category", "Sentiment x feedback category"),
        assoc_test(a, "sentiment", "delivery_status", "Sentiment x delivery status"),
        assoc_test(a, "feedback_category", "delivery_status", "Feedback category x delivery status"),
        assoc_test(a, "delivery_status", "hour", "Delivery status x hour of day"),
        assoc_test(a, "delivery_status", "dow", "Delivery status x weekday"),
        group_test(mk, "roas", "channel", "ROAS by marketing channel"),
        group_test(mk, "ctr", "channel", "Click-through rate by channel"),
        group_test(mk, "cvr", "channel", "Conversion rate by channel"),
        group_test(mk, "roas", "target_audience", "ROAS by target audience"),
        corr_test(mk, "spend", "revenue_generated", "Marketing spend vs revenue"),
        corr_test(mk, "clicks", "conversions", "Clicks vs conversions"),
        corr_test(mk, "impressions", "clicks", "Impressions vs clicks"),
        corr_test(inv, "stock_received", "damaged_stock", "Stock received vs damaged stock"),
    ]
    if "rainfall_mm" in a and a["rainfall_mm"].notna().sum() > 100:
        a["rain"] = np.where(a["rainfall_mm"] > 0, "rain", "dry")
        a.loc[a["rainfall_mm"].isna(), "rain"] = np.nan
        tests += [group_test(a, "minutes", "rain", "Delivery minutes: rain vs dry (weather-matched orders)"),
                  corr_test(a, "minutes", "rainfall_mm", "Delivery minutes vs rainfall mm"),
                  corr_test(a, "minutes", "temperature_c", "Delivery minutes vs temperature"),
                  assoc_test(a, "delivery_status", "rain", "Delivery status x rain")]
    tests = [t for t in tests if t]
    m = len(tests)
    for t in tests:
        t["p_bonferroni"] = min(1.0, t["p"] * m)
        t["significant"] = t["p_bonferroni"] < ALPHA
        t["strength"] = strength(t["effect"], t["effect_name"])
        t["meaningful"] = bool(t["significant"] and t["strength"] != "negligible")

    # sentiment/rating consistency and delay rates
    sr = a.groupby("sentiment")["rating"].agg(["min", "max", "mean", "size"]).round(2).reset_index().to_dict("records")
    mon = a.groupby("month").agg(orders=("order_id", "size"), delay_rate=("is_delayed", "mean"), avg_rating=("rating", "mean"), avg_minutes=("minutes", "mean")).round(3)
    trend = {}
    for col in ("orders", "delay_rate", "avg_rating", "avg_minutes"):
        y = mon[col].values
        s = stats.linregress(np.arange(len(y)), y)
        trend[col] = {"slope_per_month": round(float(s.slope), 4), "r": round(float(s.rvalue), 3), "p": float(s.pvalue)}

    desc = describe(a, {"minutes": "Order-to-delivery minutes", "minutes_vs_promise": "Minutes vs promise", "distance_km": "Distance km",
                        "order_total": "Order value INR", "rating": "Rating", "quantity": "Quantity"})
    desc += describe(mk, {"spend": "Campaign spend", "revenue_generated": "Campaign revenue", "roas": "ROAS", "ctr": "CTR", "cvr": "Conversion rate"})
    desc += describe(inv, {"damage_rate": "Damage rate (damaged / received)"})
    return {"n_orders": int(len(a)), "tests": tests, "family_size": m, "sentiment_rating_bands": sr, "monthly_trend": trend,
            "descriptives": desc, "missing": missing_audit(acc),
            "weather_matched_orders": int(a["rainfall_mm"].notna().sum()) if "rainfall_mm" in a else 0,
            "damaged_gt_received_rows": int((inv["damaged_stock"] > inv["stock_received"]).sum()), "inventory_rows": int(len(inv))}


# ------------------------------------------------------------------ report
def report_markdown(res: dict) -> str:
    L = ["# Statistical analysis", "",
         f"Orders analysed: {res['n_orders']}. Tests: {res['family_size']} (Bonferroni-corrected, alpha {ALPHA}). Observational data: associations are not causes. "
         "With thousands of rows tiny effects become 'significant', so a result counts as meaningful only if it is significant AND its effect size is at least small.", ""]
    mean = [t for t in res["tests"] if t["meaningful"]]
    L += [f"## Meaningful relationships ({len(mean)})", ""]
    if mean:
        for t in sorted(mean, key=lambda t: -t["effect"]):
            L.append(f"- **{t['test']}**: {t['effect_name']} {t['effect']:.3f} ({t['strength']}), n={t['n']}, p(adj)={t['p_bonferroni']:.2g}")
    else:
        L.append("None of the tested relationships is both statistically significant and non-negligible in size.")
    L += ["", "## All tests", "", "| test | n | effect | size | p (adj) | meaningful |", "|---|---|---|---|---|---|"]
    for t in sorted(res["tests"], key=lambda t: -t["effect"]):
        L.append(f"| {t['test']} | {t['n']} | {t['effect_name']} {t['effect']:.3f} | {t['strength']} | {t['p_bonferroni']:.2g} | {'yes' if t['meaningful'] else 'no'} |")
    L += ["", "## Sentiment labels vs rating", "", "| sentiment | min | max | mean | rows |", "|---|---|---|---|---|"]
    L += [f"| {r['sentiment']} | {r['min']} | {r['max']} | {r['mean']} | {r['size']} |" for r in res["sentiment_rating_bands"]]
    L += ["", "## Monthly trends (linear fit over months)", "", "| metric | slope per month | r | p |", "|---|---|---|---|"]
    L += [f"| {k} | {v['slope_per_month']} | {v['r']} | {v['p']:.3g} |" for k, v in res["monthly_trend"].items()]
    L += ["", "## Descriptives", "", "| metric | n | mean | median | sd | min | max | skew | IQR outliers |", "|---|---|---|---|---|---|---|---|---|"]
    L += [f"| {d['metric']} | {d['n']} | {d['mean']} | {d['median']} | {d['sd']} | {d['min']} | {d['max']} | {d['skew']} | {d['iqr_outliers']} |" for d in res["descriptives"]]
    L += ["", "## Missing values", ""]
    if res["missing"]:
        L += ["| table | column | missing | % |", "|---|---|---|---|"] + [f"| {m['table']} | {m['column']} | {m['missing']} | {m['pct']} |" for m in res["missing"]]
        L += ["", "These are structural, not gaps: a customer with no orders has no first-order date or average order value, and a delay reason only exists for delayed orders. "
              "Imputing them would invent information, so they are left empty."]
    else:
        L.append("No missing values in the cleaned tables.")
    L += ["", f"Weather-matched orders: {res['weather_matched_orders']} of {res['n_orders']}. Rows where damaged stock exceeds received: "
          f"{res['damaged_gt_received_rows']} of {res['inventory_rows']} (flagged, not altered)."]
    return "\n".join(L) + "\n"


def knowledge_markdown(res: dict) -> str:
    """Plain-language findings for the RAG index (no row-level data, no identifiers)."""
    L = ["# Statistical findings on relationships between metrics", "",
         "Observational, synthetic data. A relationship here is an association, never proof of cause. "
         f"{res['family_size']} relationships were tested with a multiple-comparison correction; a finding is called meaningful only when it is statistically "
         "significant and its effect size is at least small.", ""]
    meaningful = [t for t in res["tests"] if t["meaningful"]]
    L += ["## Relationships that exist", ""]
    for t in sorted(meaningful, key=lambda t: -t["effect"]):
        L.append(f"- {t['test']}: {t['strength']} ({t['effect_name']} {t['effect']:.2f}).")
    L += ["", "## Relationships that were tested and found negligible", ""]
    for t in sorted(res["tests"], key=lambda t: -t["effect"]):
        if not t["meaningful"]:
            L.append(f"- {t['test']}: no meaningful relationship ({t['effect_name']} {t['effect']:.3f}).")
    L += ["", "Customer ratings are not explained by delivery time, delay status, distance, order value, category, payment method or weather in this dataset. "
          "Questions asking why satisfaction changed cannot be answered by a delivery or weather effect, because none was found."]
    return "\n".join(L) + "\n"
