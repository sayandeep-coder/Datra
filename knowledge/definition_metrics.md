# Metric definitions

These definitions come from the Phase 1 KPI report. Numbers are computed by SQL, not by text search.

## Delivery time
Delivery time is the minutes from order placement to actual delivery (order_to_delivery_minutes). It is different from minutes_vs_promise, which is actual delivery time minus promised delivery time (negative means early).

## On-time rate
On-time rate is the number of orders with delivery_status On Time divided by all orders in the period. Statuses are On Time, Slightly Delayed and Significantly Delayed. No cancelled orders exist in the data, so a cancellation rate is not available.

## Order value and sales
Order value is order_total, corrected in Phase 1 to the sum of quantity times unit price for the order. Total sales is the sum of order_total. Average order value is total sales divided by the number of orders. Category revenue is summed from order line totals, never from order_total across item rows.

## Customer rating
Customer rating is an integer from 1 (worst) to 5 (best) given in customer feedback. Average rating is the mean of ratings in the period.

## Marketing ratios
Click-through rate is clicks divided by impressions. Conversion rate is conversions divided by clicks. ROAS is revenue generated divided by spend. All are computed from aggregate sums, not as averages of row ratios, and they show association only.

## Inventory damage rate
Damage rate is damaged stock divided by stock received. The source data has many rows where damaged stock exceeds stock received, so the rate should be quoted with that caveat.
