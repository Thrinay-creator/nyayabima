# NyayaBima — AI-Powered Insurance Claim Appeal Assistant for India

NyayaBima helps Indian policyholders understand claim rejection letters, compare them against policy wording using Hybrid RAG (`pgvector` + PostgreSQL Full-Text Search + Reciprocal Rank Fusion + Cross-Encoder Reranking), verify every citation against source pages, and draft evidence-backed appeal letters.

## Tech Stack (100% Free-Tools Policy)
- **Frontend**: React 18, Vite, TypeScript, Tailwind CSS v4, DaisyUI v5 (`nyayabima` & `nyayabima-dark` themes), Lucide React, Motion
- **Backend**: Python FastAPI, Pydantic v2, SQLAlchemy 2.x, Argon2id + JWT Auth, PyMuPDF, Tesseract OCR, ReportLab
- **Database**: Supabase Free PostgreSQL ONLY (`pgvector` + `tsvector` + RLS). No Supabase Auth or Supabase Storage.
- **Embeddings & Reranking**: Local `sentence-transformers/all-MiniLM-L6-v2` + `cross-encoder/ms-marco-MiniLM-L-6-v2`
- **Multi-Provider AI**: `AIProviderManager` with Google Gemini (`google-genai`, primary) and Groq (`groq`, fallback), bounded retries, circuit breaker, PII redaction, and explicit per-case user consent.

## Quick Start (Windows)

### 1. Backend
```powershell
cd nyayabima\backend
copy .env.example .env
# Set DATABASE_URL (Supabase Free PostgreSQL), JWT_SECRET, GEMINI_API_KEY, GROQ_API_KEY
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

### 2. Frontend
```powershell
cd nyayabima\frontend
npm install
npm run dev
```

### 3. Tests
```powershell
cd nyayabima\backend
.\.venv\Scripts\pytest.exe -v
```
