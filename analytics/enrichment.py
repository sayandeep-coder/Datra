"""Dataset corrections and clearly-labelled synthetic enrichment. Source values are never overwritten.

1. customers.registration_date_corrected  - a customer cannot order before registering: where the first order in the
   data precedes the registration date, the corrected date is the first order date (source flag says so).
2. delivery_performance.delay_reason_clean - a delay reason on an on-time delivery is contradictory: cleared in the
   clean column only (the original column stays).
3. customer_feedback.feedback_text_enriched / feedback_topic - the original 25 comment texts are random with respect
   to the order (69% of 'Delivery was late' comments sit on on-time orders). The enriched text is generated from a
   template bank so that it agrees with the existing category and sentiment labels and with the order's real
   delivery outcome. It is SYNTHETIC (feedback_text_source = 'synthetic_template_v1'), contains no personal data, and
   does not change ratings, labels or any numeric column.
"""
from __future__ import annotations

import hashlib

import pandas as pd

SOURCE = "synthetic_template_v1"

# (category, sentiment, context) -> [(topic, text)]; context: 'late' | 'ontime' | 'any'. {cat} = product category of the order.
T = {
    ("Delivery", "Negative", "late"): [
        ("late_delivery", "My order arrived well after the promised time."),
        ("late_delivery", "Delivery was late and nobody told me about the delay."),
        ("late_delivery", "The 10 minute promise was missed by a long way."),
        ("late_delivery", "I waited much longer than the app said it would take."),
        ("late_delivery", "Very late delivery, the order was nearly cold by the time it came."),
        ("late_delivery", "The tracking kept showing the same time while my order was stuck."),
    ],
    ("Delivery", "Negative", "ontime"): [
        ("delivery_handling", "The delivery partner was rude when handing over the order."),
        ("delivery_handling", "The rider could not find my address and kept calling me."),
        ("delivery_handling", "The bag was handed over carelessly."),
        ("delivery_handling", "I asked for contact-free drop but the rider rang the bell anyway."),
        ("delivery_handling", "The rider left the order at the wrong door."),
    ],
    ("Delivery", "Neutral", "late"): [
        ("delivery_slightly_late", "The order came a bit later than promised but it was fine."),
        ("delivery_slightly_late", "Small delay in delivery, nothing serious."),
        ("delivery_slightly_late", "Arrived a few minutes late, no other problem."),
    ],
    ("Delivery", "Neutral", "ontime"): [
        ("delivery_ok", "Delivery was on time, nothing special."),
        ("delivery_ok", "The order arrived as promised."),
        ("delivery_ok", "Delivery was fine and the rider was polite enough."),
    ],
    ("Delivery", "Positive", "late"): [
        ("delivery_positive", "A little late but the rider was very polite and apologised."),
        ("delivery_positive", "Delivery had a short delay but the order was perfect."),
    ],
    ("Delivery", "Positive", "ontime"): [
        ("delivery_fast", "Super fast delivery, it arrived right on time!"),
        ("delivery_fast", "Quick and reliable, arrived even before the estimate."),
        ("delivery_fast", "Fast delivery, great service!"),
        ("delivery_fast", "The rider was polite and the order came on time."),
        ("delivery_fast", "Delivered exactly when promised, very happy."),
    ],
    ("Customer Service", "Negative", "any"): [
        ("support_slow", "Support took far too long to respond to my complaint."),
        ("support_unresolved", "My refund request was never resolved properly."),
        ("support_unhelpful", "The support agent was not helpful and gave scripted answers."),
        ("support_unresolved", "I had to contact support three times for one issue."),
        ("support_unhelpful", "Nobody took ownership of my problem."),
        ("support_slow", "The chat support kept me waiting and then closed the ticket."),
    ],
    ("Customer Service", "Neutral", "any"): [
        ("support_ok", "Support replied, but it took a while."),
        ("support_ok", "Customer service was okay, the issue was eventually sorted."),
        ("support_ok", "The support team was polite but could not do much."),
    ],
    ("Customer Service", "Positive", "any"): [
        ("support_helpful", "Support resolved my issue quickly and politely."),
        ("support_helpful", "Customer service was very helpful."),
        ("support_helpful", "Got my refund within a day, great support."),
        ("support_helpful", "The agent understood the problem and fixed it at once."),
    ],
    ("Product Quality", "Negative", "any"): [
        ("product_damaged", "An item in my {cat} order arrived damaged."),
        ("product_quality", "The quality of the {cat} items was poor."),
        ("product_not_fresh", "The items were not fresh, very disappointed."),
        ("order_missing_item", "Items were missing from my order."),
        ("order_wrong_item", "I received the wrong item in my {cat} order."),
        ("product_price", "Not worth the price I paid for the {cat} items."),
        ("product_packaging", "The packaging was poor and things were crushed."),
        ("product_expiry", "One item was very close to its expiry date."),
    ],
    ("Product Quality", "Neutral", "any"): [
        ("product_ok", "The products were okay, nothing special."),
        ("product_ok", "Quality was acceptable but could be better."),
        ("product_ok", "The {cat} items met my expectations, nothing more."),
        ("product_packaging", "Products were fine but the packaging could be better."),
    ],
    ("Product Quality", "Positive", "any"): [
        ("product_good", "Very fresh and well packaged."),
        ("product_good", "Excellent quality, will order again."),
        ("product_good", "Good selection and the {cat} items were in perfect condition."),
        ("product_value", "Great value for the price."),
    ],
    ("App Experience", "Negative", "any"): [
        ("app_crash", "The app kept crashing at checkout."),
        ("app_payment", "Payment failed twice before the order went through."),
        ("app_search", "Search results were irrelevant and I could not find what I wanted."),
        ("app_coupon", "Applying a coupon was confusing and did not work."),
        ("app_tracking", "Order tracking did not update properly."),
    ],
    ("App Experience", "Neutral", "any"): [
        ("app_ok", "The app works but could be faster."),
        ("app_ok", "Ordering was fine, the app is a bit cluttered."),
        ("app_ok", "Nothing wrong with the app, nothing special either."),
    ],
    ("App Experience", "Positive", "any"): [
        ("app_good", "Easy to order, the app is smooth."),
        ("app_good", "Checkout was quick and simple."),
        ("app_good", "I loved the live order tracking."),
        ("app_good", "Great app, finding products is easy."),
    ],
}

