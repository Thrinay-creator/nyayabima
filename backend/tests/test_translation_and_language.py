from types import SimpleNamespace
import uuid
from unittest.mock import MagicMock

from app.models import Analysis, ClaimCase
from app.services.ai.base import AIUnavailableError
from app.services.escalation import build_escalation_checklist
from app.services.translator import (
    _translation_cache,
    get_cached_translation,
    translate_analysis_fields,
)


def _make_sample_analysis() -> Analysis:
    return Analysis(
        analysis_id=uuid.uuid4(),
        case_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        language="en",
        rejection_reason="Insurer cited pre-existing condition waiting period.",
        plain_language_summary="The claim was rejected under Clause 4.1, though discharge summary shows acute onset.",
        supporting_evidence=[
            {
                "title": "Acute onset documented",
                "explanation": "Hospital records show no prior history.",
                "document_id": "doc-policy-1",
                "document_type": "policy",
                "page_number": 12,
                "clause_number": "4.1",
                "quote": "Waiting period applies only to diagnosed pre-existing illnesses.",
                "fact_vs_interpretation": "fact",
            }
        ],
        contradicting_evidence=[],
        conditional_evidence=[],
        neutral_evidence=[],
        missing_information=["Provide treating doctor certificate."],
        appeal_recommendations=["File formal GRO appeal with discharge summary."],
        uncertainty_notes="",
        provider_used="groq",
        model_used="openai/gpt-oss-20b",
    )


def test_escalation_checklist_localization_en_hi_te():
    case = ClaimCase(
        case_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        title="Health Claim Appeal",
        insurance_type="health",
        preferred_language="en",
        claim_status="analyzed",
    )

    en_out = build_escalation_checklist(case, None, language="en")
    hi_out = build_escalation_checklist(case, None, language="hi")
    te_out = build_escalation_checklist(case, None, language="te")

    assert len(en_out.steps) == 3
    assert len(hi_out.steps) == 3
    assert len(te_out.steps) == 3

    # Titles and descriptions are localized
    assert en_out.steps[0].title != hi_out.steps[0].title
    assert en_out.steps[0].title != te_out.steps[0].title
    assert hi_out.steps[0].title != te_out.steps[0].title

    # Official URLs and statutory numbers remain intact across all languages
    for out in (en_out, hi_out, te_out):
        joined = " ".join(
            f"{s.title} {s.description} {s.timeline} {s.official_channel or ''}"
            for s in out.steps
        )
        assert "bimabharosa.irdai.gov.in" in joined
        assert "cioins.co.in" in joined
        assert "14447" in joined or "155255" in joined


def test_translate_analysis_preserves_citations_and_caches():
    _translation_cache.clear()
    analysis = _make_sample_analysis()
    orig_summary = analysis.plain_language_summary
    orig_quote = analysis.supporting_evidence[0]["quote"]

    mock_manager = MagicMock()
    mock_manager.generate_structured.return_value = SimpleNamespace(
        content='{"rejection_reason":"बीमाकर्ता ने पूर्व-मौजूदा स्थिति प्रतीक्षा अवधि का हवाला दिया।","plain_language_summary":"दावा खंड 4.1 के तहत अस्वीकार किया गया था।","supporting_evidence":[{"title":"तीव्र शुरुआत दर्ज","explanation":"अस्पताल के रिकॉर्ड में कोई पूर्व इतिहास नहीं है।"}],"contradicting_evidence":[],"conditional_evidence":[],"neutral_evidence":[],"missing_information":["उपचार करने वाले डॉक्टर का प्रमाण पत्र प्रदान करें।"],"appeal_recommendations":["डिस्चार्ज सारांश के साथ औपचारिक जीआरओ अपील दायर करें।"],"uncertainty_notes":""}'
    )

    translated, cache_hit = translate_analysis_fields(
        analysis,
        "hi",
        allowed_providers={"groq"},
        manager=mock_manager,
    )

    assert cache_hit is False
    assert mock_manager.generate_structured.call_count == 1
    assert "बीमाकर्ता" in translated["rejection_reason"]
    # Evidence citation metadata & verbatim quote must remain untouched
    ev = translated["supporting_evidence"][0]
    assert ev["document_id"] == "doc-policy-1"
    assert ev["page_number"] == 12
    assert ev["clause_number"] == "4.1"
    assert ev["quote"] == orig_quote
    # Original ORM record must remain untouched
    assert analysis.language == "en"
    assert analysis.plain_language_summary == orig_summary

    # Second call for same (analysis_id, target_language) hits cache with zero AI calls
    translated_2, cache_hit_2 = translate_analysis_fields(
        analysis,
        "hi",
        allowed_providers={"groq"},
        manager=mock_manager,
    )
    assert cache_hit_2 is True
    assert mock_manager.generate_structured.call_count == 1
    assert translated_2["rejection_reason"] == translated["rejection_reason"]
    assert get_cached_translation(str(analysis.analysis_id), "hi") is not None


def test_translate_endpoint_consent_and_provider_error(client, monkeypatch):
    _translation_cache.clear()
    # Create session and case
    sess_res = client.post("/api/session")
    assert sess_res.status_code == 201

    case_res = client.post(
        "/api/cases",
        json={
            "title": "Translation Endpoint Test",
            "insurance_type": "health",
            "preferred_language": "en",
        },
    )
    assert case_res.status_code == 201
    case_id = case_res.json()["case_id"]

    # Insert an analysis directly in DB for deterministic endpoint testing
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        db_case = db.query(ClaimCase).filter(ClaimCase.case_id == uuid.UUID(case_id)).first()
        analysis = Analysis(
            case_id=uuid.UUID(case_id),
            user_id=db_case.user_id,
            language="en",
            rejection_reason="Waiting period clause 4.1 invoked.",
            plain_language_summary="Claim rejected under waiting period.",
            supporting_evidence=[],
            contradicting_evidence=[],
            conditional_evidence=[],
            neutral_evidence=[],
            missing_information=[],
            appeal_recommendations=["Submit doctor note."],
            uncertainty_notes="",
            provider_used="groq",
            model_used="openai/gpt-oss-20b",
        )
        db.add(analysis)
        db.commit()
        db.refresh(analysis)
        analysis_id = str(analysis.analysis_id)
    finally:
        db.close()

    # Without AI consent, translating to Telugu returns 403
    unconsented = client.post(f"/api/analysis/{analysis_id}/translate", json={"language": "te"})
    assert unconsented.status_code == 403

    # Grant consent
    consent_res = client.post(
        f"/api/cases/{case_id}/consent",
        json={"consent_granted": True, "allowed_providers": ["groq"]},
    )
    assert consent_res.status_code == 200

    # Checklist endpoint respects language query parameter without AI
    cl_te = client.get(f"/api/cases/{case_id}/checklist?language=te")
    assert cl_te.status_code == 200
    assert len(cl_te.json()["steps"]) == 3

    # Provider failure during translation returns 503 cleanly
    def _fail_translate(*args, **kwargs):
        raise AIUnavailableError("Provider unavailable")

    monkeypatch.setattr("app.routers.analysis.translate_analysis_fields", _fail_translate)
    fail_res = client.post(f"/api/analysis/{analysis_id}/translate", json={"language": "te"})
    assert fail_res.status_code == 503
    assert "unavailable" in fail_res.json()["detail"].lower()

    # Cleanup
    del_res = client.delete(f"/api/cases/{case_id}")
    assert del_res.status_code == 204
