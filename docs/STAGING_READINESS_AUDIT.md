# NyayaBima — Production & Staging Deployment Readiness Audit

**Date:** December 17, 2026  
**Scope:** Configuration, Persistent Storage, OCR, Performance, Security, and Staging Deployment Plan  
**Status:** **READY FOR STAGING** (Not yet production-deployed; deployment-specific checks pending live staging host)

---

## 1. Production Architecture Diagram

```
                 HTTPS (TLS 1.3)
                        │
                        ▼
        ┌───────────────────────────────┐
        │   Reverse Proxy / Edge CDN    │
        │  (Vercel Hobby / Nginx / Caddy)│
        │  - Serves Vite SPA (dist/)    │
        │  - Proxies /api/* same-origin │
        └───────────────┬───────────────┘
                        │ Same-Origin /api/* (HttpOnly, Secure, SameSite=Lax)
                        ▼
        ┌───────────────────────────────────────────────┐
        │         FastAPI Backend (Uvicorn / Gunicorn)  │
        │  - Signed HttpOnly Anonymous Session Cookie   │
        │  - Per-IP (hashed) & Per-Session Rate Limiter │
        │  - PyMuPDF + Tesseract OCR (eng/hin/tel)      │
        │  - Local Embeddings (all-MiniLM-L6-v2)        │
        │  - Cross-Encoder Reranker (ms-marco-MiniLM)   │
        │  - AIProviderManager (Groq Primary / Gemini)  │
        │  - ReportLab Appeal PDF Generator             │
        └───────┬───────────────────────────┬───────────┘
                │                           │
                │ HTTPS (Server-to-Server)  │ PostgreSQL + SSL (Session Pooler :5432)
                ▼                           ▼
┌───────────────────────────┐   ┌──────────────────────────────────────────┐
│ External Free-Tier AI APIs│   │ Supabase Free PostgreSQL (ONLY DB)       │
│ - Groq (openai/gpt-oss-20b│   │ - 9 tables + Foreign Keys + ON DELETE    │
│ - Gemini (optional)       │   │   CASCADE                                │
│ - PII-redacted excerpts   │   │ - pgvector (vector(384) HNSW)            │
│ - Consent-gated           │   │ - tsvector GIN Full-Text Search          │
└───────────────────────────┘   │ - Transaction-local RLS (app.current_uid)│
                                │ - Optional BYTEA private PDF storage     │
                                └──────────────────────────────────────────┘
```

> [!IMPORTANT]
> **Same-Origin Cookie Requirement:** Because `nyayabima_session` uses `SameSite=Lax` (`security.py:46`), hosting the frontend on `https://app.vercel.app` and the backend on a *different* domain (e.g., `https://api.example.com`) will prevent browsers from sending the `HttpOnly` cookie on cross-origin `POST`/`PUT`/`DELETE` requests. **Either** proxy `/api/*` through the frontend host (recommended — preserves `SameSite=Lax` CSRF protection) **or** configure `SameSite=None; Secure=True` with strict `FRONTEND_ORIGINS`.

---

## 2. Environment Configuration Checklist

