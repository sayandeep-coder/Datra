-- OWNER-RUN TEMPLATE (not applied by migrate.py). Review, set passwords in the Neon console
-- or psql yourself (never commit or paste them), then run as the owner.
-- Roles: migration owner (MIGRATION_DATABASE_URL), index writer (INDEX_DATABASE_URL), and a
-- read-only analytics role (DATABASE_URL) used for ALL AI queries. Dedicated Neon dev branch only.

-- CREATE ROLE datra_ingest   LOGIN PASSWORD '<set-in-console>';   -- Phase 1 loaders
-- CREATE ROLE datra_indexer  LOGIN PASSWORD '<set-in-console>';   -- Phase 2 indexing (knowledge_* only)
-- CREATE ROLE datra_readonly LOGIN PASSWORD '<set-in-console>';   -- Phase 2 Text-to-SQL + retrieval

REVOKE ALL ON SCHEMA datra FROM PUBLIC;
GRANT USAGE ON SCHEMA datra TO datra_ingest, datra_indexer, datra_readonly;

-- Phase 1 loaders.
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA datra TO datra_ingest;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA datra TO datra_ingest;

-- Indexer: its own tables, plus read of sanitized feedback text for indexing.
GRANT SELECT, INSERT, UPDATE ON datra.knowledge_documents, datra.knowledge_chunks TO datra_indexer;
GRANT SELECT ON datra.customer_feedback TO datra_indexer;

-- Analytics: sanitized AI views and the knowledge index only. No base tables, no writes.
GRANT SELECT ON datra.v_ai_orders, datra.v_ai_order_items, datra.v_ai_feedback, datra.v_ai_marketing,
               datra.v_ai_inventory_daily, datra.v_ai_order_weather TO datra_readonly;
GRANT SELECT ON datra.knowledge_documents, datra.knowledge_chunks TO datra_readonly;
ALTER ROLE datra_readonly SET default_transaction_read_only = on;
ALTER ROLE datra_readonly SET statement_timeout = '10s';
ALTER ROLE datra_readonly CONNECTION LIMIT 5;

-- ---------------------------------------------------------------- Phase 3 (optional; skipped in single-URL mode)
-- Chat history lives in schema datra_app (migration 009). The AI analytics role must never see it:
-- CREATE ROLE datra_chat LOGIN PASSWORD '<set-in-console>';          -- CHAT_DATABASE_URL (history writer only)
-- REVOKE ALL ON SCHEMA datra_app FROM PUBLIC;
-- GRANT USAGE ON SCHEMA datra_app TO datra_chat;
-- GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA datra_app TO datra_chat;
-- REVOKE ALL ON SCHEMA datra_app FROM datra_readonly;                 -- explicit: no AI access to chat tables
-- ALTER ROLE datra_chat CONNECTION LIMIT 8;
