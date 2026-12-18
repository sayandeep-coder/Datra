-- 004_views.sql: PII-free analytics views for Phase 2 (read-only role target).
-- Definitions: see docs/data_dictionary.md. Order grain is preserved in joins.

CREATE OR REPLACE VIEW datra.v_order_facts AS
SELECT o.order_id, o.order_date, date_trunc('hour', o.order_date) AS order_hour,
       o.delivery_status, o.order_total, o.payment_method, o.store_id,
       c.customer_segment, c.area AS customer_area,
       d.delivery_time_minutes, d.distance_km, d.reasons_if_delayed,
       EXTRACT(EPOCH FROM (o.actual_delivery_time - o.order_date)) / 60.0 AS order_to_delivery_minutes
FROM datra.orders o
JOIN datra.customers c ON c.customer_id = o.customer_id
LEFT JOIN datra.delivery_performance d ON d.order_id = o.order_id;

CREATE OR REPLACE VIEW datra.v_daily_kpis AS
SELECT o.order_date::date AS day,
       count(*) AS orders,
       sum(o.order_total) AS delivered_sales,
       sum(o.order_total) / count(*) AS avg_order_value,
       avg((o.delivery_status = 'On Time')::int) AS on_time_rate
FROM datra.orders o
WHERE o.actual_delivery_time IS NOT NULL
GROUP BY 1;

CREATE OR REPLACE VIEW datra.v_category_sales AS
SELECT p.category, sum(oi.quantity) AS units, sum(oi.quantity * oi.unit_price) AS sales
FROM datra.order_items oi
JOIN datra.products p ON p.product_id = oi.product_id
GROUP BY p.category;

CREATE OR REPLACE VIEW datra.v_hourly_demand AS
SELECT EXTRACT(HOUR FROM order_date)::int AS hour_of_day, count(*) AS orders
FROM datra.orders GROUP BY 1;

CREATE OR REPLACE VIEW datra.v_area_demand AS
SELECT c.area, count(*) AS orders, sum(o.order_total) AS sales
FROM datra.orders o JOIN datra.customers c ON c.customer_id = o.customer_id
GROUP BY c.area;

CREATE OR REPLACE VIEW datra.v_feedback_summary AS
SELECT feedback_category, sentiment, count(*) AS feedback, avg(rating) AS avg_rating
FROM datra.customer_feedback GROUP BY 1, 2;

CREATE OR REPLACE VIEW datra.v_inventory_daily_monthly AS
SELECT date_trunc('month', stock_date)::date AS month,
       sum(stock_received) AS stock_received, sum(damaged_stock) AS damaged_stock,
       sum(damaged_stock)::numeric / NULLIF(sum(stock_received), 0) AS damage_rate
FROM datra.inventory_daily GROUP BY 1;

CREATE OR REPLACE VIEW datra.v_marketing_channel AS
SELECT channel, sum(impressions) AS impressions, sum(clicks) AS clicks, sum(conversions) AS conversions,
       sum(spend) AS spend, sum(revenue_generated) AS revenue,
       sum(clicks)::numeric / NULLIF(sum(impressions), 0) AS ctr,
       sum(revenue_generated) / NULLIF(sum(spend), 0) AS roas
FROM datra.marketing_performance GROUP BY channel;
