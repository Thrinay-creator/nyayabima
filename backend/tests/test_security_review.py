from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import uuid

from fastapi.testclient import TestClient
import pytest

from app.config import Settings, settings
from app.database import SessionLocal
from app.main import app
from app.models import AnonymousSession
from app.security import resolve_client_ip
from app.services.retention import cleanup_expired_sessions
from app.services.storage import get_storage_stats
from tests.conftest import make_sample_pdf


def _fake_req(peer_ip: str, xff: str | None = None):
    headers = {"x-forwarded-for": xff} if xff else {}
    return SimpleNamespace(client=SimpleNamespace(host=peer_ip), headers=headers)


def test_proxy_trust_prevents_xff_spoofing_and_parses_right_to_left(monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_IPS", "10.0.0.0/8,127.0.0.1")

    # Direct untrusted client spoofing X-Forwarded-For -> ignored
    assert resolve_client_ip(_fake_req("203.0.113.50", "1.2.3.4")) == "203.0.113.50"

    # Trusted proxy with spoofed leftmost IP + real client IP -> returns real client IP
    assert resolve_client_ip(_fake_req("10.0.1.5", "1.1.1.1, 198.51.100.22, 10.0.2.9")) == "198.51.100.22"

    # Trusted proxy with absent X-Forwarded-For -> returns peer IP
    assert resolve_client_ip(_fake_req("10.0.1.5", None)) == "10.0.1.5"

    # Wildcard rejected in hosted environments
    with pytest.raises(ValueError, match="TRUSTED_PROXY_IPS"):
        Settings(
            ENVIRONMENT="staging",
            JWT_SECRET="s" * 40,
            COOKIE_SECURE=True,
            FRONTEND_ORIGINS="https://nyayabima-staging.vercel.app",
            TRUSTED_PROXY_IPS="*",
        ).validate_security_config()


def test_retention_concurrent_cleanup_and_failure_retry(monkeypatch):
    with TestClient(app) as c_exp:
        s_exp = c_exp.post("/api/session").json()["session_id"]

    db = SessionLocal()
    try:
        row = db.query(AnonymousSession).filter(AnonymousSession.session_id == uuid.UUID(s_exp)).first()
        row.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
        db.commit()
    finally:
        db.close()

    # Simulated failure -> returns 0 cleanly without crashing
    def _boom():
        db_bad = SessionLocal()
        monkeypatch.setattr(db_bad, "query", lambda *_: (_ for _ in ()).throw(RuntimeError("db blip")))
        assert cleanup_expired_sessions(db_bad) == 0
        db_bad.close()

    _boom()

    # Concurrent cleanup calls -> idempotent, total cleaned == 1
    def _run_cleanup():
        with SessionLocal() as s:
            return cleanup_expired_sessions(s)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: _run_cleanup(), range(2)))
    assert sum(results) == 1


def test_storage_capacity_release_after_deletion(monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "postgres_bytea")
    monkeypatch.setattr(settings, "MAX_TOTAL_STORAGE_MB", 5)

    with TestClient(app) as client:
        assert client.post("/api/session").status_code == 201
        case_id = client.post("/api/cases", json={"title": "Cap Release", "insurance_type": "health"}).json()["case_id"]
        pdf_bytes = make_sample_pdf(["POLICY", "4.2 Emergency hospitalization covered."])

        up = client.post(
            "/api/documents/upload",
            data={"case_id": case_id, "document_type": "policy"},
            files={"file": ("cap.pdf", pdf_bytes, "application/pdf")},
        )
        assert up.status_code == 201

        with SessionLocal() as db:
            before = get_storage_stats(db)["total_bytes"]
            assert before >= len(pdf_bytes)

        assert client.delete(f"/api/cases/{case_id}").status_code == 204

        with SessionLocal() as db:
            after = get_storage_stats(db)["total_bytes"]
            assert after < before
