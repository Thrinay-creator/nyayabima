from datetime import timedelta
import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import AnonymousSession, Document, User
from app.schemas import SessionInfoOut
from app.security import (
    clear_session_cookie,
    create_session_token,
    decode_session_token,
    generate_token_jti,
    get_current_session,
    set_session_cookie,
    utcnow,
)
from app.services.storage import delete_private_pdf

router = APIRouter(prefix="/api/session", tags=["session"])


def _to_session_info(s: AnonymousSession) -> SessionInfoOut:
    return SessionInfoOut(
        session_id=s.session_id,
        expires_at=s.expires_at,
        retention_days=settings.SESSION_TTL_DAYS,
        ai_requests_used=s.ai_requests_used,
        max_ai_requests=settings.MAX_AI_REQUESTS_PER_SESSION,
        max_cases=settings.MAX_CASES_PER_SESSION,
        max_docs_per_case=settings.MAX_DOCS_PER_CASE,
        max_upload_mb=settings.MAX_UPLOAD_SIZE_MB,
    )


@router.post("", response_model=SessionInfoOut, status_code=status.HTTP_201_CREATED)
def init_anonymous_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Return the active verified anonymous session or issue a new server-generated session."""
    existing_cookie = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if existing_cookie:
        try:
            payload = decode_session_token(existing_cookie)
            sid = uuid.UUID(payload["sid"])
            jti = str(payload["jti"])
            row = db.query(AnonymousSession).filter(AnonymousSession.session_id == sid).first()
            if row and row.token_jti == jti:
                exp = row.expires_at
                if exp.tzinfo is None:
                    from datetime import timezone
                    exp = exp.replace(tzinfo=timezone.utc)
                if exp > utcnow():
                    row.last_seen_at = utcnow()
                    db.commit()
                    response.status_code = status.HTTP_200_OK
                    return _to_session_info(row)
        except Exception:
            pass

    owner_id = uuid.uuid4()
    session_id = uuid.uuid4()
    jti = generate_token_jti()
    expires_at = utcnow() + timedelta(days=settings.SESSION_TTL_DAYS)

    user = User(
        user_id=owner_id,
        name="Anonymous Visitor",
        email=f"anon-{owner_id.hex}@session.nyayabima.local",
        password_hash="anonymous-session-no-password",
        preferred_language="en",
        is_guest=True,
    )
    sess = AnonymousSession(
        session_id=session_id,
        owner_id=owner_id,
        token_jti=jti,
        expires_at=expires_at,
    )
    db.add(user)
    db.add(sess)
    db.commit()
    db.refresh(sess)

    token = create_session_token(session_id, jti, expires_at)
    set_session_cookie(response, token)
    return _to_session_info(sess)


@router.get("", response_model=SessionInfoOut)
def get_session_info(session: AnonymousSession = Depends(get_current_session)):
    return _to_session_info(session)


@router.post("/refresh", response_model=SessionInfoOut)
def refresh_session(
    response: Response,
    session: AnonymousSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    """Rotate token_jti and extend expiry to prevent session fixation."""
    new_jti = generate_token_jti()
    new_exp = utcnow() + timedelta(days=settings.SESSION_TTL_DAYS)
    session.token_jti = new_jti
    session.expires_at = new_exp
    session.last_seen_at = utcnow()
    db.commit()
    db.refresh(session)

    token = create_session_token(session.session_id, new_jti, new_exp)
    set_session_cookie(response, token)
    return _to_session_info(session)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_session_and_data(
    response: Response,
    session: AnonymousSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    """Delete the current anonymous session and cascade-remove all its cases and documents."""
    docs = db.query(Document).filter(Document.user_id == session.owner_id).all()
    for doc in docs:
        delete_private_pdf(doc.storage_backend, doc.file_path)

    user = db.query(User).filter(User.user_id == session.owner_id).first()
    if user:
        db.delete(user)
        db.commit()
    clear_session_cookie(response)
    return None
