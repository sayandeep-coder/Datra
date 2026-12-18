-- 009_app_chat.sql: application schema for chat history (Phase 3). Additive only; owner-applied.
-- Dedicated schema `datra_app`: conversations, messages, runs. Single admin: no users / tenancy tables.
-- The AI query role must NOT be granted anything in this schema (see database/roles_template.sql).

CREATE SCHEMA IF NOT EXISTS datra_app;

CREATE TABLE IF NOT EXISTS datra_app.conversations (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    title           text        NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
    title_source    text        NOT NULL DEFAULT 'auto' CHECK (title_source IN ('auto', 'manual')),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    last_message_at timestamptz NOT NULL DEFAULT now(),
    archived_at     timestamptz
);
-- sidebar: non-archived chats by last activity with a stable (last_message_at, id) cursor
CREATE INDEX IF NOT EXISTS idx_conv_activity ON datra_app.conversations (last_message_at DESC, id DESC) WHERE archived_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_conv_archived ON datra_app.conversations (last_message_at DESC, id DESC) WHERE archived_at IS NOT NULL;

CREATE TABLE IF NOT EXISTS datra_app.messages (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id uuid        NOT NULL REFERENCES datra_app.conversations (id) ON DELETE CASCADE,
    sequence        integer     NOT NULL CHECK (sequence > 0),
    role            text        NOT NULL CHECK (role IN ('user', 'assistant')),
    text            text        NOT NULL DEFAULT '' CHECK (char_length(text) <= 20000),
    response        jsonb       CHECK (response IS NULL OR pg_column_size(response) <= 524288),
    status          text        NOT NULL DEFAULT 'complete' CHECK (status IN ('pending', 'complete', 'failed', 'cancelled', 'interrupted')),
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (conversation_id, sequence)
);

CREATE TABLE IF NOT EXISTS datra_app.runs (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id      uuid        NOT NULL REFERENCES datra_app.conversations (id) ON DELETE CASCADE,
    user_message_id      uuid        NOT NULL REFERENCES datra_app.messages (id) ON DELETE CASCADE,
    assistant_message_id uuid        NOT NULL REFERENCES datra_app.messages (id) ON DELETE CASCADE,
    idempotency_key      uuid        NOT NULL,
    request_hash         text        NOT NULL,
    status               text        NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'completed', 'failed', 'cancelled', 'interrupted')),
    cancel_requested     boolean     NOT NULL DEFAULT false,
    created_at           timestamptz NOT NULL DEFAULT now(),
    started_at           timestamptz NOT NULL DEFAULT now(),
    heartbeat_at         timestamptz NOT NULL DEFAULT now(),
    finished_at          timestamptz,
    error_code           text,
    usage                jsonb,
    UNIQUE (conversation_id, idempotency_key)
);
-- at most ONE active run per conversation, enforced by the database (not an in-memory flag)
CREATE UNIQUE INDEX IF NOT EXISTS uq_runs_one_active ON datra_app.runs (conversation_id) WHERE status = 'running';
CREATE INDEX IF NOT EXISTS idx_runs_stale ON datra_app.runs (heartbeat_at) WHERE status = 'running';
