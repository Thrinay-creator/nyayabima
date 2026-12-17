from datetime import datetime, timezone
import logging
import threading

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import AnonymousSession, Document, User
from app.services.storage import delete_private_pdf

logger = logging.getLogger(__name__)
_local_cleanup_lock = threading.Lock()


def cleanup_expired_sessions(db: Session) -> int:
    """Idempotently delete expired anonymous sessions and cascade-remove all owned records & PDFs."""
    is_pg = bool(db.bind and db.bind.dialect.name == "postgresql")
    if not is_pg and not _local_cleanup_lock.acquire(blocking=False):
        return 0
    try:
        if is_pg:
            locked = db.execute(text("SELECT pg_try_advisory_xact_lock(948272)")).scalar()
            if not locked:
                logger.info("Expired-session cleanup skipped: another worker holds the lock.")
                return 0

        now = datetime.now(timezone.utc)
        expired = db.query(AnonymousSession).filter(AnonymousSession.expires_at < now).all()
        if not expired:
            return 0

        owner_ids = [s.owner_id for s in expired]
        docs = db.query(Document).filter(Document.user_id.in_(owner_ids)).all()
        for doc in docs:
            delete_private_pdf(doc.storage_backend, doc.file_path)

        users = db.query(User).filter(User.user_id.in_(owner_ids)).all()
        for user in users:
            db.delete(user)
        db.commit()
        logger.info("Cleaned up %d expired anonymous session(s).", len(users))
        return len(users)
    except Exception as exc:
        db.rollback()
        logger.warning("Expired-session cleanup failed (%s).", type(exc).__name__)
        return 0
    finally:
        if not is_pg and _local_cleanup_lock.locked():
            try:
                _local_cleanup_lock.release()
            except RuntimeError:
                pass


if __name__ == "__main__":
    with SessionLocal() as session:
        count = cleanup_expired_sessions(session)
        print(f"Cleaned up {count} expired session(s).")
