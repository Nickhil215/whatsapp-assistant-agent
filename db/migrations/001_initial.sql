-- ─────────────────────────────────────────────────────────────
-- Initial schema for the WhatsApp agent
-- Applied idempotently on every startup via CREATE TABLE IF NOT EXISTS
-- ─────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS contacts (
    id          TEXT PRIMARY KEY,          -- WhatsApp JID e.g. 447911@s.whatsapp.net
    name        TEXT,
    mode        TEXT NOT NULL DEFAULT 'approve',   -- auto | approve | silent
    priority    TEXT NOT NULL DEFAULT 'normal',    -- high | normal | low
    notes       TEXT,
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    contact_id      TEXT NOT NULL REFERENCES contacts(id),
    direction       TEXT NOT NULL,          -- inbound | outbound
    body            TEXT,
    classification  TEXT,                   -- Stage 2 label (nullable for outbound)
    priority        TEXT,
    wa_message_id   TEXT UNIQUE,            -- WhatsApp message ID for dedup
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id          INTEGER NOT NULL REFERENCES messages(id),
    status              TEXT NOT NULL,      -- completed | failed | held | skipped
    classification      TEXT,
    llm_model           TEXT,
    llm_tokens          INTEGER,
    llm_latency_ms      INTEGER,
    generated_reply     TEXT,
    validation_pass     INTEGER,            -- 0 | 1 (SQLite has no BOOLEAN)
    validation_errors   TEXT,              -- JSON array of failed check names
    final_action        TEXT,              -- sent | approved | edited | skipped | failed | held
    started_at          DATETIME,
    completed_at        DATETIME
);

-- Indexes for the most common query patterns
CREATE INDEX IF NOT EXISTS idx_messages_contact_time
    ON messages(contact_id, created_at);

CREATE INDEX IF NOT EXISTS idx_messages_wa_id
    ON messages(wa_message_id);

CREATE INDEX IF NOT EXISTS idx_pipeline_runs_message
    ON pipeline_runs(message_id);
