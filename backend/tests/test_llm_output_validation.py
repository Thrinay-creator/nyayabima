import json
from types import SimpleNamespace
import uuid

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from app.database import SessionLocal
from app.main import app
from app.models import AnonymousSession, ClaimCase, Document, DocumentChunk
from app.services.ai.gemini_provider import GeminiProvider
from app.services.ai.groq_provider import GroqProvider
from app.services.ai.manager import AIProviderManager
from app.services.analyzer import LLMAnalysisOutput, run_claim_analysis
from app.services.chat_service import LLMChatOutput
from tests.conftest import make_sample_pdf


def _base_payload(**overrides) -> dict:
    data = {
        "rejection_reason": "Pre-existing disease exclusion cited.",
        "plain_language_summary": "The insurer cited Clause 4.1.",
        "supporting_evidence": [],
        "contradicting_evidence": [],
        "conditional_evidence": [],
        "neutral_evidence": [],
        "missing_information": ["Discharge summary"],
        "appeal_recommendations": ["Submit doctor certificate"],
        "uncertainty_notes": "",
    }
    data.update(overrides)
    return data


def test_uncertainty_notes_valid_and_normalized_variants():
    assert LLMAnalysisOutput.model_validate(_base_payload(uncertainty_notes="")).uncertainty_notes == ""
    assert LLMAnalysisOutput.model_validate(_base_payload(uncertainty_notes=[])).uncertainty_notes == ""
    assert (
        LLMAnalysisOutput.model_validate(_base_payload(uncertainty_notes=["Note A", "Note B"])).uncertainty_notes
        == "Note A\nNote B"
    )
    assert (
        LLMAnalysisOutput.model_validate(_base_payload(uncertainty_notes="Some uncertainty")).uncertainty_notes
        == "Some uncertainty"
    )
    assert LLMAnalysisOutput.model_validate(_base_payload(uncertainty_notes=None)).uncertainty_notes == ""

    # Chat output normalization
    assert LLMChatOutput.model_validate({"answer": "Covered.", "citations": [], "uncertainty": []}).uncertainty == ""
    assert (
        LLMChatOutput.model_validate({"answer": "Covered.", "citations": [], "uncertainty": ["Check date"]}).uncertainty
        == "Check date"
    )


def test_uncertainty_notes_rejects_dicts_and_nested_or_non_string_lists():
    with pytest.raises(ValidationError):
        LLMAnalysisOutput.model_validate(_base_payload(uncertainty_notes={"note": "unexpected dict"}))

    with pytest.raises(ValidationError):
        LLMAnalysisOutput.model_validate(_base_payload(uncertainty_notes=[["nested"]]))

    with pytest.raises(ValidationError):
        LLMAnalysisOutput.model_validate(_base_payload(uncertainty_notes=[123]))

    with pytest.raises(ValidationError):
        LLMAnalysisOutput.model_validate(_base_payload(uncertainty_notes=42))


def _seed_case_with_chunk() -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    db = SessionLocal()
    try:
        uid = uuid.uuid4()
        cid = uuid.uuid4()
        did = uuid.uuid4()
        from app.models import User

        db.add(User(user_id=uid, name="Val", email=f"val-{uid.hex[:8]}@example.com", password_hash="x"))
        db.add(
            ClaimCase(
                case_id=cid,
                user_id=uid,
                title="Validation Test",
                insurance_type="health",
                ai_consent_granted=True,
                ai_allowed_providers=["groq", "gemini"],
            )
        )
        db.add(
            Document(
                document_id=did,
                case_id=cid,
                user_id=uid,
                document_type="policy",
                storage_backend="local",
                file_size_bytes=100,
                original_filename="policy.pdf",
                processing_status="completed",
                page_count=1,
            )
        )
        db.add(
            DocumentChunk(
                document_id=did,
                case_id=cid,
                user_id=uid,
                page_number=1,
                clause_number="4.2",
                chunk_index=0,
                extracted_text="4.2 Emergency hospitalization due to acute appendicitis is covered from Day 1.",
            )
        )
        db.commit()
        return uid, cid, did
    finally:
        db.close()


