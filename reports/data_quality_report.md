# Data-quality report

Synthetic Blinkit-style data; not verified company records. Counts and categories only.

## Reconciliation (source = accepted + rejected)

| table | source | accepted | rejected | balanced |
|---|---|---|---|---|
| customers | 2,500 | 2,500 | 0 | yes |
| products | 268 | 268 | 0 | yes |
| orders | 5,000 | 5,000 | 0 | yes |
| order_items | 5,000 | 5,000 | 0 | yes |
| delivery_performance | 5,000 | 5,000 | 0 | yes |
| customer_feedback | 5,000 | 5,000 | 0 | yes |
| inventory_daily | 75,172 | 75,172 | 0 | yes |
| inventory_alternate | 18,105 | 18,105 | 0 | yes |
| marketing_performance | 5,400 | 5,400 | 0 | yes |

## Quarantine reason codes

- none

## Non-blocking flags (rows kept, marked in `dq_flags`)

- `customers`: `first_order_before_registration` x 1438
- `orders`: `order_total_recomputed` x 4999
- `orders`: `ordered_before_registration` x 2556
- `delivery_performance`: `delay_reason_on_time` x 1568
- `inventory_daily`: `damaged_gt_received` x 29255
- `inventory_alternate`: `damaged_gt_received` x 44
- `marketing_performance`: `roas_recomputed` x 5276

## Cross-table integrity (raw)

| check | checked | violations | note |
|---|---|---|---|
| orders.customer_id -> customers | 5,000 | 0 |  |
| order_items.order_id -> orders | 5,000 | 0 |  |
| order_items.product_id -> products | 5,000 | 0 |  |
| delivery_performance.order_id -> orders | 5,000 | 0 |  |
| customer_feedback.order_id -> orders | 5,000 | 0 |  |
| customer_feedback.customer_id -> customers | 5,000 | 0 |  |
| inventory_daily.product_id -> products | 75,172 | 0 |  |
| inventory_alternate.product_id -> products | 18,105 | 0 |  |
| orders.store_id distinct values (no store master exists) | 5,000 | 0 | 5000 distinct |

## Per-file profile summary

| table | rows | full-row dups | key dups |
|---|---|---|---|
| customers | 2,500 | 0 | 0 |
| products | 268 | 0 | 0 |
| orders | 5,000 | 0 | 0 |
| order_items | 5,000 | 0 | 0 |
| delivery_performance | 5,000 | 0 | 0 |
| customer_feedback | 5,000 | 0 | 0 |
| inventory_daily | 75,172 | 0 | 0 |
| inventory_alternate | 18,105 | 7359 | None |
| marketing_performance | 5,400 | 0 | 0 |

See `data_profile.md` for per-column nulls, distinct counts and ranges.
