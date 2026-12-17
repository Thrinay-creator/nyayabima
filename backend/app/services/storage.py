import logging
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, text

from app.config import settings

logger = logging.getLogger(__name__)


def validate_pdf_upload(raw_bytes: bytes, filename: str) -> None:
    """Validate uploaded PDF size, extension, and magic header."""
    if not raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if len(raw_bytes) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds the {settings.MAX_UPLOAD_SIZE_MB} MB size limit.",
        )
    lower_name = (filename or "").lower()
    if not lower_name.endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF files (.pdf) are supported.",
        )
    if not raw_bytes[:5].startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid PDF file: missing %PDF- header.",
        )


def enforce_global_storage_quota(db, incoming_bytes: int) -> None:
    """Enforce global BYTEA database capacity with a PostgreSQL advisory lock against concurrent uploads."""
    from app.models import Document

    if db.bind and db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(948271)"))

    total_bytes = int(
        db.query(func.coalesce(func.sum(Document.file_size_bytes), 0))
        .filter(Document.processing_status != "failed")
        .scalar()
        or 0
    )
    limit_bytes = settings.max_total_storage_bytes
    projected = total_bytes + incoming_bytes

    if projected > limit_bytes:
        raise HTTPException(
            status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
            detail=(
                f"Staging database storage quota reached ({settings.MAX_TOTAL_STORAGE_MB} MB limit). "
                "Please delete unused cases to free space."
            ),
        )

    usage_pct = (projected / limit_bytes) * 100.0 if limit_bytes > 0 else 0.0
    if usage_pct >= settings.STORAGE_WARNING_THRESHOLD_PCT:
        logger.warning(
            "Global document storage usage at %.1f%% (%d / %d bytes).",
            usage_pct,
            projected,
            limit_bytes,
        )


def save_private_pdf(
    user_id: UUID,
    case_id: UUID,
    document_id: UUID,
    raw_bytes: bytes,
) -> tuple[str, str | None, bytes | None]:
    """Store PDF in private backend disk or PostgreSQL BYTEA; never in public folders."""
    backend = settings.STORAGE_BACKEND.lower()
    if backend == "postgres_bytea":
        return "postgres_bytea", None, raw_bytes

    base_dir = settings.PRIVATE_STORAGE_DIR.resolve()
    target_dir = (base_dir / str(user_id) / str(case_id)).resolve()
    if not str(target_dir).startswith(str(base_dir)):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid storage path.")
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / f"{document_id}.pdf"
    target_file.write_bytes(raw_bytes)
    return "local", str(target_file), None


def load_private_pdf_bytes(storage_backend: str, file_path: str | None, file_bytes: bytes | None) -> bytes:
    """Read private PDF bytes from disk or BYTEA."""
    if storage_backend == "postgres_bytea":
        if not file_bytes:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document bytes not found.")
        return file_bytes
    if not file_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document file path missing.")
    path = Path(file_path)
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored document file not found.")
    return path.read_bytes()


def delete_private_pdf(storage_backend: str, file_path: str | None) -> None:
    """Remove private PDF file from disk if local storage is used."""
    if storage_backend == "local" and file_path:
        path = Path(file_path)
        if path.exists() and path.is_file():
            path.unlink()


def get_storage_stats(db) -> dict:
    """Return aggregate document count and stored bytes for DB quota monitoring (no PII)."""
    from app.models import Document

    row = (
        db.query(func.count(Document.document_id), func.coalesce(func.sum(Document.file_size_bytes), 0))
        .filter(Document.processing_status != "failed")
        .first()
    )
    total_docs = int(row[0] or 0)
    total_bytes = int(row[1] or 0)
    max_mb = settings.MAX_TOTAL_STORAGE_MB
    total_mb = round(total_bytes / (1024 * 1024), 3)
    usage_pct = round((total_bytes / settings.max_total_storage_bytes) * 100.0, 2) if max_mb > 0 else 0.0
    return {
        "total_documents": total_docs,
        "total_bytes": total_bytes,
        "total_mb": total_mb,
        "max_mb": max_mb,
        "usage_pct": usage_pct,
        "warning_threshold_reached": usage_pct >= settings.STORAGE_WARNING_THRESHOLD_PCT,
    }
