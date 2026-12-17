-- NyayaBima Initial PostgreSQL Schema (Supabase Free PostgreSQL + pgvector + FTS + RLS)
-- Note: Do NOT use Supabase Auth or Supabase Storage. FastAPI handles JWT & Argon2 auth.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Users
CREATE TABLE IF NOT EXISTS users (
    user_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    preferred_language TEXT NOT NULL DEFAULT 'en' CHECK (preferred_language IN ('en', 'hi', 'te')),
    is_guest BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 2. Claim Cases
CREATE TABLE IF NOT EXISTS claim_cases (
    case_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    insurance_type TEXT NOT NULL DEFAULT 'health',
    insurer_name TEXT,
    policy_number TEXT,
    claim_number TEXT,
    claim_status TEXT NOT NULL DEFAULT 'draft',
    preferred_language TEXT NOT NULL DEFAULT 'en' CHECK (preferred_language IN ('en', 'hi', 'te')),
    ai_consent_granted BOOLEAN NOT NULL DEFAULT FALSE,
    ai_allowed_providers JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_claim_cases_user_id ON claim_cases(user_id);

-- 3. Documents
CREATE TABLE IF NOT EXISTS documents (
    document_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    case_id UUID NOT NULL REFERENCES claim_cases(case_id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    document_type TEXT NOT NULL CHECK (document_type IN ('policy', 'rejection_letter', 'supporting_doc', 'unknown')),
    classification_confidence DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    needs_type_confirmation BOOLEAN NOT NULL DEFAULT FALSE,
    storage_backend TEXT NOT NULL DEFAULT 'local' CHECK (storage_backend IN ('local', 'postgres_bytea')),
    file_path TEXT,
    file_bytes BYTEA,
    file_size_bytes INTEGER NOT NULL CHECK (file_size_bytes > 0 AND file_size_bytes <= 10485760),
    original_filename TEXT NOT NULL,
    processing_status TEXT NOT NULL DEFAULT 'pending' CHECK (processing_status IN ('pending', 'processing', 'completed', 'failed')),
    processing_error TEXT,
    ocr_used BOOLEAN NOT NULL DEFAULT FALSE,
    page_count INTEGER NOT NULL DEFAULT 0,
    extracted_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_documents_case_id ON documents(case_id);
CREATE INDEX IF NOT EXISTS idx_documents_user_id ON documents(user_id);

-- 4. Document Chunks (pgvector 384-dim + PostgreSQL Full Text Search tsvector)
CREATE TABLE IF NOT EXISTS document_chunks (
    chunk_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    case_id UUID NOT NULL REFERENCES claim_cases(case_id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    page_number INTEGER NOT NULL,
    section_heading TEXT,
    clause_number TEXT,
    chunk_index INTEGER NOT NULL,
    extracted_text TEXT NOT NULL,
    embedding vector(384),
    search_tsv tsvector GENERATED ALWAYS AS (
        to_tsvector(
            'english',
            coalesce(section_heading, '') || ' ' || coalesce(clause_number, '') || ' ' || extracted_text
        )
    ) STORED,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_document_chunks_case_user ON document_chunks(user_id, case_id);
CREATE INDEX IF NOT EXISTS idx_document_chunks_document_id ON document_chunks(document_id);
CREATE INDEX IF NOT EXISTS idx_document_chunks_tsv ON document_chunks USING GIN(search_tsv);
CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding ON document_chunks USING hnsw (embedding vector_cosine_ops);

-- 5. Analyses
CREATE TABLE IF NOT EXISTS analyses (
    analysis_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    case_id UUID NOT NULL REFERENCES claim_cases(case_id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    rejection_reason TEXT,
    plain_language_summary TEXT,
    supporting_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    contradicting_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    conditional_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    neutral_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    missing_information JSONB NOT NULL DEFAULT '[]'::jsonb,
    appeal_recommendations JSONB NOT NULL DEFAULT '[]'::jsonb,
    uncertainty_notes TEXT,
    provider_used TEXT,
    model_used TEXT,
    language TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'hi', 'te')),
    analysis_status TEXT NOT NULL DEFAULT 'pending' CHECK (analysis_status IN ('pending', 'completed', 'failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_analyses_case_id ON analyses(case_id);
CREATE INDEX IF NOT EXISTS idx_analyses_user_id ON analyses(user_id);

-- 6. Citations (Independently verified against document_chunks)
CREATE TABLE IF NOT EXISTS citations (
    citation_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    analysis_id UUID NOT NULL REFERENCES analyses(analysis_id) ON DELETE CASCADE,
    case_id UUID NOT NULL REFERENCES claim_cases(case_id) ON DELETE CASCADE,
    document_id UUID NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    chunk_id UUID REFERENCES document_chunks(chunk_id) ON DELETE SET NULL,
    page_number INTEGER NOT NULL,
    clause_number TEXT,
    source_text TEXT NOT NULL,
    associated_claim TEXT NOT NULL,
    verified BOOLEAN NOT NULL DEFAULT FALSE,
    verification_note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_citations_analysis_id ON citations(analysis_id);
CREATE INDEX IF NOT EXISTS idx_citations_case_id ON citations(case_id);

-- 7. Appeals
CREATE TABLE IF NOT EXISTS appeals (
    appeal_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    analysis_id UUID NOT NULL REFERENCES analyses(analysis_id) ON DELETE CASCADE,
    case_id UUID NOT NULL REFERENCES claim_cases(case_id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    subject_line TEXT NOT NULL,
    generated_content TEXT NOT NULL,
    attachment_checklist JSONB NOT NULL DEFAULT '[]'::jsonb,
    language TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'hi', 'te')),
    review_status TEXT NOT NULL DEFAULT 'draft_requires_review' CHECK (review_status IN ('draft_requires_review', 'reviewed_by_user')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_appeals_analysis_id ON appeals(analysis_id);
CREATE INDEX IF NOT EXISTS idx_appeals_user_id ON appeals(user_id);

-- 8. Chat Messages
CREATE TABLE IF NOT EXISTS chat_messages (
    message_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    analysis_id UUID NOT NULL REFERENCES analyses(analysis_id) ON DELETE CASCADE,
    case_id UUID NOT NULL REFERENCES claim_cases(case_id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    citations JSONB NOT NULL DEFAULT '[]'::jsonb,
    uncertainty TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_analysis_id ON chat_messages(analysis_id);

-- 9. Row Level Security (RLS)
-- FastAPI sets `SET LOCAL app.current_user_id = '<uuid>'` per authenticated transaction.
ALTER TABLE claim_cases ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE analyses ENABLE ROW LEVEL SECURITY;
ALTER TABLE citations ENABLE ROW LEVEL SECURITY;
ALTER TABLE appeals ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_messages ENABLE ROW LEVEL SECURITY;

CREATE POLICY claim_cases_owner_policy ON claim_cases
    USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid);

CREATE POLICY documents_owner_policy ON documents
    USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid);

CREATE POLICY document_chunks_owner_policy ON document_chunks
    USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid);

CREATE POLICY analyses_owner_policy ON analyses
    USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid);

CREATE POLICY citations_owner_policy ON citations
    USING (
        EXISTS (
            SELECT 1 FROM claim_cases c
            WHERE c.case_id = citations.case_id
              AND c.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
    );

CREATE POLICY appeals_owner_policy ON appeals
    USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid);

CREATE POLICY chat_messages_owner_policy ON chat_messages
    USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid);
