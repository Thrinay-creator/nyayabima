from pathlib import Path
import uuid

from dotenv import dotenv_values
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.database import _normalize_database_url, get_db
from app.main import app
from app.models import AnonymousSession
from app.services.rag import hybrid_retrieve
from tests.conftest import make_sample_pdf

_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
_LIVE_DB_URL = (dotenv_values(_ENV_FILE).get("DATABASE_URL") or "") if _ENV_FILE.exists() else ""
_IS_POSTGRES = _LIVE_DB_URL.startswith("postgresql")


@pytest.mark.skipif(not _IS_POSTGRES, reason="Live Supabase PostgreSQL DATABASE_URL not configured in .env.")
def test_live_supabase_schema_extensions_indexes_and_rls():
    url = _normalize_database_url(_LIVE_DB_URL)
    pg_engine = create_engine(url, pool_pre_ping=True)
    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)

    with pg_engine.connect() as conn:
        assert conn.execute(text("SELECT 1")).scalar() == 1

        exts = {r[0] for r in conn.execute(text("SELECT extname FROM pg_extension")).fetchall()}
        assert "vector" in exts
        assert "pgcrypto" in exts

        tables = {
            r[0]
            for r in conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            ).fetchall()
        }
        expected_tables = {
            "users",
            "anonymous_sessions",
            "claim_cases",
            "documents",
            "document_chunks",
            "analyses",
            "citations",
            "appeals",
            "chat_messages",
        }
        assert expected_tables.issubset(tables)

        indexes = {
            r[0]
            for r in conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
            ).fetchall()
        }
        assert "idx_document_chunks_tsv" in indexes
        assert "idx_document_chunks_embedding" in indexes

        policies = {
            r[0]
            for r in conn.execute(
                text("SELECT policyname FROM pg_policies WHERE schemaname = 'public'")
            ).fetchall()
        }
        assert "anonymous_sessions_owner_policy" in policies
        assert "claim_cases_owner_policy" in policies
        assert "documents_owner_policy" in policies
        assert "document_chunks_owner_policy" in policies

    db = PgSession()
    uid1 = uuid.uuid4()
    uid2 = uuid.uuid4()
    cid = uuid.uuid4()
    try:
        db.execute(
            text("INSERT INTO users (user_id, name, email, password_hash) VALUES (:uid, 'RLS1', :em, 'x')"),
            {"uid": str(uid1), "em": f"rls1-{uid1.hex[:8]}@example.com"},
        )
        db.execute(
            text("INSERT INTO claim_cases (case_id, user_id, title) VALUES (:cid, :uid, 'RLS Test Case')"),
            {"cid": str(cid), "uid": str(uid1)},
        )
        db.commit()

        db.execute(text("SELECT set_config('app.current_user_id', :uid, true)"), {"uid": str(uid1)})
        db.execute(text("SET LOCAL ROLE authenticated"))
        rows_u1 = db.execute(text("SELECT case_id FROM claim_cases WHERE case_id = :cid"), {"cid": str(cid)}).fetchall()
        assert len(rows_u1) == 1
        db.rollback()

        db.execute(text("SELECT set_config('app.current_user_id', :uid, true)"), {"uid": str(uid2)})
        db.execute(text("SET LOCAL ROLE authenticated"))
        rows_u2 = db.execute(text("SELECT case_id FROM claim_cases WHERE case_id = :cid"), {"cid": str(cid)}).fetchall()
        assert len(rows_u2) == 0
        db.rollback()
    finally:
        db.execute(text("DELETE FROM users WHERE user_id = :uid"), {"uid": str(uid1)})
        db.commit()
        db.close()
        pg_engine.dispose()


