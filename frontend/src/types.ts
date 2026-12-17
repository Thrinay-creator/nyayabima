export type LanguageCode = 'en' | 'hi' | 'te';

export interface SessionInfo {
  session_id: string;
  expires_at: string;
  retention_days: number;
  ai_requests_used: number;
  max_ai_requests: number;
  max_cases: number;
  max_docs_per_case: number;
  max_upload_mb: number;
}

export interface ClaimCase {
  case_id: string;
  user_id: string;
  title: string;
  insurance_type: string;
  insurer_name: string | null;
  policy_number: string | null;
  claim_number: string | null;
  claim_status: string;
  preferred_language: LanguageCode;
  ai_consent_granted: boolean;
  ai_allowed_providers: string[];
  created_at: string;
  updated_at: string;
}

export interface DocumentItem {
  document_id: string;
  case_id?: string;
  document_type: 'policy' | 'rejection_letter' | 'supporting_doc' | 'unknown';
  classification_confidence: number;
  needs_type_confirmation: boolean;
  original_filename: string;
  file_size_bytes: number;
  processing_status: 'pending' | 'processing' | 'completed' | 'failed';
  processing_error: string | null;
  ocr_used: boolean;
  page_count: number;
  extracted_metadata: Record<string, unknown>;
  uploaded_at: string;
}

export interface DocumentChunk {
  chunk_id: string;
  document_id: string;
  page_number: number;
  section_heading: string | null;
  clause_number: string | null;
  extracted_text: string;
}

export interface EvidenceItem {
  title: string;
  explanation: string;
  fact_vs_interpretation: 'fact' | 'interpretation' | 'conditional';
  document_id?: string | null;
  page_number?: number | null;
  clause_number?: string | null;
  quote?: string | null;
}

export interface CitationItem {
  citation_id: string;
  document_id: string;
  chunk_id: string | null;
  page_number: number;
  clause_number: string | null;
  source_text: string;
  associated_claim: string;
  verified: boolean;
  verification_note: string | null;
}

export interface AnalysisResult {
  analysis_id: string;
  case_id: string;
  rejection_reason: string | null;
  plain_language_summary: string | null;
  supporting_evidence: EvidenceItem[];
  contradicting_evidence: EvidenceItem[];
  conditional_evidence: EvidenceItem[];
  neutral_evidence: EvidenceItem[];
  missing_information: string[];
  appeal_recommendations: string[];
  uncertainty_notes: string | null;
  provider_used: string | null;
  model_used: string | null;
  language: LanguageCode;
  analysis_status: string;
  created_at: string;
  citations: CitationItem[];
}

export interface AppealItem {
  appeal_id: string;
  analysis_id: string;
  case_id: string;
  subject_line: string;
  generated_content: string;
  attachment_checklist: string[];
  language: LanguageCode;
  review_status: 'draft_requires_review' | 'reviewed_by_user';
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  message_id: string;
  analysis_id: string;
  role: 'user' | 'assistant';
  content: string;
  citations: Array<{
    document_id?: string | null;
    page_number?: number | null;
    clause_number?: string | null;
    quote?: string | null;
    verified?: boolean;
    verification_note?: string | null;
  }>;
  uncertainty: string | null;
  created_at: string;
}

export interface EscalationStep {
  step_number: number;
  stage: string;
  title: string;
  description: string;
  timeline: string;
  official_channel: string;
  eligibility_and_limits: string;
  required_documents: string[];
  attention_flag: string | null;
}

export interface EscalationChecklist {
  case_id: string;
  insurance_type: string;
  insurer_name: string | null;
  steps: EscalationStep[];
}

export interface HealthStatus {
  status: string;
  database: { ok: boolean; error: string | null };
  ai_providers: {
    available: boolean;
    mode: string;
    primary_provider: string;
    fallback_provider: string | null;
    fallback_enabled: boolean;
    providers: Record<
      string,
      {
        provider: string;
        configured: boolean;
        model: string;
        status: string;
        circuit_open?: boolean;
        error: string | null;
      }
    >;
    error: string | null;
  };
  storage_backend: string;
}
