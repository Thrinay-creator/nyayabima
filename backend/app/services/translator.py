from collections import OrderedDict
import json
import threading

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.models import Analysis
from app.services.ai import AIProviderManager, ai_manager
from app.services.ai.privacy import redact_pii
from app.services.analyzer import (
    LANGUAGE_NAMES,
    _extract_json_block,
    _normalize_string_list,
    _normalize_text_field,
)

_MAX_CACHE_ENTRIES = 128
_translation_cache: OrderedDict[tuple[str, str], dict] = OrderedDict()
_cache_lock = threading.Lock()


class TranslatedEvidenceText(BaseModel):
    title: str
    explanation: str


class TranslatedAnalysisOutput(BaseModel):
    rejection_reason: str
    plain_language_summary: str
    supporting_evidence: list[TranslatedEvidenceText] = Field(default_factory=list)
    contradicting_evidence: list[TranslatedEvidenceText] = Field(default_factory=list)
    conditional_evidence: list[TranslatedEvidenceText] = Field(default_factory=list)
    neutral_evidence: list[TranslatedEvidenceText] = Field(default_factory=list)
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


def get_cached_translation(analysis_id: str, target_language: str) -> dict | None:
    key = (analysis_id, target_language)
    with _cache_lock:
        if key in _translation_cache:
            _translation_cache.move_to_end(key)
            return _translation_cache[key]
    return None


def _store_cached_translation(analysis_id: str, target_language: str, payload: dict) -> None:
    key = (analysis_id, target_language)
    with _cache_lock:
        _translation_cache[key] = payload
        _translation_cache.move_to_end(key)
        while len(_translation_cache) > _MAX_CACHE_ENTRIES:
            _translation_cache.popitem(last=False)


def _merge_evidence(originals: list[dict], translated: list[TranslatedEvidenceText]) -> list[dict]:
    merged: list[dict] = []
    for idx, orig in enumerate(originals):
        item = dict(orig)
        if idx < len(translated):
            item["title"] = translated[idx].title
            item["explanation"] = translated[idx].explanation
        # Never alter document_id, document_type, page_number, clause_number, quote, or fact_vs_interpretation
        merged.append(item)
    return merged


def translate_analysis_fields(
    analysis: Analysis,
    target_language: str,
    allowed_providers: set[str],
    manager: AIProviderManager | None = None,
) -> tuple[dict, bool]:
    """
    Translate user-facing analysis narrative into target_language while preserving
    original DB records, citations, document IDs, page numbers, clauses, and verbatim quotes.
    Returns (translated_fields_dict, cache_hit).
    """
    aid = str(analysis.analysis_id)
    if target_language == analysis.language:
        return {
            "rejection_reason": analysis.rejection_reason or "",
            "plain_language_summary": analysis.plain_language_summary or "",
            "supporting_evidence": list(analysis.supporting_evidence or []),
            "contradicting_evidence": list(analysis.contradicting_evidence or []),
            "conditional_evidence": list(analysis.conditional_evidence or []),
            "neutral_evidence": list(analysis.neutral_evidence or []),
            "missing_information": list(analysis.missing_information or []),
            "appeal_recommendations": list(analysis.appeal_recommendations or []),
            "uncertainty_notes": analysis.uncertainty_notes or "",
            "language": analysis.language,
        }, True

    cached = get_cached_translation(aid, target_language)
    if cached is not None:
        return cached, True

    active_manager = manager or ai_manager
    lang_label = LANGUAGE_NAMES.get(target_language, "English")

    source_payload = {
        "rejection_reason": redact_pii(analysis.rejection_reason or ""),
        "plain_language_summary": redact_pii(analysis.plain_language_summary or ""),
        "supporting_evidence": [
            {"title": e.get("title", ""), "explanation": redact_pii(e.get("explanation", ""))}
            for e in (analysis.supporting_evidence or [])
        ],
        "contradicting_evidence": [
            {"title": e.get("title", ""), "explanation": redact_pii(e.get("explanation", ""))}
            for e in (analysis.contradicting_evidence or [])
        ],
        "conditional_evidence": [
            {"title": e.get("title", ""), "explanation": redact_pii(e.get("explanation", ""))}
            for e in (analysis.conditional_evidence or [])
        ],
        "neutral_evidence": [
            {"title": e.get("title", ""), "explanation": redact_pii(e.get("explanation", ""))}
            for e in (analysis.neutral_evidence or [])
        ],
        "missing_information": [redact_pii(m) for m in (analysis.missing_information or [])],
        "appeal_recommendations": [redact_pii(r) for r in (analysis.appeal_recommendations or [])],
        "uncertainty_notes": redact_pii(analysis.uncertainty_notes or ""),
    }

    system_prompt = (
        f"You are a precise legal/insurance translator. Translate the provided JSON text fields into {lang_label}. "
        "Preserve the exact JSON structure and array lengths. Keep statute names (e.g., IRDAI, Section 45), "
        "clause numbers, policy numbers, and case identifiers accurate and unaltered in meaning. "
        "Return strictly valid JSON matching the input keys. uncertainty_notes must be a single string."
    )
    user_prompt = f"SOURCE_JSON:\n{json.dumps(source_payload, ensure_ascii=False)}"

    ai_resp = active_manager.generate_structured(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        allowed_providers=allowed_providers,
    )
    try:
        parsed = TranslatedAnalysisOutput.model_validate(_extract_json_block(ai_resp.content))
    except (json.JSONDecodeError, ValidationError):
        repair_resp = active_manager.generate_structured(
            system_prompt=system_prompt,
            user_prompt=f"Fix into valid JSON matching the exact input schema:\n{ai_resp.content}",
            allowed_providers=allowed_providers,
        )
        parsed = TranslatedAnalysisOutput.model_validate(_extract_json_block(repair_resp.content))

    result = {
        "rejection_reason": parsed.rejection_reason,
        "plain_language_summary": parsed.plain_language_summary,
        "supporting_evidence": _merge_evidence(analysis.supporting_evidence or [], parsed.supporting_evidence),
        "contradicting_evidence": _merge_evidence(analysis.contradicting_evidence or [], parsed.contradicting_evidence),
        "conditional_evidence": _merge_evidence(analysis.conditional_evidence or [], parsed.conditional_evidence),
        "neutral_evidence": _merge_evidence(analysis.neutral_evidence or [], parsed.neutral_evidence),
        "missing_information": parsed.missing_information,
        "appeal_recommendations": parsed.appeal_recommendations,
        "uncertainty_notes": parsed.uncertainty_notes,
        "language": target_language,
    }
    _store_cached_translation(aid, target_language, result)
    return result, False