_TAIL_NEG = (" I will not order again.", " Very disappointed.", "", "", "")
_TAIL_POS = (" Highly recommend!", " Will order again.", "", "", "")


def _h(key: str) -> int:
    return int(hashlib.sha256(key.encode()).hexdigest(), 16)


def _pick(row) -> tuple:
    late = row["is_delayed"]
    cat, sent = row["feedback_category"], row["sentiment"]
    ctx = ("late" if late else "ontime") if cat == "Delivery" else "any"
    bank = T[(cat, sent, ctx)]
    topic, text = bank[_h(f"{row['feedback_id']}|v1|pick") % len(bank)]
    text = text.replace("{cat}", str(row["product_category"]).lower())
    tail = ""
    if sent == "Negative" and int(row["rating"]) <= 1:
        tail = _TAIL_NEG[_h(f"{row['feedback_id']}|v1|tail") % len(_TAIL_NEG)]
    elif sent == "Positive" and int(row["rating"]) >= 5:
        tail = _TAIL_POS[_h(f"{row['feedback_id']}|v1|tail") % len(_TAIL_POS)]
    return topic, text + tail


def enrich_feedback(feedback: pd.DataFrame, orders: pd.DataFrame, order_items: pd.DataFrame, products: pd.DataFrame) -> pd.DataFrame:
    """Return feedback_id + feedback_text_enriched + feedback_topic + feedback_text_source."""
    cat = order_items.merge(products[["product_id", "category"]], on="product_id").groupby("order_id")["category"].first().rename("product_category")
    d = feedback[["feedback_id", "order_id", "rating", "sentiment", "feedback_category"]].merge(
        orders[["order_id", "delivery_status"]], on="order_id", how="left").merge(cat, on="order_id", how="left")
    d["is_delayed"] = d["delivery_status"].fillna("On Time").ne("On Time")
    d["product_category"] = d["product_category"].fillna("grocery")
    picked = d.apply(_pick, axis=1, result_type="expand")
    out = pd.DataFrame({"feedback_id": d["feedback_id"], "feedback_text_enriched": picked[1], "feedback_topic": picked[0], "feedback_text_source": SOURCE})
    return out


def correct_customers(customers: pd.DataFrame) -> pd.DataFrame:
    c = customers[["customer_id", "registration_date", "first_order_date"]].copy()
    reg = pd.to_datetime(c["registration_date"], errors="coerce")
    first = pd.to_datetime(c["first_order_date"], errors="coerce")
    early = first.notna() & reg.notna() & (first < reg)
    corrected = reg.where(~early, first)
    return pd.DataFrame({"customer_id": c["customer_id"], "registration_date_corrected": corrected.dt.strftime("%Y-%m-%d"),
                         "registration_date_source": pd.Series(["original"] * len(c)).where(~early.reset_index(drop=True), "corrected_to_first_order").values})


def clean_delay_reasons(dp: pd.DataFrame) -> pd.DataFrame:
    contradictory = dp["delivery_status"].eq("On Time") & dp["reasons_if_delayed"].notna()
    clean = dp["reasons_if_delayed"].where(~contradictory)
    return pd.DataFrame({"order_id": dp["order_id"], "delay_reason_clean": clean,
                         "delay_reason_source": pd.Series(["original"] * len(dp)).where(~contradictory.reset_index(drop=True), "cleared_on_time_order").values})


def apply_all(acc: dict) -> dict:
    """Return the enriched tables (new columns merged in; existing columns untouched)."""
    out = {}
    fe = enrich_feedback(acc["customer_feedback"], acc["orders"], acc["order_items"], acc["products"])
    base = acc["customer_feedback"].drop(columns=[c for c in fe.columns if c != "feedback_id" and c in acc["customer_feedback"].columns])
    out["customer_feedback"] = base.merge(fe, on="feedback_id", how="left")
    cc = correct_customers(acc["customers"])
    out["customers"] = acc["customers"].drop(columns=[c for c in cc.columns if c != "customer_id" and c in acc["customers"].columns]).merge(cc, on="customer_id", how="left")
    dr = clean_delay_reasons(acc["delivery_performance"])
    out["delivery_performance"] = acc["delivery_performance"].drop(columns=[c for c in dr.columns if c != "order_id" and c in acc["delivery_performance"].columns]).merge(dr, on="order_id", how="left")
    return out
