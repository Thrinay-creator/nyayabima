import json
import re
from uuid import UUID

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy.orm import Session

from app.models import Document, DocumentChunk
from app.services.ai import AIProviderManager, ai_manager
from app.services.ai.privacy import redact_pii
from app.services.rag import RetrievedChunk, hybrid_retrieve

LANGUAGE_NAMES = {
    "en": "English",
    "hi": "Hindi (Devanagari script, keeping original English policy clause quotes verbatim)",
    "te": "Telugu (Telugu script, keeping original English policy clause quotes verbatim)",
}

INSURANCE_CATEGORY_RULES = {
    "health": (
        "Check waiting periods (initial 30-day, specific-illness, Pre-Existing Disease), "
        "emergency/acute onset exceptions, reasonable & customary deductions, room-rent sub-limits, "
        "and whether clinical necessity / discharge summary supports coverage."
    ),
    "motor": (
        "Check Insured Declared Value (IDV), depreciation clauses, zero-depreciation add-on, "
        "driver license validity, timely intimation/FIR requirements, and consequential damage exclusions."
    ),
    "life": (
        "Check Section 45 Insurance Act (3-year incontestability for non-fraud), suicide/waiting period clauses, "
        "material non-disclosure proof, and nominee/cause-of-death documentation."
    ),
    "term": (
        "Check Section 45 Insurance Act (3-year incontestability), premium payment/grace period status, "
        "and whether alleged non-disclosure was material to the cause of death."
    ),
    "travel": (
        "Check trip duration limits, emergency medical stabilization abroad, baggage/delay thresholds, "
        "and airline/authority delay certificates."
    ),
    "property": (
        "Check insured perils, sum-insured underinsurance/average clause, valuation basis, "
        "and surveyor report findings."
    ),
}


class LLMEvidenceItem(BaseModel):
    title: str
    explanation: str
    fact_vs_interpretation: str = "interpretation"
    document_id: str | None = None
    document_type: str | None = None
    page_number: int | None = None
    clause_number: str | None = None
    quote: str | None = None