@pytest.mark.skipif(
    not (_IS_POSTGRES and settings.GROQ_API_KEY),
    reason="Requires live Supabase PostgreSQL DATABASE_URL and GROQ_API_KEY.",
)
def test_live_supabase_and_groq_anonymous_workflow():
    """Complete public anonymous workflow against live Supabase PostgreSQL (pgvector + FTS + RLS) and Groq."""
    url = _normalize_database_url(_LIVE_DB_URL)
    pg_engine = create_engine(url, pool_pre_ping=True)
    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)

    def override_get_db():
        db = PgSession()
        try:
            yield db
        finally:
            db.info.pop("rls_user_id", None)
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    created_sids: list[uuid.UUID] = []
    try:
        with TestClient(app) as c1, TestClient(app) as c2:
            s1 = c1.post("/api/session")
            assert s1.status_code == 201, s1.text
            sid1 = uuid.UUID(s1.json()["session_id"])
            created_sids.append(sid1)

            s2 = c2.post("/api/session")
            assert s2.status_code == 201
            created_sids.append(uuid.UUID(s2.json()["session_id"]))

            case_resp = c1.post(
                "/api/cases",
                json={"title": "Supabase Anonymous Health Claim", "insurance_type": "health", "insurer_name": "Star Health"},
            )
            assert case_resp.status_code == 201
            case_id = case_resp.json()["case_id"]

            policy_pdf = make_sample_pdf([
                "HEALTH INSURANCE POLICY WORDING",
                "Policy No: SB-ANON-7788",
                "SECTION 4 EXCLUSIONS",
                "4.1 Pre-Existing Diseases carry a 36 month waiting period.",
                "4.2 Emergency hospitalization due to sudden acute appendicitis is covered from Day 1.",
            ])
            rej_pdf = make_sample_pdf([
                "CLAIM REPUDIATION LETTER",
                "Claim No: SB-ANON-9900",
                "Reason for Rejection: Claim repudiated under Clause 4.1 Pre-Existing Disease.",
            ])

            for dtype, fname, raw in (("policy", "policy.pdf", policy_pdf), ("rejection_letter", "rej.pdf", rej_pdf)):
                up = c1.post(
                    "/api/documents/upload",
                    data={"case_id": case_id, "document_type": dtype},
                    files={"file": (fname, raw, "application/pdf")},
                )
                assert up.status_code == 201, up.text

            db = PgSession()
            try:
                owner1 = db.query(AnonymousSession).filter(AnonymousSession.session_id == sid1).first().owner_id
                hits = hybrid_retrieve(
                    db,
                    user_id=owner1,
                    case_id=uuid.UUID(case_id),
                    query="Emergency hospitalization acute appendicitis covered Day 1",
                    top_k=3,
                )
                assert len(hits) >= 1
                assert any("Emergency hospitalization" in h.extracted_text for h in hits)
            finally:
                db.close()

            assert c1.post(
                f"/api/cases/{case_id}/consent",
                json={"consent_granted": True, "allowed_providers": ["groq"]},
            ).status_code == 200

            an = c1.post(f"/api/cases/{case_id}/analyze")
            assert an.status_code == 201, an.text
            analysis_id = an.json()["analysis_id"]
            assert an.json()["provider_used"] == "groq"

            chat_r = c1.post(
                f"/api/analysis/{analysis_id}/chat",
                json={"question": "Does Clause 4.2 cover emergency appendicitis?"},
            )
            assert chat_r.status_code == 201, chat_r.text

            ap_r = c1.post(f"/api/analysis/{analysis_id}/appeal")
            assert ap_r.status_code == 201, ap_r.text
            appeal_id = ap_r.json()["appeal_id"]

            pdf_r = c1.get(f"/api/appeals/{appeal_id}/download")
            assert pdf_r.status_code == 200
            assert pdf_r.content.startswith(b"%PDF-")

            assert c1.get(f"/api/cases/{case_id}/checklist").status_code == 200
            # Visitor 2 cannot access Visitor 1's case
            assert c2.get(f"/api/cases/{case_id}").status_code == 404
            # Delete session & cascade
            assert c1.delete("/api/session").status_code == 204
            assert c1.get("/api/cases").status_code == 401
    finally:
        app.dependency_overrides.pop(get_db, None)
        with pg_engine.begin() as conn:
            for sid in created_sids:
                conn.execute(
                    text("DELETE FROM users WHERE user_id IN (SELECT owner_id FROM anonymous_sessions WHERE session_id = :sid)"),
                    {"sid": str(sid)},
                )
        pg_engine.dispose()
