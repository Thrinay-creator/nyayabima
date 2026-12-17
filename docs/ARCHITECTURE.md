# NyayaBima — System Architecture & Implementation Plan

## 1. High-Level Architecture

```
+-------------------------------------------------------------------+
| Frontend (React + Vite + TypeScript + Tailwind + DaisyUI)         |
| - Custom `nyayabima` & `nyayabima-dark` themes                    |
| - Landing, Auth, Dashboard, Upload, Analysis, Appeal, Chat, Guide |
+---------------------------------+---------------------------------+
                                  | HTTPS / REST (JWT Bearer)
                                  v
+-------------------------------------------------------------------+
| Backend (Python FastAPI + Pydantic v2 + SQLAlchemy 2.x)           |
| - Auth Module: Argon2id hashing, HS256 JWT, Guest session token   |
| - Rate Limiter & Security Middleware                              |
| - Document Service: PDF validation, Private disk / BYTEA storage  |
| - Extraction: PyMuPDF (fitz) + Tesseract OCR fallback             |
| - Hybrid RAG Engine:                                              |
|     1. Clause-aware chunker                                       |
|     2. Local Embeddings (all-MiniLM-L6-v2, 384-d)                 |
|     3. pgvector cosine + PostgreSQL FTS (tsvector) + RRF          |
|     4. Cross-Encoder Reranker (ms-marco-MiniLM-L-6-v2)            |
|     5. AIProviderManager (Gemini Primary + Groq Fallback)         |
|     6. PII Redaction + Explicit User Consent Gate                 |
|     7. Pydantic Schema Validation + Citation Verifier             |
| - Appeal & ReportLab PDF Exporter                                 |
+---------------------------------+---------------------------------+
                                  | SQL (psycopg / SQLAlchemy)
                                  v
+-------------------------------------------------------------------+
| Database: Supabase Free PostgreSQL (pgvector + FTS + RLS)         |
| - users, claim_cases, documents, document_chunks (vector(384),    |
|   tsvector), analyses, citations, appeals, chat_messages          |
+-------------------------------------------------------------------+
```

## 2. Repository Structure

```
nyayabima/
├── docs/
│   ├── SRS.md
│   ├── ARCHITECTURE.md
│   └── DEPLOYMENT.md
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── models.py
│   │   ├── schemas.py
│   │   ├── security.py          # Argon2, JWT, rate limiting, ownership
│   │   ├── routers/
│   │   │   ├── auth.py
│   │   │   ├── cases.py
│   │   │   ├── documents.py
│   │   │   ├── analysis.py
│   │   │   ├── appeals.py
│   │   │   └── chat.py
│   │   └── services/
│   │       ├── storage.py       # Private local disk + optional BYTEA
│   │       ├── pdf_processor.py # PyMuPDF + Tesseract OCR + classifier
│   │       ├── chunker.py       # Clause-aware chunking
│   │       ├── embeddings.py    # all-MiniLM-L6-v2 + CrossEncoder
│   │       ├── rag.py           # pgvector + FTS + RRF + Rerank
│   │       ├── ollama_client.py # Local Ollama HTTP client + health
│   │       ├── analyzer.py      # Evidence analysis + CitationVerifier
│   │       ├── appeal_gen.py    # Appeal drafting + ReportLab PDF
│   │       └── escalation.py    # IRDAI & Ombudsman checklist
│   ├── migrations/
│   │   └── 001_initial_schema.sql
│   ├── tests/
│   ├── requirements.txt
│   └── .env.example
└── frontend/
    ├── src/
    │   ├── main.tsx
    │   ├── App.tsx
    │   ├── index.css            # Tailwind v4 + DaisyUI nyayabima theme
    │   ├── api/                 # Typed fetch client
    │   ├── context/             # Auth & language context
    │   ├── components/          # Reusable DaisyUI components & Layout
    │   └── pages/               # Landing, Auth, Dashboard, CaseDetail, etc.
    ├── package.json
    └── vite.config.ts
```

## 3. Phased Implementation Plan

1. **Phase 1 — Backend Core & Database Schema**: SQLAlchemy models, PostgreSQL `001_initial_schema.sql` with `pgvector`, `tsvector` GIN index, and RLS policies, config, and health check.
2. **Phase 2 — Auth, Cases & Private Document Upload**: Argon2 + JWT auth, guest mode, case CRUD with ownership checks, PDF validation, private storage / BYTEA, PyMuPDF + Tesseract OCR + document classification + clause-aware chunking.
3. **Phase 3 — Hybrid RAG & Ollama Pipeline**: `all-MiniLM-L6-v2` embeddings, pgvector + FTS + RRF retrieval, `ms-marco-MiniLM-L-6-v2` reranking, Ollama `qwen2.5:3b` structured analysis, Pydantic validation, independent citation verification.
4. **Phase 4 — Appeals, Chat & Escalation**: Appeal letter generation & editing, ReportLab PDF export, case-scoped RAG chat, IRDAI/Ombudsman escalation checklist, multilingual support (`en`, `hi`, `te`).
5. **Phase 5 — DaisyUI Frontend**: `nyayabima` & `nyayabima-dark` themes, responsive shell (drawer/navbar), Landing page, Auth, Dashboard, Upload, Analysis (color-coded evidence & clickable citations), Appeal Editor, AI Chat, Escalation Checklist.
6. **Phase 6 — Verification & Testing**: Backend `pytest` suite (auth, ownership isolation, PDF extraction, RRF & citation verification, API integration) + Frontend TypeScript/Vite build verification + live local server check.
