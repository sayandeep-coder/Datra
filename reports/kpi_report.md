# KPI report

Synthetic data; descriptive statistics only, no causal claims.

## headline

- **Definition:** Order count, delivered sales, AOV, on-time rate, avg rating, avg order-to-delivery time
- **Denominator:** AOV and on-time: all orders; sales: orders with an actual delivery time
- **Unit:** INR / ratio / minutes
- **Filters/caveats:** No cancellation status exists in the data, so every order with a delivery time is treated as delivered
- **Source:** orders, customer_feedback
- **Date range:** 2023-03-16 to 2024-11-04

| order_count | delivered_sales_inr | avg_order_value_inr | on_time_rate | avg_rating_1_to_5 | avg_order_to_delivery_minutes |
|---|---|---|---|---|---|
| 5000 | 4972415.43 | 994.48 | 0.694 | 3.344 | 19.43 |

## status_distribution

- **Definition:** Orders by delivery_status
- **Denominator:** all orders
- **Unit:** count / share
- **Filters/caveats:** Cancellation statuses are not present in the source; cancellation rate is unsupported
- **Source:** orders
- **Date range:** 2023-03-16 to 2024-11-04

| delivery_status | orders | share |
|---|---|---|
| On Time | 3470 | 0.694 |
| Slightly Delayed | 1037 | 0.2074 |
| Significantly Delayed | 493 | 0.0986 |

## demand_by_hour

- **Definition:** Orders by hour of order_date
- **Denominator:** all orders
- **Unit:** count
- **Filters/caveats:** none
- **Source:** orders
- **Date range:** 2023-03-16 to 2024-11-04

| hour_of_day | orders |
|---|---|
| 0 | 221 |
| 1 | 209 |
| 2 | 200 |
| 3 | 189 |
| 4 | 215 |
| 5 | 216 |
| 6 | 204 |
| 7 | 217 |
| 8 | 240 |
| 9 | 181 |
| 10 | 203 |
| 11 | 184 |
| 12 | 193 |
| 13 | 239 |
| 14 | 197 |
| 15 | 204 |
| 16 | 197 |
| 17 | 204 |
| 18 | 226 |
| 19 | 228 |
| 20 | 227 |
| 21 | 195 |
| 22 | 198 |
| 23 | 213 |

## demand_by_area

- **Definition:** Top 25 areas by orders
- **Denominator:** all orders
- **Unit:** count / INR
- **Filters/caveats:** Area is the customer's registered area, not a verified delivery location
- **Source:** orders, customers
- **Date range:** 2023-03-16 to 2024-11-04

| area | orders | sales_inr |
|---|---|---|
| Orai | 44 | 44503.24 |
| Deoghar | 40 | 37749.47 |
| Gandhinagar | 37 | 37950.99 |
| Nandyal | 36 | 41289.66 |
| Ratlam | 35 | 30926.15 |
| Bathinda | 34 | 31476.0 |
| Ghaziabad | 32 | 35394.49 |
| Udaipur | 31 | 24363.04 |
| Bhopal | 31 | 24827.24 |
| Tezpur | 30 | 31319.9 |
| Ahmednagar | 30 | 30887.71 |
| Jalna | 30 | 28279.58 |
| Jabalpur | 30 | 28575.88 |
| Kishanganj | 29 | 28158.89 |
| Kadapa | 28 | 27208.74 |
| Burhanpur | 28 | 31548.92 |
| Machilipatnam | 27 | 23484.1 |
| Bulandshahr | 27 | 30305.97 |
| Chittoor | 27 | 22670.54 |
| Darbhanga | 27 | 29808.59 |
| Agra | 27 | 32294.65 |
| Pali | 27 | 25942.41 |
| Ludhiana | 27 | 27580.17 |
| Sambalpur | 27 | 32138.09 |
| Aurangabad | 26 | 26330.65 |

## category_sales

- **Definition:** sum(quantity * unit_price) by product category
- **Denominator:** n/a (sum)
- **Unit:** INR / units
- **Filters/caveats:** Line-level from order_items; order_total is not summed to avoid double counting
- **Source:** order_items, products
- **Date range:** 2023-03-16 to 2024-11-04

| category | units | sales_inr |
|---|---|---|
| Dairy & Breakfast | 1114 | 639222.19 |
| Pharmacy | 973 | 592368.57 |
| Fruits & Vegetables | 966 | 559053.08 |
| Pet Care | 1003 | 539888.75 |
| Household Care | 1078 | 444244.25 |
| Personal Care | 887 | 394894.61 |
| Snacks & Munchies | 963 | 394648.71 |
| Cold Drinks & Juices | 758 | 392717.62 |
| Grocery & Staples | 895 | 359937.82 |
| Baby Care | 655 | 348227.18 |
| Instant & Frozen Food | 742 | 307212.65 |

## feedback_patterns

- **Definition:** Feedback count and mean rating by category and sentiment
- **Denominator:** feedback rows
- **Unit:** count / 1-5
- **Filters/caveats:** Redacted text is not analysed here
- **Source:** customer_feedback
- **Date range:** 2023-03-16 to 2024-11-04

