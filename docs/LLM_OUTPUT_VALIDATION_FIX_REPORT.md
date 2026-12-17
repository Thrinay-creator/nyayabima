# NyayaBima — LLM Structured Output Validation Fix Report

**Date:** December 17, 2026  
**Issue:** `1 validation error for LLMAnalysisOutput: uncertainty_notes — Input should be a valid string (input_value=[], input_type=list)`

---

## 1. Root Cause
- In `backend/app/services/analyzer.py`, `LLMAnalysisOutput.uncertainty_notes` was typed as `str = ""` with no pre-validation normalizer, and the prompt listed `missing_information` and `appeal_recommendations` (both `list[str]`) immediately before `uncertainty_notes`.
- Groq (`openai/gpt-oss-20b` with `response_format={"type": "json_object"}`) does not enforce a JSON Schema on individual fields and returned `"uncertainty_notes": []` (an empty JSON array) when there were no uncertainty notes, causing Pydantic v2 validation to fail with `Input should be a valid string`.
- The same list/string mismatch risk existed for `LLMAnalysisOutput.missing_information`, `LLMAnalysisOutput.appeal_recommendations`, and `LLMChatOutput.uncertainty` in `backend/app/services/chat_service.py`.

---

## 2. Files Changed
- [analyzer.py](file:///c:/Users/jayav/.gemini/antigravity/scratch/nyayabima/backend/app/services/analyzer.py):
  - Added strict `_normalize_text_field()` (`str` unchanged, `None` -> `""`, `[]` -> `""`, non-empty `list[str]` -> newline-joined string; rejects `dict`, nested lists, non-string list items, ints, bools).
  - Added `_normalize_string_list()` for `missing_information` and `appeal_recommendations` (`None` -> `[]`, `str` -> `[str]`, `list[str]` -> `list[str]`; rejects dicts/non-strings).
  - Added `@field_validator(..., mode="before")` hooks on `LLMAnalysisOutput`.
  - Updated the prompt to explicitly instruct: `uncertainty_notes (single plain string, NOT an array/list; use "" if none)`.
- [chat_service.py](file:///c:/Users/jayav/.gemini/antigravity/scratch/nyayabima/backend/app/services/chat_service.py):
  - Added `@field_validator("uncertainty", mode="before")` on `LLMChatOutput` reusing `_normalize_text_field()`.
- [test_llm_output_validation.py](file:///c:/Users/jayav/.gemini/antigravity/scratch/nyayabima/backend/tests/test_llm_output_validation.py):
  - Added 4 regression tests covering all 10 required scenarios.
- [retention.py](file:///c:/Users/jayav/.gemini/antigravity/scratch/nyayabima/backend/app/services/retention.py):
  - Added `_local_cleanup_lock` for atomic concurrent cleanup on SQLite (alongside PostgreSQL `pg_try_advisory_xact_lock`).

---

## 3. Before / After Behavior & Schema Compatibility
- **Before**: `{"uncertainty_notes": []}` or `{"uncertainty_notes": ["A", "B"]}` or `{"uncertainty_notes": null}` raised `ValidationError` and aborted claim analysis (`HTTP 500`).
- **After**:
  - `""` -> `""` | `[]` -> `""` | `null` -> `""` | `["Note A", "Note B"]` -> `"Note A\nNote B"` | `"Some uncertainty"` -> `"Some uncertainty"`.
  - `{"note": "x"}`, `[["nested"]]`, `[123]`, `42` -> **still raise `pydantic.ValidationError`**.
- **Schema Compatibility**: Output contract (`str` for `uncertainty_notes` in `Analysis` DB model, `AnalysisOut`, and `frontend/src/types.ts`) is 100% preserved; no frontend or DB migration changes were needed.

---

## 4. Test Results
- **New Validation Tests** ([test_llm_output_validation.py](file:///c:/Users/jayav/.gemini/antigravity/scratch/nyayabima/backend/tests/test_llm_output_validation.py)): **4/4 PASSED** (covering `""`, `[]`, `["Note A", "Note B"]`, `"Some uncertainty"`, `null`, dict rejection, nested/int list rejection, mocked Groq `[]`, mocked Gemini `[]`, and full E2E analysis workflow with `[]`).
- **Full Backend Regression** (`pytest -v -k "not test_live_gemini_provider"`): **34 PASSED, 0 FAILED, 1 DESELECTED** (`78.21s`), including `test_live_supabase_and_groq_anonymous_workflow` and `test_live_groq_provider`.
- **Frontend Production Build** (`npm run build`): **PASSED** (`3.82s`, 0 TypeScript errors).
- **Remaining Issue**: `test_live_gemini_provider` remains deselected because the configured Google Cloud project returns `403 PERMISSION_DENIED` for Gemini free tier; Gemini `[]` normalization was verified via mocked `GeminiProvider`.
