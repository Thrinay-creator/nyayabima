from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import ipaddress
import secrets
import time
from uuid import UUID

from fastapi import Depends, HTTPException, Request, Response, status
import jwt
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db, set_rls_user
from app.models import AnonymousSession

_rate_buckets: dict[str, list[float]] = defaultdict(list)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def generate_token_jti() -> str:
    return secrets.token_urlsafe(24)


def create_session_token(session_id: UUID, jti: str, expires_at: datetime) -> str:
    """Create a signed, tamper-resistant JWT for an anonymous session."""
    now = utcnow()
    payload = {
        "sid": str(session_id),
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_session_token(token: str) -> dict:
    """Decode and validate a signed anonymous session JWT."""
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Anonymous session expired.")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session token.")


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
        max_age=settings.SESSION_TTL_DAYS * 86400,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=settings.SESSION_COOKIE_NAME, path="/", httponly=True, samesite="lax", secure=settings.COOKIE_SECURE)


def verify_csrf_origin(request: Request) -> None:
    """Enforce origin allowlist on cookie-authenticated state-changing requests."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    origin = request.headers.get("origin")
    if origin:
        if origin not in settings.cors_origins_list:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-origin state-changing request rejected by CSRF policy.",
            )


def get_current_session(
    request: Request,
    db: Session = Depends(get_db),
) -> AnonymousSession:
    """Validate the signed HttpOnly anonymous session cookie and bind PostgreSQL RLS context."""
    token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing anonymous session. Initialize a session via POST /api/session.",
        )

    payload = decode_session_token(token)
    try:
        session_id = UUID(payload["sid"])
        jti = str(payload["jti"])
    except (KeyError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed session token.")

    session_row = db.query(AnonymousSession).filter(AnonymousSession.session_id == session_id).first()
    if not session_row:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Anonymous session not found.")

    if session_row.token_jti != jti:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session token has been rotated or revoked.")

    exp = session_row.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp <= utcnow():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Anonymous session has expired.")

    session_row.last_seen_at = utcnow()
    set_rls_user(db, session_row.owner_id)
    return session_row


def check_ai_quota_and_increment(session_row: AnonymousSession, db: Session) -> None:
    """Enforce per-session AI request cap to protect free-tier provider quotas."""
    if session_row.ai_requests_used >= settings.MAX_AI_REQUESTS_PER_SESSION:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Session AI request limit reached ({settings.MAX_AI_REQUESTS_PER_SESSION} requests per session). "
                "Start a new session or delete old cases if needed."
            ),
        )
    session_row.ai_requests_used += 1
    db.flush()


def _is_trusted_proxy(ip_str: str, trusted_entries: list[str]) -> bool:
    if not trusted_entries:
        return False
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    for entry in trusted_entries:
        try:
            if "/" in entry:
                if ip_obj in ipaddress.ip_network(entry, strict=False):
                    return True
            elif ip_obj == ipaddress.ip_address(entry):
                return True
        except ValueError:
            continue
    return False


def resolve_client_ip(request: Request) -> str:
    """Resolve client IP safely: ignore X-Forwarded-For unless peer is a trusted proxy, and walk right-to-left."""
    peer_ip = request.client.host if request.client else "unknown"
    trusted_entries = [e.strip() for e in settings.TRUSTED_PROXY_IPS.split(",") if e.strip() and e.strip() != "*"]
    if not _is_trusted_proxy(peer_ip, trusted_entries):
        return peer_ip

    xff = request.headers.get("x-forwarded-for")
    if not xff:
        return peer_ip

    parts = [p.strip() for p in xff.split(",") if p.strip()]
    for candidate in reversed(parts):
        if not _is_trusted_proxy(candidate, trusted_entries):
            return candidate
    return parts[-1] if parts else peer_ip


def rate_limit_dependency(request: Request) -> None:
    """Privacy-conscious per-IP (hashed) and per-session sliding-window rate limiter."""
    raw_ip = resolve_client_ip(request)
    ip_hash = hashlib.sha256(raw_ip.encode("utf-8")).hexdigest()[:16]
    cookie_present = bool(request.cookies.get(settings.SESSION_COOKIE_NAME))
    bucket_key = f"ip:{ip_hash}:{'s' if cookie_present else 'anon'}"

    now = time.monotonic()
    window_start = now - 60.0
    timestamps = [t for t in _rate_buckets[bucket_key] if t > window_start]
    if len(timestamps) >= settings.RATE_LIMIT_PER_MINUTE:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please wait a moment before retrying.",
        )
    timestamps.append(now)
    _rate_buckets[bucket_key] = timestamps
