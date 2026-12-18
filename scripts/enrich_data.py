"""Offline: apply dataset corrections + labelled synthetic feedback enrichment to Data/processed/*.csv (idempotent).

  python -m scripts.enrich_data          # run after:  python -m scripts.clean_data
Adds columns only; source columns are never changed. Documents what it did in reports/data_enrichment.md.
"""
import pandas as pd

from analytics import config
from analytics.enrichment import apply_all, enrich_feedback

TABLES = ["customers", "products", "orders", "order_items", "delivery_performance", "customer_feedback"]


def _read(name: str) -> pd.DataFrame:
    p = config.PROCESSED_DIR / f"{name}.csv"
    return pd.read_csv(p, dtype=str, keep_default_na=False, na_values=[""])


def main() -> int:
    if not (config.PROCESSED_DIR / "orders.csv").is_file():
        print("No processed data. Run: python -m scripts.clean_data")
        return 1
    acc = {t: _read(t) for t in TABLES}
    out = apply_all(acc)
    before_fb = acc["customer_feedback"]
    for name, df in out.items():
        df.to_csv(config.PROCESSED_DIR / f"{name}.csv", index=False)

    # ---- evidence for the report (text vs order facts, before/after)
    o = acc["orders"][["order_id", "delivery_status"]]
    old = before_fb.merge(o, on="order_id")
    late_old = old[old["feedback_text_redacted"].str.contains("Delivery was late", na=False)]
    fast_old = old[old["feedback_text_redacted"].str.contains("fast delivery", case=False, na=False)]
    new = out["customer_feedback"].merge(o, on="order_id")
    late_new = new[new["feedback_topic"] == "late_delivery"]
    fast_new = new[new["feedback_topic"] == "delivery_fast"]
    cust, dp = out["customers"], out["delivery_performance"]
    n_reg = int((cust["registration_date_source"] != "original").sum())
    n_dr = int((dp["delay_reason_source"] != "original").sum())
    topics = new.groupby(["sentiment", "feedback_topic"]).size().reset_index(name="rows").sort_values(["sentiment", "rows"], ascending=[True, False])
    lines = [
        "# Data corrections and enrichment", "",
        "Added by `python -m scripts.enrich_data`. Original columns are unchanged; every added value has a provenance column.", "",
        "## 1. Customers: registration date", f"- {n_reg} customers whose first order precedes their registration date now have `registration_date_corrected` = first order date "
        "(`registration_date_source = corrected_to_first_order`). Everyone else keeps the original date.", "",
        "## 2. Delivery reasons", f"- {n_dr} delay reasons attached to on-time deliveries are blank in `delay_reason_clean` (`delay_reason_source = cleared_on_time_order`); the original column is kept.", "",
        "## 3. Feedback text (SYNTHETIC enrichment)",
        f"- Original comments: {before_fb['feedback_text_redacted'].nunique()} distinct texts across {len(before_fb)} rows, unrelated to the order outcome.",
        f"  - 'Delivery was late' on on-time orders: {int((late_old['delivery_status'] == 'On Time').sum())} of {len(late_old)}.",
        f"  - 'fast delivery' on delayed orders: {int((fast_old['delivery_status'] != 'On Time').sum())} of {len(fast_old)}.",
        f"- `feedback_text_enriched`: {new['feedback_text_enriched'].nunique()} distinct texts, generated from templates (`feedback_text_source = synthetic_template_v1`) to agree with the "
        "existing category and sentiment labels and with each order's real delivery outcome.",
        f"  - late-delivery complaints on on-time orders: {int((late_new['delivery_status'] == 'On Time').sum())} of {len(late_new)}; "
        f"'fast delivery' praise on delayed orders: {int((fast_new['delivery_status'] != 'On Time').sum())} of {len(fast_new)}.",
        "- `feedback_topic` is a structured label for the theme, so theme counts can be answered exactly with SQL.",
        "- Ratings, sentiment, category and every numeric column are NOT changed. Because the text now agrees with the labels and delivery status, text-vs-label "
        "associations are by construction, not a discovery. The statistical report describes the original numeric data only.", "",
        "| sentiment | topic | rows |", "|---|---|---|"] + [f"| {r.sentiment} | {r.feedback_topic} | {r.rows} |" for r in topics.itertuples()]
    (config.REPORTS_DIR / "data_enrichment.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"registration corrected: {n_reg} | delay reasons cleared: {n_dr} | enriched texts: {new['feedback_text_enriched'].nunique()} distinct "
          f"| late complaints on on-time orders: {int((late_new['delivery_status'] == 'On Time').sum())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
