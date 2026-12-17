from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Analysis, AnonymousSession, Appeal, Citation, ClaimCase
from app.schemas import AppealOut, AppealUpdateRequest, GenerateAppealRequest
from app.security import check_ai_quota_and_increment, get_current_session
from app.services.ai import AINonRetryableError, AIUnavailableError
from app.services.appeal_gen import export_appeal_pdf, generate_appeal_draft

router = APIRouter(tags=["appeals"])


@router.post("/api/analysis/{analysis_id}/appeal", response_model=AppealOut, status_code=status.HTTP_201_CREATED)
def generate_appeal(
    analysis_id: UUID,
    payload: GenerateAppealRequest | None = None,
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

    case = db.query(ClaimCase).filter(ClaimCase.case_id == analysis.case_id, ClaimCase.user_id == session.owner_id).first()
    if not case or not case.ai_consent_granted or not case.ai_allowed_providers:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Explicit AI processing consent is required before generating an appeal via external AI providers.",
        )

    check_ai_quota_and_increment(session, db)

    citations = db.query(Citation).filter(Citation.analysis_id == analysis.analysis_id).all()
    language = (payload.language if payload and payload.language else analysis.language) or "en"

    try:
        draft = generate_appeal_draft(
            case=case,
            analysis=analysis,
            citations=citations,
            language=language,
            policyholder_name=payload.policyholder_name if payload else None,
            policyholder_address=payload.policyholder_address if payload else None,
            allowed_providers=set(case.ai_allowed_providers),
        )
    except AIUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    except AINonRetryableError as exc:
        code = status.HTTP_400_BAD_REQUEST if exc.code == "bad_request" else status.HTTP_502_BAD_GATEWAY
        raise HTTPException(status_code=code, detail=str(exc))

    appeal = Appeal(
        analysis_id=analysis.analysis_id,
        case_id=case.case_id,
        user_id=session.owner_id,
        subject_line=draft.subject_line,
        generated_content=draft.letter_body,
        attachment_checklist=draft.attachment_checklist,
        language=language,
        review_status="draft_requires_review",
    )
    db.add(appeal)
    db.commit()
    db.refresh(appeal)
    return AppealOut.model_validate(appeal)


@router.get("/api/analysis/{analysis_id}/appeals", response_model=list[AppealOut])
def list_appeals_for_analysis(
    analysis_id: UUID,
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    appeals = (
        db.query(Appeal)
        .filter(Appeal.analysis_id == analysis_id, Appeal.user_id == session.owner_id)
        .order_by(Appeal.created_at.desc())
        .all()
    )
    return [AppealOut.model_validate(a) for a in appeals]


@router.put("/api/appeals/{appeal_id}", response_model=AppealOut)
def update_appeal(
    appeal_id: UUID,
    payload: AppealUpdateRequest,
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    appeal = db.query(Appeal).filter(Appeal.appeal_id == appeal_id, Appeal.user_id == session.owner_id).first()
    if not appeal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appeal not found.")

    appeal.subject_line = payload.subject_line.strip()
    appeal.generated_content = payload.generated_content.strip()
    appeal.review_status = payload.review_status
    db.commit()
    db.refresh(appeal)
    return AppealOut.model_validate(appeal)


@router.get("/api/appeals/{appeal_id}/download")
def download_appeal_pdf(
    appeal_id: UUID,
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    appeal = db.query(Appeal).filter(Appeal.appeal_id == appeal_id, Appeal.user_id == session.owner_id).first()
    if not appeal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appeal not found.")

    pdf_bytes = export_appeal_pdf(
        subject_line=appeal.subject_line,
        letter_body=appeal.generated_content,
        attachment_checklist=appeal.attachment_checklist or [],
        review_status=appeal.review_status,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="nyayabima-appeal-{appeal_id}.pdf"'},
    )
