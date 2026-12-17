# NyayaBima — Free Deployment & Local Demonstration Guide

## 1. Free-Tier Architecture Evaluation

| Component | Recommended Free Option | Quotas & Limitations |
|---|---|---|
| **Frontend** | **Vercel Hobby** or **GitHub Pages** | Static SPA build (`vite build`). Free tier has 100 GB bandwidth/month on Vercel Hobby; no server-side secrets. |
| **Database** | **Supabase Free PostgreSQL** | 500 MB database storage, 2 free active projects, pauses after 7 days of inactivity, shared CPU. `pgvector` and PostgreSQL FTS (`tsvector`) are supported natively. **Do not use Supabase Auth or Supabase Storage.** |
| **Backend** | **Local FastAPI** (or free Python host with env vars) | FastAPI handles JWT/Argon2 auth, PDF extraction, local embeddings, and multi-provider AI orchestration. |
| **AI Inference** | **Google Gemini (Free Tier) + Groq (Free Tier)** | Configured via `GEMINI_API_KEY` and `GROQ_API_KEY`. Automatic fallback with bounded retries and circuit breaker; zero paid subscriptions. |
| **Document Storage** | **Private Backend Disk** (`./storage/private_docs`) or **PostgreSQL `BYTEA`** | Local disk is used during local development. For ephemeral/containerized hackathon demos, `STORAGE_BACKEND=postgres_bytea` stores PDFs inside Supabase Free PostgreSQL with a strict **10 MB** per-file limit (respecting the 500 MB DB quota). Never use public URLs or frontend folders. |

## 2. Local Setup & Run Instructions

### Prerequisites
1. **Python 3.11+** and **Node.js 20+**
2. **Free-Tier AI API Keys**:
   - **Gemini**: Create a free API key in Google AI Studio and set `GEMINI_API_KEY`.
   - **Groq (Fallback)**: Create a free API key in GroqCloud and set `GROQ_API_KEY`.
3. **Tesseract OCR** (only needed for scanned/image-only PDFs):
   - Windows: Install UB-Mannheim Tesseract OCR and add to `PATH` (or set `TESSERACT_CMD`).
   - Linux/macOS: `apt install tesseract-ocr` / `brew install tesseract`.
4. **PostgreSQL with pgvector** (Supabase Free PostgreSQL connection string in `DATABASE_URL`):
   - Run `backend/migrations/001_initial_schema.sql` against your Supabase Postgres database.

### Backend
```bash
cd nyayabima/backend
python -m venv .venv
.venv\Scripts\activate   # or source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env   # configure DATABASE_URL, JWT_SECRET, OLLAMA_MODEL
uvicorn app.main:app --reload --port 8000
```

### Frontend
```bash
cd nyayabima/frontend
npm install
npm run dev
```
