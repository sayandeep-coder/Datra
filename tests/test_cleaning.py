import pandas as pd

from analytics.cleaning import redact_text
from analytics.config import SPECS


def reasons(rejects, table):
    return set(rejects[table]["reject_reason"].str.split(";").explode())


def test_pii_columns_never_persisted(cleaned):
    acc, rej, _ = cleaned
    banned = {"customer_name", "email", "phone", "address"}
    assert not banned & set(acc["customers"].columns)
    assert not banned & set(rej["customers"].columns)


def test_duplicate_key_and_bad_category_quarantined(cleaned):
    acc, rej, _ = cleaned
    assert list(acc["customers"]["customer_id"]) == [1, 2]
    assert acc["customers"].loc[1, "customer_segment"] == "New"  # normalised case
    assert "duplicate_key" in reasons(rej, "customers")


def test_orders_rules(cleaned):
    acc, rej, _ = cleaned
    assert set(acc["orders"]["order_id"]) == {100, 101}
    r = reasons(rej, "orders")
    assert {"orphan_customer_id", "promised_before_order", "negative_order_total"} <= r


def test_children_require_parents(cleaned):
    acc, rej, _ = cleaned
    assert len(acc["order_items"]) == 2
    assert {"orphan_product_id", "non_positive_quantity"} <= reasons(rej, "order_items")


def test_feedback_redacted_and_checked(cleaned):
    acc, rej, _ = cleaned
    fb = acc["customer_feedback"]
    text = fb.loc[fb["feedback_id"] == 1, "feedback_text_redacted"].iloc[0]
    assert "@" not in text and "98765" not in text and "[EMAIL]" in text and "[PHONE]" in text
    assert "out_of_range_rating" in reasons(rej, "customer_feedback")
    assert "feedback_customer_mismatch" in reasons(rej, "customer_feedback")


def test_inventory_dates_negatives_and_flags(cleaned):
    acc, rej, _ = cleaned
    daily = acc["inventory_daily"]
    assert daily["stock_date"].min() == pd.Timestamp("2023-03-17")  # dd-mm-YYYY parsed explicitly
    assert "negative_stock_received" in reasons(rej, "inventory_daily")
    assert "duplicate_key" in reasons(rej, "inventory_daily")
    assert daily["dq_flags"].str.contains("damaged_gt_received").any()
    alt = acc["inventory_alternate"]
    assert len(alt) == 2 and alt["period_month"].iloc[0] == pd.Timestamp("2023-03-01")
    assert list(alt["source_row"]) == [1, 2]  # no natural key; repeated (product, month) kept


def test_marketing_impossible_funnel_rejected(cleaned):
    acc, rej, _ = cleaned
    assert list(acc["marketing_performance"]["campaign_id"]) == [1]
    assert "clicks_gt_impressions" in reasons(rej, "marketing_performance")


def test_flags_not_rejections(cleaned):
    acc, _, _ = cleaned
    assert "price_gt_mrp" in acc["products"].loc[acc["products"]["product_id"] == 11, "dq_flags"].iloc[0]
    assert "total_ne_items" not in acc["orders"].loc[acc["orders"]["order_id"] == 101, "dq_flags"].iloc[0]


def test_reconciliation_balances(cleaned):
    _, _, manifest = cleaned
    for t, m in manifest.items():
        assert m["source_rows"] == m["accepted_rows"] + m["rejected_rows"], t


def test_output_columns_match_specs(cleaned):
    acc, _, _ = cleaned
    for spec in SPECS:
        assert list(acc[spec.name].columns) == spec.out_columns


def test_redact_text():
    assert redact_text("reach me 9876543210") == "reach me [PHONE]"
    assert redact_text("order 1234567 failed") == "order [NUMBER] failed"
    assert redact_text("order 123456789 failed") == "order [PHONE] failed"  # 9+ digits: treated as phone-like
    assert redact_text("see https://x.example/a") == "see [URL]"
    assert pd.isna(redact_text(pd.NA))


def _modified(raw, table, row, col, value):
    raw = {k: v.copy() for k, v in raw.items()}
    raw[table].loc[row, col] = value
    return raw


def test_order_total_recomputed_with_provenance(raw):
    from analytics.cleaning import clean_all
    acc, _, m = clean_all(_modified(raw, "orders", 0, "order_total", "999.00"))
    o = acc["orders"].set_index("order_id").loc[100]
    assert o["order_total"] == 300.0 and o["order_total_source"] == 999.0
    assert "order_total_recomputed" in o["dq_flags"]
    assert m["orders"]["flags"]["order_total_recomputed"] == 1


def test_roas_recomputed_with_provenance(raw):
    from analytics.cleaning import clean_all
    acc, _, _ = clean_all(_modified(raw, "marketing_performance", 0, "roas", "9.9"))
    row = acc["marketing_performance"].iloc[0]
    assert row["roas"] == 4.0 and row["roas_source"] == 9.9 and "roas_recomputed" in row["dq_flags"]


def test_customer_stats_derived_from_orders(cleaned):
    acc, _, _ = cleaned
    c = acc["customers"].set_index("customer_id")
    assert c.loc[1, "orders_in_dataset"] == 1 and c.loc[1, "avg_order_value_in_dataset"] == 300.0
    assert c.loc[1, "total_orders"] == 3  # source value preserved, not overwritten
    assert c.loc[2, "first_order_date"] == pd.Timestamp("2024-01-01")
    assert "first_order_before_registration" not in c.loc[1, "dq_flags"]
    assert "ordered_before_registration" not in acc["orders"]["dq_flags"].str.cat()


def test_impossible_chronology_flagged_not_invented(raw):
    from analytics.cleaning import clean_all
    acc, rej, _ = clean_all(_modified(raw, "customers", 0, "registration_date", "2025-01-01"))
    assert acc["orders"]["dq_flags"].str.contains("ordered_before_registration").any()
    assert acc["customers"].set_index("customer_id").loc[1, "registration_date"] == pd.Timestamp("2025-01-01")
