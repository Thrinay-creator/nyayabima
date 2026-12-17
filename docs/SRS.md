# NyayaBima — Updated Software Requirements Specification (SRS)
**Version:** 1.1 (Free-Tools & Design Override Applied)  
**Date:** December 17, 2026  
**Target Platform:** Web Application (React + Vite + FastAPI + Supabase Free PostgreSQL + Local Ollama)  
**Primary Market:** India

---

## 1. Override & Conflict Resolution Summary

This SRS incorporates the **NyayaBima Free-Tools and Design Override**, resolving conflicts with the v1.0 baseline SRS:

| Area | v1.0 SRS Baseline | v1.1 Override (Authoritative) |
|---|---|---|
| **AI / LLM Inference** | Cloud Gemini API (paid/quota) | **Flexible Multi-Provider Free-Tier AI** via `AIProviderManager` (`GeminiProvider` primary via `google-genai`, `GroqProvider` fallback via `groq`). Bounded retries, circuit breaker, explicit user consent, PII redaction, and actionable error if unavailable. |
| **Embeddings & Reranking** | Cloud embedding service | Local `sentence-transformers/all-MiniLM-L6-v2` (384-dim) + `cross-encoder/ms-marco-MiniLM-L-6-v2` reranker. |
| **Database** | Generic PostgreSQL + pgvector | **Supabase Free PostgreSQL ONLY** (`pgvector` + PostgreSQL Full Text Search `tsvector`). No Supabase Auth or Supabase Storage. |
| **Authentication** | External or generic auth | FastAPI **JWT** access tokens + **Argon2** password hashing + user ownership checks + PostgreSQL RLS. |
| **Document Storage** | Cloud object storage | Private backend local storage (`storage/private_docs`) in dev; optional PostgreSQL `BYTEA` with strict 10 MB limit for small hackathon deployments. Never public URLs. |
| **UI / Design System** | Generic React UI | **Tailwind CSS + DaisyUI** (`nyayabima` light theme: Forest Green `#176B5B`, Warm Amber `#D9A441`, Warm Ivory `#FAF8F2`, Charcoal `#292D2A`; plus `nyayabima-dark`), Lucide React, Motion. |
| **PDF Export** | Generic PDF export | **ReportLab** server-side PDF generation. |
| **OCR** | Generic OCR | **PyMuPDF** (`fitz`) primary extraction + **Tesseract OCR** (`pytesseract`) fallback for scanned pages. |

---

## 2. Core Functional Requirements (Retained & Enforced)

- **FR-01 Authentication & Guest Mode:** Email/password registration and login via Argon2 + JWT; isolated per-user cases; limited guest mode (ephemeral session, max 1 active case, no persistent multi-case history).
- **FR-02 Document Upload:** Upload policy PDF and rejection letter PDF; validate `%PDF-` header, size (<= 10 MB), non-encrypted/non-corrupted; auto-classify (`policy` vs `rejection_letter`) with uncertain-classification confirmation prompt.
- **FR-03 PDF Processing & OCR:** Extract text per page with PyMuPDF; fallback to Tesseract OCR when extracted text is sparse; preserve page numbers, section headings, and clause numbers; extract metadata (policy number, claim number, rejection date, rejection reason).
- **FR-04 Hybrid RAG Retrieval:** Clause-aware chunking -> `all-MiniLM-L6-v2` embeddings -> `pgvector` semantic search + PostgreSQL `tsvector` FTS -> Reciprocal Rank Fusion (RRF) -> `ms-marco-MiniLM-L-6-v2` cross-encoder reranking. Strictly scoped to `(user_id, case_id)`.
- **FR-05 & FR-06 Claim Rejection Analysis & Evidence Classification:** Compare stated rejection reason against policy wording; classify evidence into **Supporting**, **Contradicting**, **Conditional**, and **Missing**; distinguish facts from AI interpretations.
- **FR-07 Independent Citation Verification:** Every cited claim is independently verified against stored `document_chunks` (`document_id`, `page_number`, `clause_number`, `source_text`) belonging to the authenticated user's case. Unverified citations are flagged/rejected.
- **FR-08 Appeal Letter Generation & Export:** Structured appeal draft referencing verified clauses and missing evidence, editable in UI, marked as requiring user review before submission, exportable as PDF via ReportLab.
- **FR-09 Escalation Checklist:** Step-by-step grievance workflow: (1) Insurer Grievance Redressal Officer (GRO) — 15-day response timeline under IRDAI Protection of Policyholders' Interests Regulations, (2) IRDAI Bima Bharosa (IGMS) portal, (3) Insurance Ombudsman (within 1 year of final rejection/non-resolution, subject to pecuniary jurisdiction up to Rs. 50 lakh and personal lines eligibility).
- **FR-10 Multilingual Support:** English (`en`), Hindi (`hi`), and Telugu (`te`) explanations and appeal drafts while keeping original English policy clause text accessible.
- **FR-11 Interactive AI Assistant:** Case-scoped Q&A using Hybrid RAG + Ollama with inline citations and explicit uncertainty indicators.
- **FR-12 History & Deletion:** View saved cases, reopen reports, and cascade-delete cases, documents, chunks, embeddings, analyses, citations, and appeals.

---

## 3. Free-Tier Quotas & Operational Limitations

- **Supabase Free Tier:** 500 MB database storage, pauses after 7 days of inactivity, no guaranteed persistent local filesystem on serverless hosts.
- **Local Sentence-Transformers:** Runs locally (`all-MiniLM-L6-v2` + `ms-marco-MiniLM-L-6-v2`) with zero API cost.
- **External Free-Tier AI APIs (Gemini & Groq):** Subject to Google AI Studio and GroqCloud free-tier rate limits (RPM/TPM/daily quotas). External free-tier APIs are not guaranteed confidential under enterprise terms; therefore, NyayaBima enforces explicit per-case user consent, redacts unnecessary personal identifiers, and sends only minimal retrieved excerpts.
- **Tesseract OCR:** Requires `tesseract-ocr` binary installed on host OS for scanned PDF fallback; digital PDFs work without Tesseract.
