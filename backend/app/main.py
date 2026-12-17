import asyncio
from contextlib import asynccontextmanager
import logging
import secrets

from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.routers import analysis, appeals, cases, chat, documents, session
from app.security import rate_limit_dependency, verify_csrf_origin
from app.services.ai import ai_manager
from app.services.embeddings import prewarm_models
from app.services.pdf_processor import check_ocr_health
from app.services.retention import cleanup_expired_sessions
from app.services.storage import get_storage_stats

logger = logging.getLogger(__name__)


async def _periodic_cleanup_loop():
    while True:
        await asyncio.sleep(6 * 3600)
        try:
            with SessionLocal() as db:
                cleanup_expired_sessions(db)
        except Exception as exc:
            logger.warning("Periodic cleanup error (%s).", type(exc).__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.validate_security_config()
    settings.PRIVATE_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    for warn in settings.validate_ai_config():
        logger.warning(warn)
    if settings.DATABASE_URL.startswith("sqlite"):
        Base.metadata.create_all(bind=engine)
    try:
        db = SessionLocal()
        try:
            cleanup_expired_sessions(db)
        finally:
            db.close()
    except Exception as exc:
        logger.warning("Startup expired-session cleanup skipped: %s", exc)
    prewarm_models(background=True)
    cleanup_task = asyncio.create_task(_periodic_cleanup_loop())
    try:
        yield
    finally:
        cleanup_task.cancel()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    docs_url="/docs" if not settings.is_hosted_env else None,
    redoc_url="/redoc" if not settings.is_hosted_env else None,
    dependencies=[Depends(rate_limit_dependency), Depends(verify_csrf_origin)],
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Requested-With"],
)

app.include_router(session.router)
app.include_router(cases.router)
app.include_router(documents.router)
app.include_router(analysis.router)
app.include_router(appeals.router)
app.include_router(chat.router)


@app.post("/api/internal/cleanup")
def trigger_cleanup(x_cleanup_token: str | None = Header(default=None)):
    """Secret-protected internal endpoint for free external cron schedulers."""
    if not settings.CLEANUP_CRON_TOKEN:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    if not x_cleanup_token or not secrets.compare_digest(x_cleanup_token, settings.CLEANUP_CRON_TOKEN):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid cleanup token.")
    with SessionLocal() as db:
        deleted = cleanup_expired_sessions(db)
    return {"cleaned_sessions": deleted}


@app.get("/api/health")
def health_check():
    db_ok = False
    db_error = None
    storage_stats = {}
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
            db_ok = True
            storage_stats = get_storage_stats(db)
    except Exception as exc:
        db_error = str(exc)

    return {
        "status": "ok" if db_ok else "degraded",
        "environment": settings.ENVIRONMENT,
        "database": {"ok": db_ok, "error": db_error},
        "ai_providers": ai_manager.health_check(),
        "ocr": check_ocr_health(),
        "storage": {
            "backend": settings.STORAGE_BACKEND,
            **storage_stats,
        },
    }
