from datetime import datetime, timedelta, timezone
import uuid

from fastapi.testclient import TestClient
import jwt
import pytest

from app.config import settings
from app.database import SessionLocal, get_db, set_rls_user
from app.main import app
from app.models import AnonymousSession, ClaimCase
from app.services.analyzer import INSURANCE_CATEGORY_RULES
from app.services.rag import hybrid_retrieve
from app.services.retention import cleanup_expired_sessions
from tests.conftest import make_sample_pdf


def test_missing_forged_and_expired_session_tokens(client):
    assert client.get("/api/cases").status_code == 401

    client.cookies.set(settings.SESSION_COOKIE_NAME, "forged-token")
    assert client.get("/api/cases").status_code == 401

    expired_payload = {
        "sid": str(uuid.uuid4()),
        "jti": "fake-jti",
        "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
        "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
    }
    expired_token = jwt.encode(expired_payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    client.cookies.set(settings.SESSION_COOKIE_NAME, expired_token)
    resp = client.get("/api/cases")
    assert resp.status_code == 401
    assert "expired" in resp.json()["detail"].lower()


def test_rls_context_cleared_on_session_close():
    gen = get_db()
    db = next(gen)
    uid = uuid.uuid4()
    set_rls_user(db, uid)
    assert db.info.get("rls_user_id") == str(uid)
    try:
        next(gen)
    except StopIteration:
        pass
    assert "rls_user_id" not in db.info


def test_expired_session_cleanup_preserves_active_sessions():
    with TestClient(app) as c_exp, TestClient(app) as c_act:
        s_exp = c_exp.post("/api/session").json()["session_id"]
        s_act = c_act.post("/api/session").json()["session_id"]

        c_exp.post("/api/cases", json={"title": "Expired Case", "insurance_type": "health"})
        c_act.post("/api/cases", json={"title": "Active Case", "insurance_type": "health"})

        db = SessionLocal()
        try:
            row = db.query(AnonymousSession).filter(AnonymousSession.session_id == uuid.UUID(s_exp)).first()
            row.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
            db.commit()

            deleted = cleanup_expired_sessions(db)
            assert deleted >= 1
            assert db.query(AnonymousSession).filter(AnonymousSession.session_id == uuid.UUID(s_exp)).first() is None
            assert db.query(AnonymousSession).filter(AnonymousSession.session_id == uuid.UUID(s_act)).first() is not None
            assert db.query(ClaimCase).filter(ClaimCase.title == "Expired Case").first() is None
            assert db.query(ClaimCase).filter(ClaimCase.title == "Active Case").first() is not None
        finally:
            db.close()


def test_full_upload_hybrid_rag_retrieval_and_isolation():
    with TestClient(app) as c1, TestClient(app) as c2:
        sid1 = uuid.UUID(c1.post("/api/session").json()["session_id"])
        assert c2.post("/api/session").status_code == 201

        case1_id = c1.post(
            "/api/cases",
            json={"title": "Acute Appendicitis Claim", "insurance_type": "health", "insurer_name": "Star Health"},
        ).json()["case_id"]
        case2_id = c2.post(
            "/api/cases",
            json={"title": "Other Visitor Motor Claim", "insurance_type": "motor"},
        ).json()["case_id"]

        policy_pdf = make_sample_pdf([
            "HEALTH INSURANCE POLICY WORDING",
            "Policy No: SH-2026-8811",
            "SECTION 4 EXCLUSIONS AND WAITING PERIODS",
            "4.1 Pre-Existing Diseases carry a 36 month waiting period from policy inception.",
            "4.2 Emergency hospitalization due to sudden acute illness is covered from Day 1.",
        ])
        rej_pdf = make_sample_pdf([
            "CLAIM REPUDIATION LETTER",
            "Claim No: CLM-2026-9900",
            "Reason for Rejection: Claim repudiated under Clause 4.1 pre-existing disease waiting period.",
        ])
        support_pdf = make_sample_pdf([
            "HOSPITAL DISCHARGE SUMMARY",
            "Patient admitted in emergency for acute appendicitis surgery; no prior history.",
        ])

        up1 = c1.post(
            "/api/documents/upload",
            data={"case_id": case1_id, "document_type": "policy"},
            files={"file": ("policy.pdf", policy_pdf, "application/pdf")},
        )
        assert up1.status_code == 201, up1.text
        doc1_id = up1.json()["document_id"]

        assert c1.post(
            "/api/documents/upload",
            data={"case_id": case1_id, "document_type": "rejection_letter"},
            files={"file": ("rejection.pdf", rej_pdf, "application/pdf")},
        ).status_code == 201

        assert c1.post(
            "/api/documents/upload",
            data={"case_id": case1_id, "document_type": "supporting_doc"},
            files={"file": ("discharge.pdf", support_pdf, "application/pdf")},
        ).status_code == 201

        # Visitor 2 cannot view Visitor 1's private PDF or chunks
        assert c2.get(f"/api/documents/{doc1_id}/view").status_code == 404
        assert c2.get(f"/api/documents/{doc1_id}/chunks").status_code == 404

        pdf_view = c1.get(f"/api/documents/{doc1_id}/view")
        assert pdf_view.status_code == 200
        assert pdf_view.content.startswith(b"%PDF-")

        db = SessionLocal()
        try:
            owner1 = db.query(AnonymousSession).filter(AnonymousSession.session_id == sid1).first().owner_id
            hits = hybrid_retrieve(
                db,
                user_id=owner1,
                case_id=uuid.UUID(case1_id),
                query="Emergency hospitalization acute illness covered Day 1",
                top_k=3,
            )
            assert len(hits) >= 1
            assert any("Emergency hospitalization" in h.extracted_text for h in hits)

            leak_hits = hybrid_retrieve(
                db,
                user_id=owner1,
                case_id=uuid.UUID(case2_id),
                query="Emergency hospitalization",
                top_k=3,
            )
            assert leak_hits == []
        finally:
            db.close()

        assert c1.delete(f"/api/cases/{case1_id}").status_code == 204
        assert c1.get(f"/api/documents/{doc1_id}/status").status_code == 404


def test_edge_cases_corrupted_pdf_missing_docs_consent_and_ai_unavailable():
    with TestClient(app) as client:
        assert client.post("/api/session").status_code == 201
        case_id = client.post("/api/cases", json={"title": "Edge Case", "insurance_type": "motor"}).json()["case_id"]

        assert client.post(f"/api/cases/{case_id}/analyze").status_code == 403

        assert client.post(
            f"/api/cases/{case_id}/consent",
            json={"consent_granted": True, "allowed_providers": ["gemini", "groq"]},
        ).status_code == 200

        assert client.post(f"/api/cases/{case_id}/analyze").status_code == 400

        bad_pdf = client.post(
            "/api/documents/upload",
            data={"case_id": case_id},
            files={"file": ("corrupt.pdf", b"%PDF-1.4\ncorrupted-garbage-bytes", "application/pdf")},
        )
        assert bad_pdf.status_code == 422

        valid_pdf = make_sample_pdf(["Motor Policy IDV 500000", "Reason for Rejection: Late intimation."])
        assert client.post(
            "/api/documents/upload",
            data={"case_id": case_id, "document_type": "policy"},
            files={"file": ("motor.pdf", valid_pdf, "application/pdf")},
        ).status_code == 201

        analyze_resp = client.post(f"/api/cases/{case_id}/analyze")
        assert analyze_resp.status_code in (201, 502, 503)


def test_insurance_category_rules_present():
    for cat in ("health", "motor", "life", "term", "travel", "property"):
        assert cat in INSURANCE_CATEGORY_RULES
        assert len(INSURANCE_CATEGORY_RULES[cat]) > 20
