from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Analysis, AnonymousSession, ChatMessage, ClaimCase
from app.schemas import ChatMessageOut, ChatRequest
from app.security import check_ai_quota_and_increment, get_current_session
from app.services.ai import AINonRetryableError, AIUnavailableError
from app.services.chat_service import answer_case_question

router = APIRouter(tags=["chat"])


@router.get("/api/analysis/{analysis_id}/chat", response_model=list[ChatMessageOut])
def get_chat_history(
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

    msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.analysis_id == analysis.analysis_id, ChatMessage.user_id == session.owner_id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )
    return [ChatMessageOut.model_validate(m) for m in msgs]


@router.post("/api/analysis/{analysis_id}/chat", response_model=ChatMessageOut, status_code=status.HTTP_201_CREATED)
def ask_assistant(
    analysis_id: UUID,
    payload: ChatRequest,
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
            detail="Explicit AI processing consent is required before asking questions via external AI providers.",
        )

    check_ai_quota_and_increment(session, db)

    language = payload.language or analysis.language or "en"

    user_msg = ChatMessage(
        analysis_id=analysis.analysis_id,
        case_id=analysis.case_id,
        user_id=session.owner_id,
        role="user",
        content=payload.question.strip(),
        citations=[],
    )
    db.add(user_msg)
    db.commit()

    try:
        answer, citations, uncertainty = answer_case_question(
            db,
            session.owner_id,
            analysis.case_id,
            payload.question.strip(),
            language=language,
            allowed_providers=set(case.ai_allowed_providers),
        )
    except AIUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    except AINonRetryableError as exc:
        code = status.HTTP_400_BAD_REQUEST if exc.code == "bad_request" else status.HTTP_502_BAD_GATEWAY
        raise HTTPException(status_code=code, detail=str(exc))

    assistant_msg = ChatMessage(
        analysis_id=analysis.analysis_id,
        case_id=analysis.case_id,
        user_id=session.owner_id,
        role="assistant",
        content=answer,
        citations=citations,
        uncertainty=uncertainty,
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(assistant_msg)
    return ChatMessageOut.model_validate(assistant_msg)
