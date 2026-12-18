-- 002_indexes.sql: join keys and frequently filtered dates/statuses. Additive only.

CREATE INDEX IF NOT EXISTS ix_orders_customer_id       ON datra.orders (customer_id);
CREATE INDEX IF NOT EXISTS ix_orders_order_date        ON datra.orders (order_date);
CREATE INDEX IF NOT EXISTS ix_orders_delivery_status   ON datra.orders (delivery_status);
CREATE INDEX IF NOT EXISTS ix_orders_store_id          ON datra.orders (store_id);
CREATE INDEX IF NOT EXISTS ix_order_items_product_id   ON datra.order_items (product_id);
CREATE INDEX IF NOT EXISTS ix_delivery_status          ON datra.delivery_performance (delivery_status);
CREATE INDEX IF NOT EXISTS ix_feedback_order_id        ON datra.customer_feedback (order_id);
CREATE INDEX IF NOT EXISTS ix_feedback_customer_id     ON datra.customer_feedback (customer_id);
CREATE INDEX IF NOT EXISTS ix_feedback_date            ON datra.customer_feedback (feedback_date);
CREATE INDEX IF NOT EXISTS ix_inventory_daily_date     ON datra.inventory_daily (stock_date);
CREATE INDEX IF NOT EXISTS ix_inventory_alt_product    ON datra.inventory_alternate (product_id);
CREATE INDEX IF NOT EXISTS ix_inventory_alt_month      ON datra.inventory_alternate (period_month);
CREATE INDEX IF NOT EXISTS ix_marketing_date           ON datra.marketing_performance (campaign_date);
CREATE INDEX IF NOT EXISTS ix_marketing_channel        ON datra.marketing_performance (channel);
CREATE INDEX IF NOT EXISTS ix_customers_area           ON datra.customers (area);
CREATE INDEX IF NOT EXISTS ix_products_category        ON datra.products (category);
