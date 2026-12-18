-- 005_dataset_corrections.sql: provenance + derived columns for dataset corrections.
-- Additive only (ADD COLUMN IF NOT EXISTS). Source values are preserved in *_source columns.
--
-- Corrections applied by analytics/cleaning.py (values derivable from other columns):
--   orders.order_total        recomputed as sum(quantity * unit_price) of the order's items
--   marketing.roas            recomputed as revenue_generated / spend (rounded to 2 dp)
-- Derived from orders (the source customer stats disagree with the order data):
--   customers.orders_in_dataset, avg_order_value_in_dataset, first_order_date
-- Flag-only (no value can be derived): orders placed before registration, damaged > received,
--   delay reason on an on-time delivery.

ALTER TABLE datra.orders ADD COLUMN IF NOT EXISTS order_total_source numeric(12,2);

ALTER TABLE datra.customers ADD COLUMN IF NOT EXISTS orders_in_dataset integer;
ALTER TABLE datra.customers ADD COLUMN IF NOT EXISTS avg_order_value_in_dataset numeric(12,2);
ALTER TABLE datra.customers ADD COLUMN IF NOT EXISTS first_order_date date;

ALTER TABLE datra.marketing_performance ADD COLUMN IF NOT EXISTS roas_source numeric(8,2);
