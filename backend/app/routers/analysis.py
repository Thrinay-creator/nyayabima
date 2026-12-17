from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Analysis, AnonymousSession, Citation, ClaimCase
from app.routers.cases import get_owned_case
from app.schemas import AnalysisOut, AnalyzeCaseRequest, CitationOut, TranslateAnalysisRequest
from app.security import check_ai_quota_and_increment, get_current_session
from app.services.ai import AINonRetryableError, AIUnavailableError
from app.services.analyzer import run_claim_analysis
from app.services.translator import get_cached_translation, translate_analysis_fields

router = APIRouter(tags=["analysis"])


@router.post("/api/cases/{case_id}/analyze", response_model=AnalysisOut, status_code=status.HTTP_201_CREATED)
def analyze_case(
    case_id: UUID,
    payload: AnalyzeCaseRequest | None = None,
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    case = get_owned_case(db, case_id, session.owner_id)
    if not case.ai_consent_granted or not case.ai_allowed_providers:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Explicit AI processing consent is required before sending document excerpts to external AI providers.",
        )

    check_ai_quota_and_increment(session, db)

    language = (payload.language if payload and payload.language else case.preferred_language) or "en"
    allowed = set(case.ai_allowed_providers)

    try:
        parsed, cit_dicts, provider_used, model_used = run_claim_analysis(
            db,
            session.owner_id,
            case.case_id,
            language=language,
            insurance_type=case.insurance_type,
            allowed_providers=allowed,
        )
    except AIUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    except AINonRetryableError as exc:
        code = status.HTTP_400_BAD_REQUEST if exc.code == "bad_request" else status.HTTP_502_BAD_GATEWAY
        raise HTTPException(status_code=code, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Analysis failed: {exc}")

    analysis = Analysis(
        case_id=case.case_id,
        user_id=session.owner_id,
        rejection_reason=parsed.rejection_reason,
        plain_language_summary=parsed.plain_language_summary,
        supporting_evidence=[item.model_dump() for item in parsed.supporting_evidence],
        contradicting_evidence=[item.model_dump() for item in parsed.contradicting_evidence],
        conditional_evidence=[item.model_dump() for item in parsed.conditional_evidence],
        neutral_evidence=[item.model_dump() for item in parsed.neutral_evidence],
        missing_information=parsed.missing_information,
        appeal_recommendations=parsed.appeal_recommendations,
        uncertainty_notes=parsed.uncertainty_notes,
        provider_used=provider_used,
        model_used=model_used,
        language=language,
        analysis_status="completed",
    )
    db.add(analysis)
    db.flush()

    stored_citations: list[Citation] = []
    for cd in cit_dicts:
        if cd["document_id"] is None:
            continue
        cit = Citation(
            analysis_id=analysis.analysis_id,
            case_id=case.case_id,
            document_id=cd["document_id"],
            chunk_id=cd["chunk_id"],
            page_number=cd["page_number"],
            clause_number=cd["clause_number"],
            source_text=cd["source_text"],
            associated_claim=cd["associated_claim"],
            verified=cd["verified"],
            verification_note=cd["verification_note"],
        )
        db.add(cit)
        stored_citations.append(cit)

    case.claim_status = "analyzed"
    db.commit()
    db.refresh(analysis)

    out = AnalysisOut.model_validate(analysis)
    out.citations = [CitationOut.model_validate(c) for c in stored_citations]
    return out


@router.get("/api/analysis/{analysis_id}", response_model=AnalysisOut)
def get_analysis(
    analysis_id: UUID,
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    analysis = (
        db.query(Analysis)
        .filter(Analysis.analysis_id == analysis_id, Analysis.user_id == session.owner_id)
        .first()
    )
    if not analysis:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found.")

    citations = db.query(Citation).filter(Citation.analysis_id == analysis.analysis_id).all()
    out = AnalysisOut.model_validate(analysis)
    out.citations = [CitationOut.model_validate(c) for c in citations]
    return out


@router.post("/api/analysis/{analysis_id}/translate", response_model=AnalysisOut)
def translate_analysis(
    analysis_id: UUID,
    payload: TranslateAnalysisRequest,
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    """Translate existing analysis explanations on-demand without re-running RAG or overwriting original DB records."""
    analysis = (
        db.query(Analysis)
        .filter(Analysis.analysis_id == analysis_id, Analysis.user_id == session.owner_id)
        .first()
    )
    if not analysis:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found.")

    citations = db.query(Citation).filter(Citation.analysis_id == analysis.analysis_id).all()
    if payload.language == analysis.language:
        out = AnalysisOut.model_validate(analysis)
        out.citations = [CitationOut.model_validate(c) for c in citations]
        return out

    cached = get_cached_translation(str(analysis.analysis_id), payload.language)
    if cached is None:
        case = (
            db.query(ClaimCase)
            .filter(ClaimCase.case_id == analysis.case_id, ClaimCase.user_id == session.owner_id)
            .first()
        )
        if not case or not case.ai_consent_granted or not case.ai_allowed_providers:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Explicit AI processing consent is required before translating analysis via external AI providers.",
            )
        check_ai_quota_and_increment(session, db)
        allowed = set(case.ai_allowed_providers)
    else:
        allowed = set()

    try:
        translated_fields, _ = translate_analysis_fields(
            analysis,
            target_language=payload.language,
            allowed_providers=allowed,
        )
    except AIUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    except AINonRetryableError as exc:
        code = status.HTTP_400_BAD_REQUEST if exc.code == "bad_request" else status.HTTP_502_BAD_GATEWAY
        raise HTTPException(status_code=code, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Translation failed: {exc}")

    out = AnalysisOut.model_validate(analysis)
    out.rejection_reason = translated_fields["rejection_reason"]
    out.plain_language_summary = translated_fields["plain_language_summary"]
    out.supporting_evidence = translated_fields["supporting_evidence"]
    out.contradicting_evidence = translated_fields["contradicting_evidence"]
    out.conditional_evidence = translated_fields["conditional_evidence"]
    out.neutral_evidence = translated_fields["neutral_evidence"]
    out.missing_information = translated_fields["missing_information"]
    out.appeal_recommendations = translated_fields["appeal_recommendations"]
    out.uncertainty_notes = translated_fields["uncertainty_notes"]
    out.language = payload.language
    out.citations = [CitationOut.model_validate(c) for c in citations]
    return out
