-- 001_core_schema.sql: core tables in the dedicated datra schema.
-- Additive only (IF NOT EXISTS). No DROP / TRUNCATE. Review before applying.
-- Constraints mirror rules enforced (and verified) in analytics/cleaning.py.
-- Customer names, emails, phones and street addresses are intentionally absent.
-- Timestamps are naive local time (assumed IST); the data is synthetic.

CREATE SCHEMA IF NOT EXISTS datra;

CREATE TABLE IF NOT EXISTS datra.customers (
    customer_id        bigint PRIMARY KEY,
    area               text NOT NULL,
    pincode            text,
    registration_date  date NOT NULL,
    customer_segment   text NOT NULL CHECK (customer_segment IN ('Regular','Premium','New','Inactive')),
    total_orders       integer CHECK (total_orders >= 0),
    avg_order_value    numeric(12,2) CHECK (avg_order_value >= 0),
    dq_flags           text
);

CREATE TABLE IF NOT EXISTS datra.products (
    product_id         bigint PRIMARY KEY,
    product_name       text NOT NULL,
    category           text NOT NULL,
    brand              text,
    price              numeric(12,2) NOT NULL CHECK (price > 0),
    mrp                numeric(12,2) CHECK (mrp > 0),
    margin_percentage  numeric(6,2) CHECK (margin_percentage >= 0),
    shelf_life_days    integer CHECK (shelf_life_days >= 0),
    min_stock_level    integer CHECK (min_stock_level >= 0),
    max_stock_level    integer CHECK (max_stock_level >= 0),
    dq_flags           text
);

-- store_id has no master table in the source; it is kept as a plain attribute.
CREATE TABLE IF NOT EXISTS datra.orders (
    order_id                bigint PRIMARY KEY,
    customer_id             bigint NOT NULL REFERENCES datra.customers (customer_id),
    order_date              timestamp NOT NULL,
    promised_delivery_time  timestamp,
    actual_delivery_time    timestamp,
    delivery_status         text NOT NULL CHECK (delivery_status IN ('On Time','Slightly Delayed','Significantly Delayed')),
    order_total             numeric(12,2) NOT NULL CHECK (order_total >= 0),
    payment_method          text CHECK (payment_method IN ('Card','Cash','Wallet','UPI')),
    delivery_partner_id     bigint,
    store_id                bigint,
    dq_flags                text,
    CHECK (promised_delivery_time IS NULL OR promised_delivery_time >= order_date),
    CHECK (actual_delivery_time IS NULL OR actual_delivery_time >= order_date)
);

-- Source grain: one row per (order, product).
CREATE TABLE IF NOT EXISTS datra.order_items (
    order_id    bigint NOT NULL REFERENCES datra.orders (order_id),
    product_id  bigint NOT NULL REFERENCES datra.products (product_id),
    quantity    integer NOT NULL CHECK (quantity > 0),
    unit_price  numeric(12,2) NOT NULL CHECK (unit_price >= 0),
    dq_flags    text,
    PRIMARY KEY (order_id, product_id)
);

-- delivery_time_minutes = actual - promised (negative means early).
CREATE TABLE IF NOT EXISTS datra.delivery_performance (
    order_id               bigint PRIMARY KEY REFERENCES datra.orders (order_id),
    delivery_partner_id    bigint,
    promised_time          timestamp NOT NULL,
    actual_time            timestamp NOT NULL,
    delivery_time_minutes  numeric(8,2),
    distance_km            numeric(8,2) CHECK (distance_km >= 0),
    delivery_status        text NOT NULL CHECK (delivery_status IN ('On Time','Slightly Delayed','Significantly Delayed')),
    reasons_if_delayed     text,
    dq_flags               text
);

-- feedback_text_redacted: emails/phones/URLs/long numbers masked before storage.
CREATE TABLE IF NOT EXISTS datra.customer_feedback (
    feedback_id             bigint PRIMARY KEY,
    order_id                bigint NOT NULL REFERENCES datra.orders (order_id),
    customer_id             bigint NOT NULL REFERENCES datra.customers (customer_id),
    rating                  smallint NOT NULL CHECK (rating BETWEEN 1 AND 5),
    feedback_text_redacted  text,
    feedback_category       text CHECK (feedback_category IN ('Delivery','Customer Service','Product Quality','App Experience')),
    sentiment               text CHECK (sentiment IN ('Positive','Neutral','Negative')),
    feedback_date           date NOT NULL,
    dq_flags                text
);

-- inventory_daily: daily grain, unique per (product, day). damaged > received is
-- flagged (dq_flags), not rejected, because it occurs in a large share of source rows.
CREATE TABLE IF NOT EXISTS datra.inventory_daily (
    product_id      bigint NOT NULL REFERENCES datra.products (product_id),
    stock_date      date NOT NULL,
    stock_received  integer NOT NULL CHECK (stock_received >= 0),
    damaged_stock   integer NOT NULL CHECK (damaged_stock >= 0),
    dq_flags        text,
    PRIMARY KEY (product_id, stock_date)
);

-- inventory_alternate: monthly grain with repeated (product, month) rows in the
-- source, so there is no natural key; source_row (CSV row number) is the key.
-- Kept separate from inventory_daily pending a documented comparison.
CREATE TABLE IF NOT EXISTS datra.inventory_alternate (
    source_row      integer PRIMARY KEY,
    product_id      bigint NOT NULL REFERENCES datra.products (product_id),
    period_month    date NOT NULL,
    stock_received  integer NOT NULL CHECK (stock_received >= 0),
    damaged_stock   integer NOT NULL CHECK (damaged_stock >= 0),
    dq_flags        text
);

CREATE TABLE IF NOT EXISTS datra.marketing_performance (
    campaign_id        bigint PRIMARY KEY,
    campaign_name      text,
    campaign_date      date NOT NULL,
    target_audience    text CHECK (target_audience IN ('Premium','Inactive','New Users','All')),
    channel            text NOT NULL CHECK (channel IN ('App','Email','SMS','Social Media')),
    impressions        integer NOT NULL CHECK (impressions >= 0),
    clicks             integer NOT NULL CHECK (clicks >= 0),
    conversions        integer NOT NULL CHECK (conversions >= 0),
    spend              numeric(14,2) NOT NULL CHECK (spend >= 0),
    revenue_generated  numeric(14,2) CHECK (revenue_generated >= 0),
    roas               numeric(8,2) CHECK (roas >= 0),
    dq_flags           text,
    CHECK (clicks <= impressions),
    CHECK (conversions <= clicks)
);

-- Counts recorded by the loader for reconciliation (no row data).
CREATE TABLE IF NOT EXISTS datra.load_audit (
    audit_id       bigserial PRIMARY KEY,
    run_id         text NOT NULL,
    table_name     text NOT NULL,
    source_rows    integer NOT NULL,
    accepted_rows  integer NOT NULL,
    rejected_rows  integer NOT NULL,
    upserted_rows  integer NOT NULL,
    loaded_at      timestamptz NOT NULL DEFAULT now()
);
