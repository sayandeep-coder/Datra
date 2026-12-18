# Data corrections and enrichment

Added by `python -m scripts.enrich_data`. Original columns are unchanged; every added value has a provenance column.

## 1. Customers: registration date
- 1438 customers whose first order precedes their registration date now have `registration_date_corrected` = first order date (`registration_date_source = corrected_to_first_order`). Everyone else keeps the original date.

## 2. Delivery reasons
- 1568 delay reasons attached to on-time deliveries are blank in `delay_reason_clean` (`delay_reason_source = cleared_on_time_order`); the original column is kept.

## 3. Feedback text (SYNTHETIC enrichment)
- Original comments: 25 distinct texts across 5000 rows, unrelated to the order outcome.
  - 'Delivery was late' on on-time orders: 125 of 182.
  - 'fast delivery' on delayed orders: 41 of 163.
- `feedback_text_enriched`: 250 distinct texts, generated from templates (`feedback_text_source = synthetic_template_v1`) to agree with the existing category and sentiment labels and with each order's real delivery outcome.
  - late-delivery complaints on on-time orders: 0 of 101; 'fast delivery' praise on delayed orders: 0 of 297.
- `feedback_topic` is a structured label for the theme, so theme counts can be answered exactly with SQL.
- Ratings, sentiment, category and every numeric column are NOT changed. Because the text now agrees with the labels and delivery status, text-vs-label associations are by construction, not a discovery. The statistical report describes the original numeric data only.

| sentiment | topic | rows |
|---|---|---|
| Negative | delivery_handling | 304 |
| Negative | support_unhelpful | 141 |
| Negative | support_unresolved | 140 |
| Negative | support_slow | 136 |
| Negative | late_delivery | 101 |
| Negative | app_crash | 85 |
| Negative | app_tracking | 83 |
| Negative | app_search | 75 |
| Negative | app_payment | 74 |
| Negative | app_coupon | 71 |
| Negative | product_packaging | 64 |
| Negative | product_not_fresh | 62 |
| Negative | product_quality | 56 |
| Negative | product_expiry | 51 |
| Negative | product_price | 51 |
| Negative | order_missing_item | 50 |
| Negative | product_damaged | 50 |
| Negative | order_wrong_item | 48 |
| Neutral | support_ok | 431 |
| Neutral | app_ok | 421 |
| Neutral | product_ok | 326 |
| Neutral | delivery_ok | 313 |
| Neutral | delivery_slightly_late | 133 |
| Neutral | product_packaging | 114 |
| Positive | support_helpful | 418 |
| Positive | app_good | 404 |
| Positive | delivery_fast | 297 |
| Positive | product_good | 283 |
| Positive | delivery_positive | 123 |
| Positive | product_value | 95 |
