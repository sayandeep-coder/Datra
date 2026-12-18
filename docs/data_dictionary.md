# Data dictionary (schema `datra`)

Synthetic data. Timestamps are naive local time (assumed IST). Every table also carries `dq_flags` (`;`-joined non-blocking warnings; empty = none). Customer names, emails, phones and street addresses are never stored.

| table | grain / key | source | notes |
|---|---|---|---|
| customers | `customer_id` | blinkit_customers.csv | `area`, `pincode` only; PII columns dropped at ingestion |
| products | `product_id` | blinkit_products.csv | flags: `price_gt_mrp`, `min_gt_max_stock` |
| orders | `order_id` | blinkit_orders.csv | FK customers; `store_id` has no master (5,000 distinct values, not meaningful); flags `total_ne_items`, `no_items` |
| order_items | (`order_id`,`product_id`) | blinkit_order_items.csv | FK orders, products; currently 1 item per order |
| delivery_performance | `order_id` | blinkit_delivery_performance.csv | `delivery_time_minutes` = actual - promised (negative = early); flags on mismatch vs orders |
| customer_feedback | `feedback_id` | blinkit_customer_feedback.csv | FK orders, customers (customer must own the order); `feedback_text_redacted` masks emails, phones, URLs, long numbers |
| inventory_daily | (`product_id`,`stock_date`) | blinkit_inventory.csv | date `dd-mm-YYYY`; flag `damaged_gt_received` |
| inventory_alternate | `source_row` | blinkit_inventoryNew.csv | monthly (`Mon-YY` -> first of month); repeated (product, month) rows, so no natural key; kept separate, not merged with daily |
| marketing_performance | `campaign_id` | blinkit_marketing_performance.csv | rejects clicks > impressions, conversions > clicks; flag `roas_mismatch` (roas != revenue/spend) |
| load_audit | run + table | loader | counts only |
| location_master, weather_history | area / (location, hour) | Open-Meteo (optional) | matched = exactly one Indian exact-name candidate; ambiguous/not found stay unresolved; weather kept only for order hours; area = customer's registered area, not a delivery location |

## Corrections (migration 005; source value always kept)
| field | correction | source kept in |
|---|---|---|
| orders.order_total | recomputed as sum(quantity x unit_price) of the order's items (4,999 of 5,000 differed) | order_total_source |
| marketing_performance.roas | recomputed as revenue_generated / spend, 2 dp (5,271 rows differed) | roas_source |
| customers.total_orders / avg_order_value | NOT overwritten (source may be lifetime stats); derived from the orders sample instead | orders_in_dataset, avg_order_value_in_dataset, first_order_date |
Flag-only (no correct value is derivable): `ordered_before_registration` (2,556 orders), `first_order_before_registration` (1,438 customers), `damaged_gt_received`, `delay_reason_on_time` (1,568), `no_items`.

## Quarantine vs flag
Rejected (reason codes in `data/rejects/*_rejected.csv`): null required value, unparseable value, negative/non-positive values, out-of-range rating, invalid category, duplicate key, impossible timestamps, orphan foreign keys, impossible funnels. Flagged only (rows kept): plausible-but-suspicious cases that are widespread in the synthetic source (e.g. damaged > received).

## KPI definitions
See `reports/kpi_report.md` (generated): each metric states definition, denominator, unit, filters, source and date range. No cancellation status exists in the source, so cancellation rate is unsupported and every order with a delivery time counts as delivered.

## Limits
Synthetic orders: weather joins illustrate the pipeline, not real demand effects. Open-Meteo data: CC BY 4.0 attribution; non-commercial use only. No causal claims.
