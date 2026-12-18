# Data profile

Counts, ranges and categories only. Synthetic dataset, not verified company records.

## customers
- rows: 2,500; columns: 11
- full-row duplicates: 0; key duplicates: 0

| column | kind | nulls | distinct | unparseable | min | max |
|---|---|---|---|---|---|---|
| customer_id | id | 0 | 2500 | 0 | 31813 | 99893898 |
| customer_name | str | 0 | 2491 |  |  |  |
| email | str | 0 | 2496 |  |  |  |
| phone | str | 0 | 2500 |  |  |  |
| address | str | 0 | 2500 |  |  |  |
| area | str | 0 | 316 |  |  |  |
| pincode | str | 0 | 2494 |  |  |  |
| registration_date | date | 0 | 589 | 0 | 2023-03-16 00:00:00 | 2024-11-04 00:00:00 |
| customer_segment | str | 0 | 4 |  |  |  |
| total_orders | int | 0 | 20 | 0 | 1 | 20 |
| avg_order_value | num | 0 | 2487 | 0 | 200.43 | 1999.83 |

## products
- rows: 268; columns: 10
- full-row duplicates: 0; key duplicates: 0

| column | kind | nulls | distinct | unparseable | min | max |
|---|---|---|---|---|---|---|
| product_id | id | 0 | 268 | 0 | 4452 | 993331 |
| product_name | str | 0 | 51 |  |  |  |
| category | str | 0 | 11 |  |  |  |
| brand | str | 0 | 267 |  |  |  |
| price | num | 0 | 267 | 0 | 12.32 | 995.98 |
| mrp | num | 0 | 268 | 0 | 17.6 | 1633.32 |
| margin_percentage | num | 0 | 6 | 0 | 15.0 | 40.0 |
| shelf_life_days | int | 0 | 5 | 0 | 3 | 365 |
| min_stock_level | int | 0 | 21 | 0 | 10 | 30 |
| max_stock_level | int | 0 | 51 | 0 | 50 | 100 |

## orders
- rows: 5,000; columns: 10
- full-row duplicates: 0; key duplicates: 0

| column | kind | nulls | distinct | unparseable | min | max |
|---|---|---|---|---|---|---|
| order_id | id | 0 | 5000 | 0 | 60465 | 9998297778 |
| customer_id | id | 0 | 2172 | 0 | 31813 | 99893898 |
| order_date | ts | 0 | 5000 | 0 | 2023-03-16 08:10:44 | 2024-11-04 20:29:15 |
| promised_delivery_time | ts | 0 | 4999 | 0 | 2023-03-16 08:27:44 | 2024-11-04 20:43:15 |
| actual_delivery_time | ts | 0 | 5000 | 0 | 2023-03-16 08:24:44 | 2024-11-04 20:47:15 |
| delivery_status | str | 0 | 3 |  |  |  |
| order_total | num | 0 | 4550 | 0 | 13.25 | 6721.46 |
| payment_method | str | 0 | 4 |  |  |  |
| delivery_partner_id | id | 0 | 5000 | 0 | 43 | 99968 |
| store_id | id | 0 | 5000 | 0 | 1 | 9995 |

## order_items
- rows: 5,000; columns: 4
- full-row duplicates: 0; key duplicates: 0

| column | kind | nulls | distinct | unparseable | min | max |
|---|---|---|---|---|---|---|
| order_id | id | 0 | 5000 | 0 | 60465 | 9998297778 |
| product_id | id | 0 | 268 | 0 | 4452 | 993331 |
| quantity | int | 0 | 3 | 0 | 1 | 3 |
| unit_price | num | 0 | 267 | 0 | 12.32 | 995.98 |

## delivery_performance
- rows: 5,000; columns: 8
- full-row duplicates: 0; key duplicates: 0

| column | kind | nulls | distinct | unparseable | min | max |
|---|---|---|---|---|---|---|
| order_id | id | 0 | 5000 | 0 | 60465 | 9998297778 |
| delivery_partner_id | id | 0 | 5000 | 0 | 43 | 99968 |
| promised_time | ts | 0 | 4999 | 0 | 2023-03-16 08:27:44 | 2024-11-04 20:43:15 |
| actual_time | ts | 0 | 5000 | 0 | 2023-03-16 08:24:44 | 2024-11-04 20:47:15 |
| delivery_time_minutes | num | 0 | 36 | 0 | -5.0 | 30.0 |
| distance_km | num | 0 | 451 | 0 | 0.5 | 5.0 |
| delivery_status | str | 0 | 3 |  |  |  |
| reasons_if_delayed | str | 1902 | 1 |  |  |  |

## customer_feedback
- rows: 5,000; columns: 8
- full-row duplicates: 0; key duplicates: 0

| column | kind | nulls | distinct | unparseable | min | max |
|---|---|---|---|---|---|---|
| feedback_id | id | 0 | 5000 | 0 | 947 | 9999293 |
| order_id | id | 0 | 5000 | 0 | 60465 | 9998297778 |
| customer_id | id | 0 | 2172 | 0 | 31813 | 99893898 |
| rating | int | 0 | 5 | 0 | 1 | 5 |
| feedback_text | str | 0 | 25 |  |  |  |
| feedback_category | str | 0 | 4 |  |  |  |
| sentiment | str | 0 | 3 |  |  |  |
| feedback_date | date | 0 | 600 | 0 | 2023-03-16 00:00:00 | 2024-11-04 00:00:00 |

## inventory_daily
- rows: 75,172; columns: 4
- full-row duplicates: 0; key duplicates: 0

| column | kind | nulls | distinct | unparseable | min | max |
|---|---|---|---|---|---|---|
| product_id | id | 0 | 268 | 0 | 4452 | 993331 |
| date | date | 0 | 600 | 0 | 2023-03-17 00:00:00 | 2024-11-05 00:00:00 |
| stock_received | int | 0 | 4 | 0 | 0 | 4 |
| damaged_stock | int | 0 | 2 | 0 | 0 | 2 |

## inventory_alternate
- rows: 18,105; columns: 4
- full-row duplicates: 7359; key duplicates: None

| column | kind | nulls | distinct | unparseable | min | max |
|---|---|---|---|---|---|---|
| product_id | id | 0 | 268 | 0 | 4452 | 993331 |
| date | date | 0 | 21 | 0 | 2023-03-01 00:00:00 | 2024-11-01 00:00:00 |
| stock_received | int | 0 | 4 | 0 | 1 | 4 |
| damaged_stock | int | 0 | 8 | 0 | 0 | 7 |

## marketing_performance
- rows: 5,400; columns: 11
- full-row duplicates: 0; key duplicates: 0

| column | kind | nulls | distinct | unparseable | min | max |
|---|---|---|---|---|---|---|
| campaign_id | id | 0 | 5400 | 0 | 243 | 999950 |
| campaign_name | str | 0 | 9 |  |  |  |
| date | date | 0 | 600 | 0 | 2023-03-17 00:00:00 | 2024-11-05 00:00:00 |
| target_audience | str | 0 | 4 |  |  |  |
| channel | str | 0 | 4 |  |  |  |
| impressions | int | 0 | 4058 | 0 | 1002 | 9999 |
| clicks | int | 0 | 899 | 0 | 100 | 1000 |
| conversions | int | 0 | 91 | 0 | 10 | 100 |
| spend | num | 0 | 5356 | 0 | 1000.63 | 4997.55 |
| revenue_generated | num | 0 | 5386 | 0 | 2003.1 | 9999.54 |
| roas | num | 0 | 251 | 0 | 1.5 | 4.0 |