| feedback_category | sentiment | feedback | avg_rating |
|---|---|---|---|
| App Experience | Negative | 388 | 1.992 |
| App Experience | Neutral | 421 | 3.539 |
| App Experience | Positive | 404 | 4.493 |
| Customer Service | Negative | 417 | 2.05 |
| Customer Service | Neutral | 431 | 3.543 |
| Customer Service | Positive | 418 | 4.502 |
| Delivery | Negative | 405 | 1.953 |
| Delivery | Neutral | 446 | 3.487 |
| Delivery | Positive | 420 | 4.5 |
| Product Quality | Negative | 432 | 2.058 |
| Product Quality | Neutral | 440 | 3.514 |
| Product Quality | Positive | 378 | 4.521 |

## inventory_daily_monthly

- **Definition:** Damaged / received units per month
- **Denominator:** sum(stock_received)
- **Unit:** ratio
- **Filters/caveats:** Daily and alternate inventory files are NOT combined; rows where damaged > received are flagged
- **Source:** inventory_daily
- **Date range:** 2023-03-17 to 2024-11-05

| month | stock_received | damaged_stock | damage_rate |
|---|---|---|---|
| 2023-03 | 3569 | 2052 | 0.575 |
| 2023-04 | 7705 | 3900 | 0.5062 |
| 2023-05 | 7752 | 4138 | 0.5338 |
| 2023-06 | 7564 | 3958 | 0.5233 |
| 2023-07 | 7702 | 4130 | 0.5362 |
| 2023-08 | 7940 | 4172 | 0.5254 |
| 2023-09 | 7304 | 3982 | 0.5452 |
| 2023-10 | 7640 | 4104 | 0.5372 |
| 2023-11 | 7442 | 4060 | 0.5456 |
| 2023-12 | 7708 | 4138 | 0.5368 |
| 2024-01 | 7732 | 4156 | 0.5375 |
| 2024-02 | 6884 | 3908 | 0.5677 |
| 2024-03 | 7544 | 4134 | 0.548 |
| 2024-04 | 7152 | 4056 | 0.5671 |
| 2024-05 | 7590 | 4188 | 0.5518 |
| 2024-06 | 7315 | 3974 | 0.5433 |
| 2024-07 | 7437 | 4174 | 0.5612 |
| 2024-08 | 7512 | 4090 | 0.5445 |
| 2024-09 | 7389 | 4066 | 0.5503 |
| 2024-10 | 7433 | 4188 | 0.5634 |
| 2024-11 | 1212 | 700 | 0.5776 |

## inventory_alternate_monthly

- **Definition:** Damaged / received units per month
- **Denominator:** sum(stock_received)
- **Unit:** ratio
- **Filters/caveats:** Monthly grain with repeated (product, month) rows; kept separate from inventory_daily
- **Source:** inventory_alternate
- **Date range:** 2023-03-01 to 2024-11-01

| period_month | stock_received | damaged_stock | damage_rate |
|---|---|---|---|
| 2023-03 | 1292 | 17 | 0.0132 |
| 2023-04 | 1413 | 0 | 0.0 |
| 2023-05 | 1428 | 31 | 0.0217 |
| 2023-06 | 1151 | 191 | 0.1659 |
| 2023-07 | 1076 | 25 | 0.0232 |
| 2023-08 | 1031 | 252 | 0.2444 |
| 2023-09 | 1551 | 0 | 0.0 |
| 2023-10 | 1516 | 291 | 0.192 |
| 2023-11 | 1838 | 36 | 0.0196 |
| 2023-12 | 2262 | 0 | 0.0 |
| 2024-01 | 2036 | 85 | 0.0417 |
| 2024-02 | 1816 | 0 | 0.0 |
| 2024-03 | 1115 | 16 | 0.0143 |
| 2024-04 | 1066 | 42 | 0.0394 |
| 2024-05 | 1067 | 64 | 0.06 |
| 2024-06 | 1089 | 44 | 0.0404 |
| 2024-07 | 948 | 0 | 0.0 |
| 2024-08 | 919 | 13 | 0.0141 |
| 2024-09 | 1722 | 2 | 0.0012 |
| 2024-10 | 1741 | 0 | 0.0 |
| 2024-11 | 702 | 0 | 0.0 |

## marketing_by_channel

- **Definition:** CTR = clicks/impressions; conversion rate = conversions/clicks; ROAS = revenue/spend (aggregate ratios, not mean of row ratios)
- **Denominator:** impressions / clicks / spend
- **Unit:** ratio
- **Filters/caveats:** Associations only; attribution is not established
- **Source:** marketing_performance
- **Date range:** 2023-03-17 to 2024-11-05

| channel | impressions | clicks | conversions | spend_inr | revenue_inr | ctr | conversion_rate | roas |
|---|---|---|---|---|---|---|---|---|
| App | 7563662 | 734975 | 75192 | 4213378.75 | 8075010.49 | 0.0972 | 0.1023 | 1.917 |
| Email | 7275694 | 756057 | 74671 | 3997488.04 | 8189331.58 | 0.1039 | 0.0988 | 2.049 |
| SMS | 7367010 | 744274 | 73235 | 3998607.54 | 7938649.32 | 0.101 | 0.0984 | 1.985 |
| Social Media | 7281244 | 738839 | 74940 | 4110363.91 | 7990415.98 | 0.1015 | 0.1014 | 1.944 |
