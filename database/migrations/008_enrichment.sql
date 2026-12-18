-- 008_enrichment.sql: dataset corrections + labelled synthetic feedback enrichment (additive only).
-- Source columns are untouched. See analytics/enrichment.py and reports/data_enrichment.md.

ALTER TABLE datra.customers ADD COLUMN IF NOT EXISTS registration_date_corrected date;
ALTER TABLE datra.customers ADD COLUMN IF NOT EXISTS registration_date_source text;

ALTER TABLE datra.delivery_performance ADD COLUMN IF NOT EXISTS delay_reason_clean text;
ALTER TABLE datra.delivery_performance ADD COLUMN IF NOT EXISTS delay_reason_source text;

ALTER TABLE datra.customer_feedback ADD COLUMN IF NOT EXISTS feedback_text_enriched text;
ALTER TABLE datra.customer_feedback ADD COLUMN IF NOT EXISTS feedback_topic text;
ALTER TABLE datra.customer_feedback ADD COLUMN IF NOT EXISTS feedback_text_source text;

CREATE INDEX IF NOT EXISTS idx_feedback_topic ON datra.customer_feedback (feedback_topic);

-- AI view: same columns as before plus the structured theme label (appended last).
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
       d.delivery_time_minutes                        AS minutes_vs_promise,
       f.feedback_topic
FROM datra.customer_feedback f
JOIN datra.orders o    ON o.order_id = f.order_id
JOIN datra.customers c ON c.customer_id = f.customer_id
LEFT JOIN datra.delivery_performance d ON d.order_id = f.order_id;
