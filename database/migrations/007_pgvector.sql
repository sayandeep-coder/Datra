-- 007_pgvector.sql: pgvector + document RAG tables. OWNER-RUN (needs a role that may CREATE EXTENSION).
-- Additive only. Vector size 384 = sentence-transformers/all-MiniLM-L6-v2 (verify the real
-- dimension with scripts.index_knowledge --check-model before applying; a different model
-- needs a new migration, not an edit).
-- No ANN index yet: ~10^4 rows scan exactly in milliseconds. Benchmark (scripts.index_knowledge
-- --benchmark) before adding HNSW/IVFFlat, e.g.:
--   CREATE INDEX ... ON datra.knowledge_chunks USING hnsw (embedding vector_cosine_ops);
-- Only sanitized text is indexed: redacted feedback, approved business definitions.
-- No order_id / customer_id / contact data.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS datra.knowledge_documents (
    doc_id        text PRIMARY KEY,                -- stable, e.g. feedback:2234710 or knowledge:metrics
    source_type   text NOT NULL CHECK (source_type IN ('feedback','definition','schema','report','operations')),
    title         text NOT NULL,
    source_ref    text NOT NULL,                   -- table/file the text came from
    data_version  text NOT NULL,                   -- Phase 1 data/manifest version label
    content_hash  text NOT NULL,
    metadata      jsonb NOT NULL DEFAULT '{}'::jsonb,
    updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS datra.knowledge_chunks (
    chunk_id      text PRIMARY KEY,                -- doc_id#chunk_index
    doc_id        text NOT NULL REFERENCES datra.knowledge_documents (doc_id),
    chunk_index   integer NOT NULL CHECK (chunk_index >= 0),
    chunk_text    text NOT NULL,
    metadata      jsonb NOT NULL DEFAULT '{}'::jsonb,
    content_hash  text NOT NULL,
    source_ref    text NOT NULL,
    embedding_model text NOT NULL,
    embedding     vector(384) NOT NULL,
    updated_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (doc_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_doc      ON datra.knowledge_chunks (doc_id);
CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_hash     ON datra.knowledge_chunks (content_hash);
CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_metadata ON datra.knowledge_chunks USING gin (metadata);
CREATE INDEX IF NOT EXISTS ix_knowledge_documents_type  ON datra.knowledge_documents (source_type);
