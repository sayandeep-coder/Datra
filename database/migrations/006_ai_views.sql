-- 006_ai_views.sql: sanitized, PII-free views that are the ONLY relations the AI
-- Text-to-SQL layer may query (via the read-only role). Additive (CREATE OR REPLACE VIEW).
-- Views run with the owner's privileges, so the reader role needs no base-table access.
-- No names, emails, phones, addresses, customer_id or free text. store_id and
-- delivery_partner_id are omitted (no master data, one value per order).
-- Corrected values (order_total, roas) are used; see 005 and docs/data_dictionary.md.
-- minutes_vs_promise = actual - promised (negative = early).
-- order_to_delivery_minutes = actual_delivery_time - order_date (the "delivery time" KPI).

CREATE OR REPLACE VIEW datra.v_ai_orders AS
SELECT o.order_id,
       o.order_date,
       o.order_date::date                             AS order_day,
       date_trunc('month', o.order_date)::date        AS order_month,
       EXTRACT(HOUR FROM o.order_date)::int           AS order_hour_of_day,
       o.delivery_status,
       o.order_total,
       o.payment_method,
       c.customer_segment,
       c.area,
       d.delivery_time_minutes                        AS minutes_vs_promise,
       EXTRACT(EPOCH FROM (o.actual_delivery_time - o.order_date)) / 60.0 AS order_to_delivery_minutes,
       d.distance_km
FROM datra.orders o
JOIN datra.customers c ON c.customer_id = o.customer_id
LEFT JOIN datra.delivery_performance d ON d.order_id = o.order_id;

CREATE OR REPLACE VIEW datra.v_ai_order_items AS
SELECT oi.order_id,
       o.order_date,
       date_trunc('month', o.order_date)::date        AS order_month,
       p.category,
       p.product_name,
       p.brand,
       oi.quantity,
       oi.unit_price,
       (oi.quantity * oi.unit_price)                  AS line_total,
       c.area,
       c.customer_segment
FROM datra.order_items oi
JOIN datra.orders o   ON o.order_id = oi.order_id
JOIN datra.products p ON p.product_id = oi.product_id
JOIN datra.customers c ON c.customer_id = o.customer_id;

CREATE OR REPLACE VIEW datra.v_ai_feedback AS
SELECT f.feedback_id,
       f.feedback_date,
       date_trunc('month', f.feedback_date)::date     AS feedback_month,
       f.rating,
       f.feedback_category,
       f.sentiment,
       c.area,
       c.customer_segment,
       o.delivery_status,
       d.delivery_time_minutes                        AS minutes_vs_promise
FROM datra.customer_feedback f
JOIN datra.orders o    ON o.order_id = f.order_id
JOIN datra.customers c ON c.customer_id = f.customer_id
LEFT JOIN datra.delivery_performance d ON d.order_id = f.order_id;

CREATE OR REPLACE VIEW datra.v_ai_marketing AS
SELECT campaign_date,
       date_trunc('month', campaign_date)::date       AS campaign_month,
       campaign_name, target_audience, channel,
       impressions, clicks, conversions, spend, revenue_generated, roas
FROM datra.marketing_performance;

CREATE OR REPLACE VIEW datra.v_ai_inventory_daily AS
SELECT i.stock_date,
       date_trunc('month', i.stock_date)::date        AS stock_month,
       p.category, p.product_name,
       i.stock_received, i.damaged_stock
FROM datra.inventory_daily i
JOIN datra.products p ON p.product_id = i.product_id;

-- Verified weather coverage only: matched locations and the exact order hour.
CREATE OR REPLACE VIEW datra.v_ai_order_weather AS
SELECT o.order_id,
       o.order_date,
       c.area,
       w.temperature_c, w.rainfall_mm, w.humidity_pct, w.wind_speed_kmh, w.weather_code
FROM datra.orders o
JOIN datra.customers c        ON c.customer_id = o.customer_id
JOIN datra.location_master l  ON l.area = c.area AND l.status = 'matched'
JOIN datra.weather_history w  ON w.location_id = l.location_id
                             AND w.observed_at = date_trunc('hour', o.order_date);
