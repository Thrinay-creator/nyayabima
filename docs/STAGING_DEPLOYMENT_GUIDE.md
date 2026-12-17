# NyayaBima — Staging Deployment Guide (Vercel + Render + Supabase)

> [!IMPORTANT]
> **Manual Deployment Checklist:** Follow these steps in order. Never commit actual secrets (`DATABASE_URL`, `JWT_SECRET`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `CLEANUP_CRON_TOKEN`) to Git.

## 1. Backend on Render (Frankfurt Region, Docker)
1. **Create Render Web Service**: In Render Dashboard, click **New + -> Web Service** and connect your Git repository.
2. **Select Repository & Dockerfile**: Set **Runtime** to `Docker`, **Dockerfile Path** to `./backend/Dockerfile`, and **Docker Context** to `./backend` (or import `render.yaml` Blueprint).
3. **Select Frankfurt Region**: Choose **Frankfurt (EU Central)** to co-locate near your Supabase `eu-west-1` database.
   - *Plan & Memory Note*: Local embeddings (`all-MiniLM-L6-v2` + `ms-marco-MiniLM-L-6-v2` + PyTorch) require **~750–950 MB RSS** at runtime. Render Free (512 MB RAM) will likely OOM when loading Sentence-Transformers and also spins down after 15 minutes of inactivity (causing ~30–60s cold starts). Use **Render Standard (2 GB RAM)** or **Starter (512 MB with `PREWARM_MODELS=false`, though 1 GB+ RAM is strongly recommended)**.
4. **Configure Environment Variables** (from `backend/.env.staging.example`):
   - `ENVIRONMENT=staging`, `DEBUG=false`, `COOKIE_SECURE=true`
   - `STORAGE_BACKEND=postgres_bytea`, `MAX_TOTAL_STORAGE_MB=250`, `STORAGE_WARNING_THRESHOLD_PCT=80`
   - `DATABASE_URL` = Supabase IPv4 Session Pooler URI (`aws-1-eu-west-1.pooler.supabase.com:5432`, `sslmode=require`)
   - `JWT_SECRET` = 48+ char random secret (`openssl rand -base64 48`)
   - `GROQ_API_KEY`, `AI_PRIMARY_PROVIDER=groq`, `AI_FALLBACK_PROVIDER=gemini`, `GEMINI_API_KEY` (optional)
   - `TESSERACT_CMD=/usr/bin/tesseract`, `OCR_LANGUAGES=eng+hin+tel`
   - `FRONTEND_ORIGINS=https://<your-vercel-staging-domain>.vercel.app`
   - `TRUSTED_PROXY_IPS=*`, `CLEANUP_CRON_TOKEN` = random token (for optional free external cron)
5. **Deploy Backend**: Trigger manual deploy in Render.
6. **Verify Backend Health**: Open `https://<your-render-service>.onrender.com/api/health` and confirm:
   - `status: "ok"`, `database.ok: true`, `ocr.available: true` (`eng`, `hin`, `tel`), `ai_providers.available: true`, `storage.backend: "postgres_bytea"`.

## 2. Frontend on Vercel
7. **Create Vercel Project**: Import the same Git repository in Vercel.
8. **Configure Root Directory**: Set **Root Directory** to `frontend`, **Build Command** to `npm run build`, and **Output Directory** to `dist`.
9. **Configure API Proxy & Env Vars** (from `frontend/.env.example`):
   - Set `VITE_API_BASE_URL=/api`
   - Set `BACKEND_ORIGIN=https://<your-render-service>.onrender.com` (used by `frontend/api/[...path].ts` so all `/api/*` calls stay same-origin, preserving `HttpOnly; SameSite=Lax; Secure` cookies and setting `Cache-Control: no-store`).
10. **Deploy Frontend**: Trigger deployment in Vercel.

## 3. Post-Deploy Staging Verification
11. **Test HTTPS Session Cookies**: Open `https://<your-vercel-domain>.vercel.app/dashboard` in DevTools -> Network:
    - Confirm `POST /api/session` returns `201`/`200` with `Set-Cookie: nyayabima_session=...; HttpOnly; Path=/; SameSite=Lax; Secure`.
    - Confirm `GET /api/cases` returns `200` without `401`.
12. **Run Hosted E2E Checks**: Upload a synthetic English/Hindi/Telugu scanned PDF and digital PDF, grant AI consent, run Groq analysis, verify citations, test AI chat, export ReportLab appeal PDF, and click `Delete My Case` / `Delete All My Data`.

## 4. Scheduled Retention Cleanup (Free Options)
- **Built-in (Free)**: Startup cleanup + 6-hour background asyncio loop runs automatically while Render is awake (`pg_try_advisory_xact_lock(948272)` prevents concurrent worker collisions).
- **External Free Cron (Recommended if Render spins down)**: Render Cron Jobs are paid. Use a free GitHub Actions scheduled workflow (`curl -X POST -H "X-Cleanup-Token: $CLEANUP_CRON_TOKEN" https://<render-host>/api/internal/cleanup`) once daily.

## 5. Rollback Strategy
- **Frontend**: Instant rollback to previous deployment in Vercel Deployments tab.
- **Backend**: Redeploy previous commit/image in Render Dashboard.
- **Database**: Migrations `001` and `002` are additive; restore from Supabase snapshot if needed.
