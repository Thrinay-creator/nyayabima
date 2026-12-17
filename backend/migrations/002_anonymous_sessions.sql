-- Migration 002: Anonymous Session Architecture & Retention
-- Preserves all existing tables, foreign keys, pgvector HNSW, tsvector GIN, and RLS policies.

CREATE TABLE IF NOT EXISTS anonymous_sessions (
    session_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL UNIQUE REFERENCES users(user_id) ON DELETE CASCADE,
    token_jti TEXT NOT NULL,
    ai_requests_used INTEGER NOT NULL DEFAULT 0,
    expires_at TIMESTAMPTZ NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_anonymous_sessions_expires_at ON anonymous_sessions(expires_at);
CREATE INDEX IF NOT EXISTS idx_anonymous_sessions_owner_id ON anonymous_sessions(owner_id);

ALTER TABLE anonymous_sessions ENABLE ROW LEVEL SECURITY;

CREATE POLICY anonymous_sessions_owner_policy ON anonymous_sessions
    USING (owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid);
