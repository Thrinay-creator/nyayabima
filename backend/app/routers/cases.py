from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Analysis, AnonymousSession, ClaimCase, Document
from app.schemas import AIConsentRequest, CaseCreateRequest, CaseOut, EscalationChecklistOut
from app.security import get_current_session
from app.services.escalation import build_escalation_checklist
from app.services.storage import delete_private_pdf

router = APIRouter(prefix="/api/cases", tags=["cases"])


def get_owned_case(db: Session, case_id: UUID, owner_id: UUID) -> ClaimCase:
    case = db.query(ClaimCase).filter(ClaimCase.case_id == case_id, ClaimCase.user_id == owner_id).first()
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim case not found.")
    return case


@router.post("", response_model=CaseOut, status_code=status.HTTP_201_CREATED)
def create_case(
    payload: CaseCreateRequest,
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    existing_count = db.query(ClaimCase).filter(ClaimCase.user_id == session.owner_id).count()
    if existing_count >= settings.MAX_CASES_PER_SESSION:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Maximum {settings.MAX_CASES_PER_SESSION} cases allowed per anonymous session. Delete an old case to create a new one.",
        )

    case = ClaimCase(
        user_id=session.owner_id,
        title=payload.title.strip(),
        insurance_type=payload.insurance_type,
        insurer_name=payload.insurer_name.strip() if payload.insurer_name else None,
        policy_number=payload.policy_number.strip() if payload.policy_number else None,
        claim_number=payload.claim_number.strip() if payload.claim_number else None,
        preferred_language=payload.preferred_language,
    )
    db.add(case)
    db.commit()
    db.refresh(case)
    return CaseOut.model_validate(case)


@router.get("", response_model=list[CaseOut])
def list_cases(
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    cases = (
        db.query(ClaimCase)
        .filter(ClaimCase.user_id == session.owner_id)
        .order_by(ClaimCase.created_at.desc())
        .all()
    )
    return [CaseOut.model_validate(c) for c in cases]


@router.get("/{case_id}", response_model=dict)
def get_case_detail(
    case_id: UUID,
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    case = get_owned_case(db, case_id, session.owner_id)
    docs = (
        db.query(Document)
        .filter(Document.case_id == case.case_id, Document.user_id == session.owner_id)
        .order_by(Document.uploaded_at.desc())
        .all()
    )
    analyses = (
        db.query(Analysis)
        .filter(Analysis.case_id == case.case_id, Analysis.user_id == session.owner_id)
        .order_by(Analysis.created_at.desc())
        .all()
    )
    return {
        "case": CaseOut.model_validate(case),
        "documents": [
            {
                "document_id": str(d.document_id),
                "document_type": d.document_type,
                "classification_confidence": d.classification_confidence,
                "needs_type_confirmation": d.needs_type_confirmation,
                "original_filename": d.original_filename,
                "file_size_bytes": d.file_size_bytes,
                "processing_status": d.processing_status,
                "processing_error": d.processing_error,
                "ocr_used": d.ocr_used,
                "page_count": d.page_count,
                "extracted_metadata": d.extracted_metadata,
                "uploaded_at": d.uploaded_at,
            }
            for d in docs
        ],
        "analyses": [
            {
                "analysis_id": str(a.analysis_id),
                "analysis_status": a.analysis_status,
                "rejection_reason": a.rejection_reason,
                "language": a.language,
                "provider_used": a.provider_used,
                "model_used": a.model_used,
                "created_at": a.created_at,
            }
            for a in analyses
        ],
    }


@router.post("/{case_id}/consent", response_model=CaseOut)
def update_ai_consent(
    case_id: UUID,
    payload: AIConsentRequest,
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    """Record explicit AI processing consent and allowed external AI providers for this case."""
    case = get_owned_case(db, case_id, session.owner_id)
    case.ai_consent_granted = payload.consent_granted
    case.ai_allowed_providers = payload.allowed_providers if payload.consent_granted else []
    db.commit()
    db.refresh(case)
    return CaseOut.model_validate(case)


@router.get("/{case_id}/checklist", response_model=EscalationChecklistOut)
def get_case_checklist(
    case_id: UUID,
    language: str | None = None,
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    case = get_owned_case(db, case_id, session.owner_id)
    latest_analysis = (
        db.query(Analysis)
        .filter(Analysis.case_id == case.case_id, Analysis.user_id == session.owner_id)
        .order_by(Analysis.created_at.desc())
        .first()
    )
    target_lang = language if language in ("en", "hi", "te") else case.preferred_language
    return build_escalation_checklist(case, latest_analysis, language=target_lang)


@router.delete("/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_case(
    case_id: UUID,
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    case = get_owned_case(db, case_id, session.owner_id)
    docs = db.query(Document).filter(Document.case_id == case.case_id, Document.user_id == session.owner_id).all()
    for doc in docs:
        delete_private_pdf(doc.storage_backend, doc.file_path)
    db.delete(case)
    db.commit()
    return None
