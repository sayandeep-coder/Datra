import pandas as pd
import pytest

from analytics import enrichment as en
from analytics.cleaning import redact_text
from analytics.stats_analysis import analyze, corr_test, group_test, assoc_test, strength
from intelligence.rag.documents import looks_like_contact


def _fixture(n=400):
    import numpy as np
    rng = np.random.default_rng(1)
    cats = ["Delivery", "Customer Service", "Product Quality", "App Experience"]
    sents = ["Negative", "Neutral", "Positive"]
    fb = pd.DataFrame({"feedback_id": [str(i) for i in range(n)], "order_id": [str(i) for i in range(n)],
                       "rating": rng.integers(1, 6, n).astype(str), "feedback_category": rng.choice(cats, n), "sentiment": rng.choice(sents, n)})
    orders = pd.DataFrame({"order_id": fb["order_id"], "delivery_status": rng.choice(["On Time", "Slightly Delayed", "Significantly Delayed"], n)})
    items = pd.DataFrame({"order_id": fb["order_id"], "product_id": "p1"})
    prod = pd.DataFrame({"product_id": ["p1"], "category": ["Dairy & Breakfast"]})
    return fb, orders, items, prod


def test_enriched_text_matches_labels_and_delivery_outcome():
    fb, orders, items, prod = _fixture()
    out = en.enrich_feedback(fb, orders, items, prod).merge(fb, on="feedback_id").merge(orders, on="order_id")
    late = out[out["feedback_topic"] == "late_delivery"]
    fast = out[out["feedback_topic"] == "delivery_fast"]
    assert len(late) and (late["delivery_status"] != "On Time").all()  # a late complaint never sits on an on-time order
    assert len(fast) and (fast["delivery_status"] == "On Time").all()
    for (cat, sent), g in out.groupby(["feedback_category", "sentiment"]):
        allowed = {t for (c, s, _), bank in en.T.items() if (c, s) == (cat, sent) for t, _ in bank}
        assert set(g["feedback_topic"]) <= allowed
    assert (out["feedback_text_source"] == en.SOURCE).all()


def test_enrichment_is_deterministic_varied_and_free_of_personal_data():
    fb, orders, items, prod = _fixture()
    a = en.enrich_feedback(fb, orders, items, prod)
    b = en.enrich_feedback(fb, orders, items, prod)
    assert a.equals(b)
    assert a["feedback_text_enriched"].nunique() > 60
    for t in a["feedback_text_enriched"].unique():
        assert not looks_like_contact(t) and redact_text(t) == t and "{" not in t


def test_registration_and_delay_corrections_keep_originals():
    cust = pd.DataFrame({"customer_id": ["a", "b", "c"], "registration_date": ["2024-05-01", "2024-01-01", "2024-03-01"],
                         "first_order_date": ["2024-04-01", "2024-02-01", None]})
    c = en.correct_customers(cust)
    assert list(c["registration_date_corrected"]) == ["2024-04-01", "2024-01-01", "2024-03-01"]
    assert list(c["registration_date_source"]) == ["corrected_to_first_order", "original", "original"]
    dp = pd.DataFrame({"order_id": ["1", "2", "3"], "delivery_status": ["On Time", "On Time", "Slightly Delayed"],
                       "reasons_if_delayed": ["Traffic", None, "Traffic"]})
    d = en.clean_delay_reasons(dp)
    assert d["delay_reason_clean"].isna().tolist() == [True, True, False]
    assert list(d["delay_reason_source"]) == ["cleared_on_time_order", "original", "original"]


def test_apply_all_adds_columns_without_changing_source_columns():
    fb, orders, items, prod = _fixture(50)
    fb["feedback_text_redacted"] = "x"
    cust = pd.DataFrame({"customer_id": ["a"], "registration_date": ["2024-05-01"], "first_order_date": ["2024-04-01"]})
    dp = pd.DataFrame({"order_id": orders["order_id"], "delivery_status": orders["delivery_status"], "reasons_if_delayed": "Traffic"})
    acc = {"customer_feedback": fb, "orders": orders, "order_items": items, "products": prod, "customers": cust, "delivery_performance": dp}
    out = en.apply_all(acc)
    pd.testing.assert_series_equal(out["customer_feedback"]["feedback_text_redacted"], fb["feedback_text_redacted"], check_names=False)
    assert {"feedback_text_enriched", "feedback_topic"} <= set(out["customer_feedback"].columns)
    again = en.apply_all({**acc, **out})  # idempotent when re-applied to its own output
    assert again["customer_feedback"]["feedback_text_enriched"].equals(out["customer_feedback"]["feedback_text_enriched"])
    assert out["delivery_performance"]["reasons_if_delayed"].eq("Traffic").all()  # original column kept


def test_statistics_detect_real_effects_and_ignore_noise():
    import numpy as np
    rng = np.random.default_rng(0)
    n = 3000
    df = pd.DataFrame({"x": rng.normal(size=n)})
    df["y_dep"] = df["x"] * 2 + rng.normal(size=n)
    df["y_noise"] = rng.normal(size=n)
    df["g"] = rng.choice(["a", "b", "c"], n)
    df["v"] = rng.normal(size=n) + (df["g"] == "a") * 1.5
    assert corr_test(df, "x", "y_dep", "dep")["effect"] > 0.7
    assert strength(corr_test(df, "x", "y_noise", "noise")["effect"], "|spearman rho|") == "negligible"
    g = group_test(df, "v", "g", "grp")
    assert g["strength"] if "strength" in g else g["effect"] > 0.06
    df["h"] = np.where(df["x"] > 0, "p", "q")
    assert assoc_test(df.assign(k=df["h"]), "h", "k", "same")["effect"] > 0.99  # identical variables: Cramer's V = 1


def test_analyze_runs_on_processed_data_if_present():
    from analytics import config
    if not (config.PROCESSED_DIR / "orders.csv").exists():
        pytest.skip("local processed data not present")
    from scripts.run_metrics import load_processed
    res = analyze(load_processed(), None)
    assert res["family_size"] >= 25 and all(0 <= t["p_bonferroni"] <= 1 for t in res["tests"])
    names = {t["test"] for t in res["tests"] if t["meaningful"]}
    assert "Rating vs order-to-delivery minutes" not in names  # no spurious delivery/rating finding