| Variable | Local QA Value | Staging / Production Requirement | Observed Status in Codebase |
|---|---|---|---|
| `COOKIE_SECURE` | `false` | **`true`** (HTTPS-only) | Implemented in `config.py:22` & `security.py:45` |
| `DEBUG` | `false` | **`false`** | Implemented in `config.py:12` |
| `JWT_SECRET` | 64-char secret in `.env` | **Unique >= 32-char CSPRNG secret** | **Gap:** `config.py:18` has a dev fallback string; staging startup must reject the default secret when `COOKIE_SECURE=true` |
| `DATABASE_URL` | Supabase IPv4 Session Pooler (`aws-1-eu-west-1.pooler.supabase.com:5432`) | **Session Pooler + `sslmode=require`** | Verified live (`database.py:11-39`) |
| `FRONTEND_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | **Exact HTTPS origin(s)** (no `*`) | Implemented in `config.py:59` & `main.py:44` |
| `CORS allow_methods / headers` | `["*"]` | **Explicit allowlist** (`GET, POST, PUT, DELETE, OPTIONS`, `Content-Type`) | **Improvement needed** in `main.py:47-48` |
| `STORAGE_BACKEND` | `local` | **`postgres_bytea`** (multi-instance safe) | Implemented in `storage.py:41-66` |
| `AI_PRIMARY_PROVIDER` | `groq` | `groq` (or `gemini` if free-tier enabled) | Verified live |
| `GEMINI_API_KEY` / `GROQ_API_KEY` | Set in `backend/.env` | **Backend env / secret manager only** | Verified absent from frontend & Git |
| `TESSERACT_CMD` | Unset (not installed locally) | **`/usr/bin/tesseract`** (Linux container) or `C:\Program Files\Tesseract-OCR\tesseract.exe` | **Not installed locally** |

---

## 3. Storage Architecture Comparison & Recommendation

Per the **Free-Tools and Design Override**, Supabase is **exclusively** the PostgreSQL database (`Do not use Supabase Auth or Supabase Storage`).

| Criterion | Local Disk (`STORAGE_BACKEND=local`) | Supabase Storage (Prohibited by Override) | PostgreSQL `BYTEA` (`STORAGE_BACKEND=postgres_bytea`) |
|---|---|---|---|
| **Multi-instance support** | ❌ Fails (files on single container disk) | ✅ Shared object store | ✅ Shared across all backend instances |
| **Policy compliance** | ✅ Local dev only | ❌ Violates "Do not use Supabase Storage" | ✅ Compliant (Supabase = PostgreSQL only) |
| **Ownership & RLS** | FastAPI `owner_id` check | Requires signed URLs / Supabase Auth | ✅ FastAPI check + PostgreSQL RLS + `ON DELETE CASCADE` |
| **Retention & deletion** | Disk unlink + DB delete | Separate storage API delete | ✅ Single atomic DB cascade (`DELETE FROM users`) |
| **Upload limits** | 10 MB enforced in FastAPI | Configurable | ✅ 10 MB enforced in FastAPI + DB `CHECK (file_size_bytes <= 10485760)` |
| **Capacity limit** | Host disk | 1 GB Free Tier | ⚠️ **500 MB** Supabase Free DB quota |

**Recommendation:**
1. **Staging / Hackathon Deployment**: Switch `STORAGE_BACKEND=postgres_bytea` in staging `.env`. With `MAX_UPLOAD_SIZE_MB=10`, `MAX_DOCS_PER_CASE=6`, `MAX_CASES_PER_SESSION=5`, and 7-day automatic retention cleanup, PostgreSQL `BYTEA` works out-of-the-box across multiple backend instances with zero extra services.
2. **High-Volume Production (>300 MB PDFs)**: If PDF volume approaches the 500 MB Supabase Free DB limit, add an S3-compatible adapter (e.g., **Cloudflare R2 Free Tier — 10 GB/month, zero egress**) behind `storage.py` rather than Supabase Storage.

---

## 4. OCR Deployment Plan

Current behavior in `backend/app/services/pdf_processor.py`:
- **Text-based PDFs**: Extracted via PyMuPDF (`pymupdf`); OCR is skipped (`ocr_used=False`).
- **Scanned PDFs (`< 40 chars` on a page)**: Falls back to `pytesseract.image_to_string(img, lang="eng")` at 200 DPI.
- **OCR Failure**: If `tesseract` is missing or fails on all pages (`total_chars < 20`), raises `PDFProcessingError("No readable text could be extracted from this PDF. Install Tesseract OCR for scanned PDFs.")` -> HTTP `422`.
- **Untested Scenarios Locally**: Multi-page scanned PDFs, low-quality/skewed scans, and Hindi/Telugu scanned PDFs (`lang="eng"` is currently hardcoded, so non-English scanned pages require `tesseract-ocr-hin` and `tesseract-ocr-tel` traineddata + configurable `OCR_LANGS=eng+hin+tel`).

**Staging Container Installation (`Dockerfile` / Linux):**
```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr-tel \
    && rm -rf /var/lib/apt/lists/*
```
**Windows Host Installation:**
```powershell
winget install UB-Mannheim.TesseractOCR
# Set TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe in backend/.env
```

---

## 5. Performance Optimization Report (Observed Latencies)

Measured against live Supabase (`eu-west-1` Session Pooler) and Groq (`openai/gpt-oss-20b`) from `127.0.0.1`:

| Operation | Measured Latency | Root Cause & Safe Optimization |
|---|---|---|
| `GET /api/health` | `1,084.8 ms` | Remote `eu-west-1` DB round-trip. Keep lightweight; cache `ai_manager.health_check()` (static config). |
| `POST /api/session` | `1,784.5 ms` | Remote DB insert (`users` + `anonymous_sessions`). Acceptable for once-per-visitor init. |
| `POST /api/cases` | `3,839.5 ms` | Sequential `COUNT(*)` + `INSERT` + `REFRESH` over WAN. Keep `pool_size` warm. |
| `POST /api/documents/upload` (first call) | `13,948.6 ms` | **Cold start** loading `all-MiniLM-L6-v2` + PyMuPDF + bulk chunk `INSERT`s. **Fix:** Pre-warm `get_embedding_model()` and `get_reranker_model()` in FastAPI `lifespan`, and use `db.bulk_save_objects()` / batched `INSERT` for chunks. |
| `POST /api/cases/{id}/analyze` | `21,579 ms` | 3 sequential `hybrid_retrieve()` calls + Groq LLM inference (`openai/gpt-oss-20b`) + citation verification. **Fix:** Embed the 3 retrieval queries in a single `embed_texts([...])` batch call; keep sequential DB queries or async background job for >20-page PDFs. |
| `POST /api/analysis/{id}/chat` | `7,255 ms` | Hybrid RAG + Groq chat inference. Within normal LLM latency. |
| `POST /api/analysis/{id}/appeal` | `4,952 ms` | Groq structured appeal generation. |
| `GET /api/cases/{id}/checklist` | `1,603.3 ms` | Deterministic checklist + latest analysis lookup. |

> [!NOTE]
> **Multi-Worker Rate Limiting:** `security.py` currently stores rate-limit timestamps in an in-memory `_rate_buckets` dict. With >1 Uvicorn/Gunicorn worker, limits are per-worker rather than global; for multi-instance staging, back rate limiting with a lightweight PostgreSQL table or single-worker async FastAPI + Redis (free Upstash/local).

---

## 6. Security Checklist

- [x] `HttpOnly` anonymous session cookie (`nyayabima_session`) — verified unreachable via `document.cookie` / present in `Set-Cookie`.
- [x] `SameSite=Lax` cookie flag — verified.
- [ ] `COOKIE_SECURE=true` — **Required** in staging `.env` under HTTPS.
- [ ] Same-origin `/api/*` proxy (or `SameSite=None; Secure=true`) — **Required** if frontend & backend are on different domains.
- [ ] Reject default `JWT_SECRET` when `COOKIE_SECURE=true` — **Recommended** startup guard in `config.py`.
- [x] Token rotation (`POST /api/session/refresh`) invalidates previous `jti`.
- [x] PostgreSQL RLS verified under `SET LOCAL ROLE authenticated` + transaction-local `app.current_user_id` cleared on session close.
- [x] Cross-visitor ownership checks (`404`) verified across all case/document/analysis/appeal/chat endpoints.
- [x] AI consent enforcement (`403` without consent) & `allowed_providers` fallback restriction verified.
- [x] PII redaction (`redact_pii`) applied before external AI calls.
- [x] Zero API keys in frontend bundle, browser network traffic, or Git history.

---

## 7. Staging Deployment Instructions

### 1. Database (Supabase Free PostgreSQL)
1. Confirm migrations [001_initial_schema.sql](file:///c:/Users/jayav/.gemini/antigravity/scratch/nyayabima/backend/migrations/001_initial_schema.sql) and [002_anonymous_sessions.sql](file:///c:/Users/jayav/.gemini/antigravity/scratch/nyayabima/backend/migrations/002_anonymous_sessions.sql) are applied (already applied to `aefzpveljllpzefynlqp`).
2. Use the **IPv4 Session Pooler** URI (`aws-1-eu-west-1.pooler.supabase.com:5432`, `sslmode=require`) in `DATABASE_URL`.
3. **Backup & Recovery**: Enable Supabase scheduled backups or run periodic `pg_dump` before schema migrations. **Rollback**: Keep migrations additive; if a migration fails, restore from pre-migration snapshot or drop newly added table (`DROP TABLE IF EXISTS anonymous_sessions;`) while preserving `001_initial_schema`.

### 2. Backend Hosting (Container / VM with Python 3.11+ & Tesseract)
1. Set production environment variables:
   - `COOKIE_SECURE=true`, `DEBUG=false`, strong random `JWT_SECRET`, `STORAGE_BACKEND=postgres_bytea`
   - `DATABASE_URL=...`, `GROQ_API_KEY=...`, `AI_PRIMARY_PROVIDER=groq`, `FRONTEND_ORIGINS=https://<your-staging-domain>`
2. Start with Uvicorn: `uvicorn app.main:app --host 0.0.0.0 --port 8000`
3. Configure `/api/health` as the liveness/readiness probe (`status == "ok"` and `database.ok == true`).
4. Schedule periodic `cleanup_expired_sessions()` (already runs on startup; add a daily cron/scheduled job in production).

### 3. Frontend Hosting (Vercel Hobby)
1. Build: `npm run build` (`dist/`).
2. Configure `vercel.json` rewrite `/api/:path*` -> `https://<your-backend-host>/api/:path*` so session cookies remain **same-origin** (`SameSite=Lax; Secure; HttpOnly`).

---

## 8. Remaining Production Blockers
1. **Tesseract OCR Missing Locally**: Live OCR on scanned, multi-page, low-quality, and Hindi/Telugu PDFs is **UNTESTED** until deployed to a host/container with `tesseract-ocr` installed.
2. **HTTPS Staging Host Not Yet Provisioned**: `COOKIE_SECURE=true` and cross-origin/same-origin proxy cookie delivery under TLS have not been tested on a live HTTPS domain yet.
3. **Gemini Free-Tier Project**: The configured Google Cloud project returns `403 PERMISSION_DENIED` for Gemini free tier; Groq (`openai/gpt-oss-20b`) is primary, so automatic Gemini fallback is currently inactive unless a free-tier-enabled `GEMINI_API_KEY` is supplied.
---

## 9. Controlled Staging Implementation Summary (Completed)

### 1. Changes Implemented
- **Security Hardening** (`config.py`, `security.py`, `main.py`):
  - Removed hardcoded `JWT_SECRET` fallback; `validate_security_config()` fails startup if `ENVIRONMENT` is `staging`/`production` and `JWT_SECRET` is missing, `< 32` chars, or a placeholder, or if `COOKIE_SECURE=false`, `DEBUG=true`, or `FRONTEND_ORIGINS` contains `*`.
  - Restricted CORS to explicit methods (`GET`, `POST`, `PUT`, `DELETE`, `OPTIONS`) and headers (`Content-Type`, `X-Requested-With`).
  - Added `verify_csrf_origin()` rejecting cross-origin mutating requests (`403`), and disabled `/docs` & `/redoc` in hosted environments.
- **Same-Origin API Proxy** (`frontend/vercel.json`, `frontend/api/[...path].ts`):
  - Edge proxy forwarding `/api/*` to `process.env.BACKEND_ORIGIN`, preserving HTTP methods, request bodies, status codes, headers, and `Set-Cookie` headers without redirect loops.
- **PostgreSQL `BYTEA` Storage & Monitoring** (`storage.py`, `main.py`):
  - Added `get_storage_stats(db)` surfacing aggregate document count and stored MB in `/api/health` (no PII). Verified upload, `/view` download, ownership, deletion, and 10 MB limit in `postgres_bytea` mode.
- **OCR Runtime & Container Packaging** (`pdf_processor.py`, `backend/Dockerfile`):
  - Added `OCR_LANGUAGES` config (`eng+hin+tel` in staging), `check_ocr_health()` in `/api/health`, and `backend/Dockerfile` installing `tesseract-ocr` with `eng`, `hin`, and `tel` packs.
- **Performance** (`embeddings.py`, `documents.py`, `main.py`):
  - Added non-blocking background `prewarm_models(background=True)` in FastAPI `lifespan` and batched `db.add_all()` for document chunks.
- **Staging Templates**: Added `backend/.env.staging.example` and `frontend/.env.staging.example` (zero secrets).

### 2. Local vs. Hosted Staging Test Results
- **Local & Live-Supabase `pytest` Suite** (`-k "not test_live_gemini_provider"`): **27 PASSED, 0 FAILED, 1 DESELECTED** (`83.63s`), including `test_staging_security_config_fails_fast`, `test_csrf_rejects_untrusted_origin`, `test_postgres_bytea_storage_upload_view_stats_and_delete`, `test_ocr_health_and_multipage_scanned_pdf_error_handling`, `test_global_storage_quota_and_internal_cleanup_token`, `test_live_supabase_schema_extensions_indexes_and_rls`, and `test_live_supabase_and_groq_anonymous_workflow`.
- **Measured Process RSS Memory**: `17.7 MB` (base Python) -> `534.2 MB` (after `all-MiniLM-L6-v2` + PyTorch) -> `626.3 MB` (after `ms-marco-MiniLM-L-6-v2`). Render services with 512 MB RAM will OOM; use **>= 1 GB RAM** (e.g., Render Standard 2 GB) for staging.
- **Frontend Build (`VITE_API_BASE_URL=/api npm run build`)**: **PASSED** (`3.73s`, `daisyUI 5.8.3`, 0 TypeScript errors).
- **Hosted Staging Verification**: **UNTESTED** (awaiting manual deployment to Vercel + Render Frankfurt + Supabase; see [STAGING_DEPLOYMENT_GUIDE.md](file:///c:/Users/jayav/.gemini/antigravity/scratch/nyayabima/docs/STAGING_DEPLOYMENT_GUIDE.md)).

### 3. Remaining Blockers Before Production
1. Live HTTPS staging deployment to verify Vercel `[...path].ts` proxy + `COOKIE_SECURE=true` end-to-end.
2. Live scanned-PDF OCR verification inside the Linux container (`backend/Dockerfile`) with `eng+hin+tel` packs.
3. Shared rate-limit store (PostgreSQL/Redis) if scaling beyond 1 backend worker.
4. Optional free-tier-enabled `GEMINI_API_KEY` if Gemini fallback is desired alongside Groq.

