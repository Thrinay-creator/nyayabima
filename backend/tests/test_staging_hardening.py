import io
import uuid

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pymupdf
import pytest

from app.config import Settings, settings
from app.database import SessionLocal
from app.main import app
from app.models import Document
from app.services.pdf_processor import PDFProcessingError, check_ocr_health, extract_pdf_pages
from app.services.storage import get_storage_stats
from tests.conftest import make_sample_pdf


def test_staging_security_config_fails_fast():
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(ENVIRONMENT="staging", JWT_SECRET="", COOKIE_SECURE=True).validate_security_config()

    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(ENVIRONMENT="staging", JWT_SECRET="change-this-to-a-long-random-secret-at-least-32-chars", COOKIE_SECURE=True).validate_security_config()

    with pytest.raises(ValueError, match="COOKIE_SECURE"):
        Settings(ENVIRONMENT="staging", JWT_SECRET="s" * 40, COOKIE_SECURE=False).validate_security_config()

    with pytest.raises(ValueError, match="DEBUG"):
        Settings(ENVIRONMENT="production", JWT_SECRET="s" * 40, COOKIE_SECURE=True, DEBUG=True).validate_security_config()

    with pytest.raises(ValueError, match="Wildcard"):
        Settings(ENVIRONMENT="staging", JWT_SECRET="s" * 40, COOKIE_SECURE=True, FRONTEND_ORIGINS="*").validate_security_config()

    # Valid staging config passes
    Settings(
        ENVIRONMENT="staging",
        JWT_SECRET="s" * 40,
        COOKIE_SECURE=True,
        DEBUG=False,
        FRONTEND_ORIGINS="https://nyayabima-staging.vercel.app",
    ).validate_security_config()


def test_csrf_rejects_untrusted_origin():
    with TestClient(app) as client:
        resp = client.post("/api/session", headers={"Origin": "https://evil.example.com"})
        assert resp.status_code == 403
        assert "csrf" in resp.json()["detail"].lower()


def test_postgres_bytea_storage_upload_view_stats_and_delete(monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "postgres_bytea")
    with TestClient(app) as client:
        assert client.post("/api/session").status_code == 201
        case_id = client.post("/api/cases", json={"title": "BYTEA Test", "insurance_type": "health"}).json()["case_id"]
        pdf_bytes = make_sample_pdf(["POLICY WORDING", "4.2 Emergency hospitalization covered from Day 1."])

        up = client.post(
            "/api/documents/upload",
            data={"case_id": case_id, "document_type": "policy"},
            files={"file": ("bytea_policy.pdf", pdf_bytes, "application/pdf")},
        )
        assert up.status_code == 201, up.text
        doc_id = up.json()["document_id"]

        db = SessionLocal()
        try:
            doc = db.query(Document).filter(Document.document_id == uuid.UUID(doc_id)).first()
            assert doc.storage_backend == "postgres_bytea"
            assert doc.file_path is None
            assert doc.file_bytes == pdf_bytes
            stats = get_storage_stats(db)
            assert stats["total_documents"] >= 1
            assert stats["total_bytes"] >= len(pdf_bytes)
        finally:
            db.close()

        view = client.get(f"/api/documents/{doc_id}/view")
        assert view.status_code == 200
        assert view.content == pdf_bytes

        assert client.delete(f"/api/cases/{case_id}").status_code == 204
        assert client.get(f"/api/documents/{doc_id}/view").status_code == 404


def test_ocr_health_and_multipage_scanned_pdf_error_handling():
    ocr_status = check_ocr_health()
    assert "available" in ocr_status
    assert "configured_languages" in ocr_status

    # Create a 2-page scanned image-only PDF
    doc = pymupdf.open()
    for pno in (1, 2):
        img = Image.new("RGB", (600, 200), "white")
        draw = ImageDraw.Draw(img)
        draw.text((20, 40), f"SCANNED PAGE {pno} CLAUSE 4.2", fill="black")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        page = doc.new_page()
        page.insert_image(pymupdf.Rect(20, 20, 520, 180), stream=buf.getvalue())
    scanned_bytes = doc.tobytes()
    doc.close()

    if ocr_status["available"]:
        pages, used_ocr, _ = extract_pdf_pages(scanned_bytes)
        assert used_ocr is True
        assert len(pages) == 2
    else:
        with pytest.raises(PDFProcessingError, match="Tesseract OCR"):
            extract_pdf_pages(scanned_bytes)


def test_global_storage_quota_and_internal_cleanup_token(monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "postgres_bytea")
    monkeypatch.setattr(settings, "MAX_TOTAL_STORAGE_MB", 1)  # 1 MB cap for test
    monkeypatch.setattr(settings, "CLEANUP_CRON_TOKEN", "staging-cron-secret-12345")

    with TestClient(app) as client:
        assert client.post("/api/session").status_code == 201
        case_id = client.post("/api/cases", json={"title": "Quota Test", "insurance_type": "health"}).json()["case_id"]
        big_pdf = b"%PDF-1.4\n" + (b"0" * (1024 * 1024 + 512))  # > 1 MB
        resp = client.post(
            "/api/documents/upload",
            data={"case_id": case_id, "document_type": "policy"},
            files={"file": ("over_global.pdf", big_pdf, "application/pdf")},
        )
        assert resp.status_code == 507

        # Internal cleanup endpoint security
        assert client.post("/api/internal/cleanup").status_code == 403
        assert client.post("/api/internal/cleanup", headers={"X-Cleanup-Token": "wrong"}).status_code == 403
        ok = client.post("/api/internal/cleanup", headers={"X-Cleanup-Token": "staging-cron-secret-12345"})
        assert ok.status_code == 200
        assert "cleaned_sessions" in ok.json()

        assert client.delete("/api/session").status_code == 204
