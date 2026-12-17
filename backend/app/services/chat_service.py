import json
from uuid import UUID

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy.orm import Session

from app.services.ai import AIProviderManager, ai_manager
from app.services.ai.privacy import redact_pii
from app.services.analyzer import (
    LANGUAGE_NAMES,
    _extract_json_block,
    _normalize_text_field,
    verify_citation_against_chunks,
)
from app.services.rag import hybrid_retrieve


class ChatCitation(BaseModel):
    document_id: str | None = None
    page_number: int | None = None
    clause_number: str | None = None
    quote: str | None = None


class LLMChatOutput(BaseModel):
    answer: str
    citations: list[ChatCitation] = Field(default_factory=list)
    uncertainty: str = ""

    @field_validator("uncertainty", mode="before")
    @classmethod
    def validate_uncertainty(cls, value: object) -> str:
        return _normalize_text_field(value, "uncertainty")


def answer_case_question(
    db: Session,
    user_id: UUID,
    case_id: UUID,
    question: str,
    language: str = "en",
    allowed_providers: set[str] | None = None,
    manager: AIProviderManager | None = None,
) -> tuple[str, list[dict], str | None]:
    """Answer a user question strictly from case documents via Hybrid RAG + AIProviderManager."""
    active_manager = manager or ai_manager
    chunks = hybrid_retrieve(db, user_id, case_id, query=question, top_k=6)
    if not chunks:
        return (
            "I could not find any processed document excerpts for this case to answer your question. "
            "Please ensure both your policy and rejection letter are uploaded and processed.",
            [],
            "No retrieved document chunks available.",
        )

    context = "\n\n---\n\n".join(
        f"[document_id={c.document_id} | type={c.document_type} | page={c.page_number} | clause={c.clause_number or 'N/A'}]\n{redact_pii(c.extracted_text)}"
        for c in chunks
    )
    lang_label = LANGUAGE_NAMES.get(language, "English")

    system_prompt = (
        "You are NyayaBima's case-scoped AI assistant. Answer the user's question ONLY using the provided excerpts. "
        "If the excerpts do not contain the answer, state clearly what is missing. Never invent clauses or legal guarantees. "
        f"Respond in {lang_label}, keeping verbatim quotes in their original language. "
        "Return strict JSON: {\"answer\": str, \"citations\": [{\"document_id\": str, \"page_number\": int, \"clause_number\": str|null, \"quote\": str}], \"uncertainty\": str}."
    )
    user_prompt = f"EXCERPTS:\n{context}\n\nUSER QUESTION: {redact_pii(question)}"

    ai_resp = active_manager.chat(
        messages=[{"role": "user", "content": user_prompt}],
        system_prompt=system_prompt,
        json_mode=True,
        allowed_providers=allowed_providers,
    )
    try:
        parsed = LLMChatOutput.model_validate(_extract_json_block(ai_resp.content))
    except (json.JSONDecodeError, ValidationError):
        repair_resp = active_manager.chat(
            messages=[{"role": "user", "content": f"Format into valid JSON with keys answer, citations, uncertainty:\n{ai_resp.content}"}],
            system_prompt=system_prompt,
            json_mode=True,
            allowed_providers=allowed_providers,
        )
        parsed = LLMChatOutput.model_validate(_extract_json_block(repair_resp.content))

    verified_citations: list[dict] = []
    for cit in parsed.citations:
        verified, chunk_id, note = verify_citation_against_chunks(
            db, user_id, case_id, cit.document_id, cit.page_number, cit.quote
        )
        verified_citations.append(
            {
                "document_id": cit.document_id,
                "chunk_id": str(chunk_id) if chunk_id else None,
                "page_number": cit.page_number,
                "clause_number": cit.clause_number,
                "quote": cit.quote,
                "verified": verified,
                "verification_note": note,
            }
        )

    return parsed.answer, verified_citations, (parsed.uncertainty or None)