def _normalize_text_field(value: object, field_name: str) -> str:
    """Normalize string fields from LLM JSON: allow str, None, or flat list[str]; reject dicts/nested objects."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        if len(value) == 0:
            return ""
        normalized_items: list[str] = []
        for item in value:
            if not isinstance(item, str):
                raise ValueError(
                    f"{field_name} list must contain only strings, got {type(item).__name__}."
                )
            stripped = item.strip()
            if stripped:
                normalized_items.append(stripped)
        return "\n".join(normalized_items)
    raise ValueError(f"{field_name} must be a string or list of strings, got {type(value).__name__}.")


def _normalize_string_list(value: object, field_name: str) -> list[str]:
    """Normalize list[str] fields from LLM JSON: allow None, str, or flat list[str]; reject dicts/nested objects."""
    if value is None:
        return []
    if isinstance(value, str):
        stripped = value.strip()
        return [stripped] if stripped else []
    if isinstance(value, list):
        out: list[str] = []
        for item in value:
            if not isinstance(item, str):
                raise ValueError(
                    f"{field_name} must contain only strings, got {type(item).__name__}."
                )
            stripped = item.strip()
            if stripped:
                out.append(stripped)
        return out
    raise ValueError(f"{field_name} must be a list of strings, got {type(value).__name__}.")


class LLMAnalysisOutput(BaseModel):
    rejection_reason: str
    plain_language_summary: str
    supporting_evidence: list[LLMEvidenceItem] = Field(default_factory=list)
    contradicting_evidence: list[LLMEvidenceItem] = Field(default_factory=list)
    conditional_evidence: list[LLMEvidenceItem] = Field(default_factory=list)
    neutral_evidence: list[LLMEvidenceItem] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    appeal_recommendations: list[str] = Field(default_factory=list)
    uncertainty_notes: str = ""

    @field_validator("uncertainty_notes", mode="before")
    @classmethod
    def validate_uncertainty_notes(cls, value: object) -> str:
        return _normalize_text_field(value, "uncertainty_notes")

    @field_validator("missing_information", "appeal_recommendations", mode="before")
    @classmethod
    def validate_string_lists(cls, value: object, info) -> list[str]:
        return _normalize_string_list(value, info.field_name)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def verify_citation_against_chunks(
    db: Session,
    user_id: UUID,
    case_id: UUID,
    document_id_str: str | None,
    page_number: int | None,
    quote: str | None,
    expected_document_type: str | None = None,
) -> tuple[bool, UUID | None, str]:
    """Independently verify document ownership, page existence, document type, and quote match."""
    if not document_id_str or page_number is None or not quote:
        return False, None, "Incomplete citation metadata (missing document_id, page_number, or quote)."

    try:
        doc_uuid = UUID(document_id_str)
    except ValueError:
        return False, None, "Invalid document_id UUID format."

    doc = (
        db.query(Document)
        .filter(
            Document.document_id == doc_uuid,
            Document.case_id == case_id,
            Document.user_id == user_id,
        )
        .first()
    )
    if not doc:
        return False, None, "Cited document does not belong to this user's case."

    if expected_document_type and doc.document_type != expected_document_type:
        return (
            False,
            None,
            f"Document type mismatch: cited as '{expected_document_type}', actual is '{doc.document_type}'.",
        )

    if doc.page_count and (page_number < 1 or page_number > doc.page_count):
        return False, None, f"Cited page {page_number} is out of range (1..{doc.page_count})."

    chunks = (
        db.query(DocumentChunk)
        .filter(
            DocumentChunk.user_id == user_id,
            DocumentChunk.case_id == case_id,
            DocumentChunk.document_id == doc_uuid,
            DocumentChunk.page_number == page_number,
        )
        .all()
    )
    if not chunks:
        return False, None, f"No chunks found for document {doc_uuid} on page {page_number}."

    norm_quote = _normalize(quote)
    if len(norm_quote) < 10:
        return False, None, "Quote too short to verify."

    for ch in chunks:
        norm_chunk = _normalize(ch.extracted_text)
        if norm_quote in norm_chunk:
            return True, ch.chunk_id, "Exact substring verified in stored chunk."

    q_words = [w for w in re.findall(r"[a-z0-9]{3,}", norm_quote)]
    if q_words:
        for ch in chunks:
            norm_chunk = _normalize(ch.extracted_text)
            hits = sum(1 for w in q_words if w in norm_chunk)
            if hits / len(q_words) >= 0.75:
                return True, ch.chunk_id, "High token-overlap verified in stored chunk."

    return False, None, "Quoted text did not match stored chunk text on the cited page."


def _format_context(chunks: list[RetrievedChunk]) -> str:
    blocks = []
    for c in chunks:
        blocks.append(
            f"[document_id={c.document_id} | type={c.document_type} | file={c.original_filename} | "
            f"page={c.page_number} | clause={c.clause_number or 'N/A'} | section={c.section_heading or 'N/A'}]\n"
            f"{redact_pii(c.extracted_text)}"
        )
    return "\n\n---\n\n".join(blocks)


def _extract_json_block(raw: str) -> dict:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


def run_claim_analysis(
    db: Session,
    user_id: UUID,
    case_id: UUID,
    language: str = "en",
    insurance_type: str = "health",
    allowed_providers: set[str] | None = None,
    manager: AIProviderManager | None = None,
) -> tuple[LLMAnalysisOutput, list[dict], str, str]:
    """Execute Hybrid RAG + AIProviderManager analysis + Pydantic validation + Independent Citation Verification."""
    active_manager = manager or ai_manager

    rej_chunks = hybrid_retrieve(
        db, user_id, case_id,
        query="reason for rejection repudiation claim denied grounds",
        top_k=4,
        document_type_filter="rejection_letter",
    )
    seed_query = " ".join(c.extracted_text[:250] for c in rej_chunks[:2]) or "insurance claim rejection exclusion waiting period"
    policy_chunks = hybrid_retrieve(
        db, user_id, case_id,
        query=f"policy terms exclusions waiting period coverage conditions {seed_query}",
        top_k=8,
        document_type_filter="policy",
    )
    support_chunks = hybrid_retrieve(
        db, user_id, case_id,
        query=f"diagnosis treatment discharge summary bills evidence {seed_query}",
        top_k=3,
        document_type_filter="supporting_doc",
    )
    all_chunks = rej_chunks + policy_chunks + support_chunks
    if not all_chunks:
        all_chunks = hybrid_retrieve(db, user_id, case_id, query=seed_query, top_k=8)

    if not all_chunks:
        raise ValueError("No processed document chunks found for this case. Upload and process documents first.")

    context_text = _format_context(all_chunks)
    lang_label = LANGUAGE_NAMES.get(language, "English")
    category_guidance = INSURANCE_CATEGORY_RULES.get(
        insurance_type,
        "Compare the stated rejection grounds carefully against policy terms, exclusions, conditions, and supporting facts.",
    )

    system_prompt = (
        "You are NyayaBima, an evidence-first Indian insurance claim analysis assistant. "
        "Analyze ONLY the provided document excerpts. Never invent policy clauses, dates, or regulatory rules. "
        f"Insurance category ({insurance_type}): {category_guidance} "
        "Every evidence item MUST reference exact document_id, document_type, page_number, clause_number, and verbatim quote from the excerpts. "
        "Distinguish verified facts from AI interpretations. Clearly state missing information and uncertainty. "
        f"Write explanations in {lang_label}, while keeping verbatim `quote` fields in their original document language. "
        "Respond strictly with valid JSON matching keys: rejection_reason, plain_language_summary, "
        "supporting_evidence, contradicting_evidence, conditional_evidence, neutral_evidence, "
        "missing_information, appeal_recommendations, uncertainty_notes."
    )
    user_prompt = (
        f"CASE EXCERPTS:\n{context_text}\n\n"
        "Return a JSON object with:\n"
        "- rejection_reason (string)\n"
        "- plain_language_summary (string)\n"
        "- supporting_evidence (list of {title, explanation, fact_vs_interpretation, document_id, document_type, page_number, clause_number, quote})\n"
        "- contradicting_evidence (list of same)\n"
        "- conditional_evidence (list of same)\n"
        "- neutral_evidence (list of same)\n"
        "- missing_information (JSON array of strings)\n"
        "- appeal_recommendations (JSON array of strings)\n"
        "- uncertainty_notes (single plain string, NOT an array/list; use \"\" if none)"
    )

    ai_resp = active_manager.generate_structured(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        allowed_providers=allowed_providers,
    )
    try:
        parsed = LLMAnalysisOutput.model_validate(_extract_json_block(ai_resp.content))
    except (json.JSONDecodeError, ValidationError):
        repair_prompt = f"Fix this into valid JSON matching the required schema:\n{ai_resp.content}"
        ai_resp = active_manager.generate_structured(
            system_prompt=system_prompt,
            user_prompt=repair_prompt,
            allowed_providers=allowed_providers,
        )
        parsed = LLMAnalysisOutput.model_validate(_extract_json_block(ai_resp.content))

    citations_to_store: list[dict] = []
    for bucket in (
        parsed.supporting_evidence,
        parsed.contradicting_evidence,
        parsed.conditional_evidence,
        parsed.neutral_evidence,
    ):
        for item in bucket:
            if item.document_id and item.page_number is not None and item.quote:
                verified, chunk_id, note = verify_citation_against_chunks(
                    db,
                    user_id,
                    case_id,
                    item.document_id,
                    item.page_number,
                    item.quote,
                    expected_document_type=item.document_type,
                )
                citations_to_store.append(
                    {
                        "document_id": UUID(item.document_id) if verified or _is_uuid(item.document_id) else None,
                        "chunk_id": chunk_id,
                        "page_number": item.page_number,
                        "clause_number": item.clause_number,
                        "source_text": item.quote,
                        "associated_claim": f"{item.title}: {item.explanation}",
                        "verified": verified,
                        "verification_note": note,
                    }
                )

    return parsed, citations_to_store, ai_resp.provider, ai_resp.model


def _is_uuid(val: str) -> bool:
    try:
        UUID(val)
        return True
    except ValueError:
        return False