def test_groq_and_gemini_empty_list_uncertainty_notes_succeed():
    uid, cid, did = _seed_case_with_chunk()
    raw_json = json.dumps(
        _base_payload(
            uncertainty_notes=[],
            supporting_evidence=[
                {
                    "title": "Emergency Coverage",
                    "explanation": "Acute appendicitis is covered from Day 1.",
                    "fact_vs_interpretation": "fact",
                    "document_id": str(did),
                    "document_type": "policy",
                    "page_number": 1,
                    "clause_number": "4.2",
                    "quote": "Emergency hospitalization due to acute appendicitis is covered from Day 1.",
                }
            ],
        )
    )

    # 1. Groq adapter returning uncertainty_notes: []
    fake_groq_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=raw_json))],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=10, total_tokens=20),
    )
    fake_groq_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **_: fake_groq_resp))
    )
    gq = GroqProvider(api_key="gsk-test", model="openai/gpt-oss-20b", client=fake_groq_client)
    mgr_gq = AIProviderManager(providers={"groq": gq}, primary_provider="groq", enable_fallback=False)

    # 2. Gemini adapter returning uncertainty_notes: []
    fake_gemini_resp = SimpleNamespace(
        text=raw_json,
        usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=10, total_token_count=20),
    )
    fake_gemini_client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **_: fake_gemini_resp))
    gm = GeminiProvider(api_key="AIza-test", model="gemini-2.5-flash", client=fake_gemini_client)
    mgr_gm = AIProviderManager(providers={"gemini": gm}, primary_provider="gemini", enable_fallback=False)

    with SessionLocal() as db:
        parsed_gq, cits_gq, prov_gq, _ = run_claim_analysis(
            db, uid, cid, allowed_providers={"groq"}, manager=mgr_gq
        )
        assert prov_gq == "groq"
        assert parsed_gq.uncertainty_notes == ""
        assert len(cits_gq) == 1 and cits_gq[0]["verified"] is True

        parsed_gm, cits_gm, prov_gm, _ = run_claim_analysis(
            db, uid, cid, allowed_providers={"gemini"}, manager=mgr_gm
        )
        assert prov_gm == "gemini"
        assert parsed_gm.uncertainty_notes == ""
        assert len(cits_gm) == 1 and cits_gm[0]["verified"] is True


def test_complete_analysis_workflow_with_empty_uncertainty_notes(monkeypatch):
    from app.services import analyzer as analyzer_mod

    def _fake_generate_structured(system_prompt, user_prompt, response_schema=None, allowed_providers=None):
        from app.services.ai.base import AIResponse

        return AIResponse(
            content=json.dumps(_base_payload(uncertainty_notes=[])),
            provider="groq",
            model="openai/gpt-oss-20b",
        )

    monkeypatch.setattr(analyzer_mod.ai_manager, "generate_structured", _fake_generate_structured)

    with TestClient(app) as client:
        assert client.post("/api/session").status_code == 201
        case_id = client.post("/api/cases", json={"title": "Empty Uncertainty E2E", "insurance_type": "health"}).json()["case_id"]
        pdf_bytes = make_sample_pdf(["POLICY WORDING", "4.2 Emergency hospitalization covered from Day 1."])
        assert (
            client.post(
                "/api/documents/upload",
                data={"case_id": case_id, "document_type": "policy"},
                files={"file": ("p.pdf", pdf_bytes, "application/pdf")},
            ).status_code
            == 201
        )
        assert (
            client.post(
                f"/api/cases/{case_id}/consent",
                json={"consent_granted": True, "allowed_providers": ["groq"]},
            ).status_code
            == 200
        )
        res = client.post(f"/api/cases/{case_id}/analyze")
        assert res.status_code == 201, res.text
        assert res.json()["uncertainty_notes"] == ""
        assert res.json()["analysis_status"] == "completed"
        assert client.delete("/api/session").status_code == 204
