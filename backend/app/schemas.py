from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


LanguageCode = Literal["en", "hi", "te"]
DocumentType = Literal["policy", "rejection_letter", "supporting_doc", "unknown"]
InsuranceType = Literal["health", "motor", "life", "term", "travel", "property", "other"]


# --- Anonymous Session ---
class SessionInfoOut(BaseModel):
    session_id: UUID
    expires_at: datetime
    retention_days: int
    ai_requests_used: int
    max_ai_requests: int
    max_cases: int
    max_docs_per_case: int
    max_upload_mb: int


# --- Cases ---
class CaseCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    insurance_type: InsuranceType = "health"
    insurer_name: str | None = Field(default=None, max_length=150)
    policy_number: str | None = Field(default=None, max_length=100)
    claim_number: str | None = Field(default=None, max_length=100)
    preferred_language: LanguageCode = "en"


class CaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    case_id: UUID
    user_id: UUID
    title: str
    insurance_type: str
    insurer_name: str | None
    policy_number: str | None
    claim_number: str | None
    claim_status: str
    preferred_language: str
    ai_consent_granted: bool
    ai_allowed_providers: list[str]
    created_at: datetime
    updated_at: datetime


class AIConsentRequest(BaseModel):
    consent_granted: bool
    allowed_providers: list[Literal["gemini", "groq"]] = Field(default_factory=lambda: ["gemini"])


# --- Documents ---
class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document_id: UUID
    case_id: UUID
    document_type: str
    classification_confidence: float
    needs_type_confirmation: bool
    storage_backend: str
    file_size_bytes: int
    original_filename: str
    processing_status: str
    processing_error: str | None
    ocr_used: bool
    page_count: int
    extracted_metadata: dict
    uploaded_at: datetime


class DocumentConfirmTypeRequest(BaseModel):
    document_type: Literal["policy", "rejection_letter", "supporting_doc"]


class DocumentChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    chunk_id: UUID
    document_id: UUID
    page_number: int
    section_heading: str | None
    clause_number: str | None
    extracted_text: str


# --- Evidence & Analysis ---
class EvidenceItem(BaseModel):
    title: str
    explanation: str
    fact_vs_interpretation: Literal["fact", "interpretation", "conditional"] = "interpretation"
    document_id: str | None = None
    page_number: int | None = None
    clause_number: str | None = None
    quote: str | None = None


class CitationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    citation_id: UUID
    document_id: UUID
    chunk_id: UUID | None
    page_number: int
    clause_number: str | None
    source_text: str
    associated_claim: str
    verified: bool
    verification_note: str | None


class AnalyzeCaseRequest(BaseModel):
    language: LanguageCode | None = None


class TranslateAnalysisRequest(BaseModel):
    language: LanguageCode


class AnalysisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    analysis_id: UUID
    case_id: UUID
    rejection_reason: str | None
    plain_language_summary: str | None
    supporting_evidence: list[dict]
    contradicting_evidence: list[dict]
    conditional_evidence: list[dict]
    neutral_evidence: list[dict] = Field(default_factory=list)
    missing_information: list[str]
    appeal_recommendations: list[str] = Field(default_factory=list)
    uncertainty_notes: str | None
    provider_used: str | None = None
    model_used: str | None
    language: str
    analysis_status: str
    created_at: datetime
    citations: list[CitationOut] = []


# --- Appeals ---
class GenerateAppealRequest(BaseModel):
    language: LanguageCode | None = None
    policyholder_name: str | None = None
    policyholder_address: str | None = None


class AppealUpdateRequest(BaseModel):
    subject_line: str = Field(min_length=5, max_length=300)
    generated_content: str = Field(min_length=20)
    review_status: Literal["draft_requires_review", "reviewed_by_user"] = "reviewed_by_user"


class AppealOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    appeal_id: UUID
    analysis_id: UUID
    case_id: UUID
    subject_line: str
    generated_content: str
    attachment_checklist: list[str]
    language: str
    review_status: str
    created_at: datetime
    updated_at: datetime


# --- Chat ---
class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1500)
    language: LanguageCode | None = None


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    message_id: UUID
    analysis_id: UUID
    role: str
    content: str
    citations: list[dict]
    uncertainty: str | None
    created_at: datetime


# --- Escalation ---
class EscalationStep(BaseModel):
    step_number: int
    stage: str
    title: str
    description: str
    timeline: str
    official_channel: str
    eligibility_and_limits: str
    required_documents: list[str]
    attention_flag: str | None = None


class EscalationChecklistOut(BaseModel):
    case_id: UUID
    insurance_type: str
    insurer_name: str | None
    steps: list[EscalationStep]
