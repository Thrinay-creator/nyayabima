import React, { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import {
  AlertCircle,
  CheckCircle2,
  Download,
  ExternalLink,
  FileText,
  ListChecks,
  MessageSquare,
  Play,
  Save,
  Send,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import { api, ApiError } from '../api/client';
import { AppLayout } from '../components/Layout';
import { AIProviderAlert, EvidenceCard, StatusBadge } from '../components/UI';
import { useAuth } from '../context/AuthContext';
import type {
  AnalysisResult,
  AppealItem,
  ChatMessage,
  ClaimCase,
  DocumentChunk,
  DocumentItem,
  EscalationChecklist,
} from '../types';

type TabKey = 'documents' | 'analysis' | 'appeal' | 'chat' | 'escalation';

export function CaseWorkspacePage() {
  const { caseId } = useParams<{ caseId: string }>();
  const navigate = useNavigate();
  const { language, loading: sessionLoading } = useAuth();

  const [tab, setTab] = useState<TabKey>('documents');
  const [claimCase, setClaimCase] = useState<ClaimCase | null>(null);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [analysis, setAnalysis] = useState<AnalysisResult | null>(null);
  const [appeal, setAppeal] = useState<AppealItem | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [checklist, setChecklist] = useState<EscalationChecklist | null>(null);

  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [aiStage, setAiStage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [providerError, setProviderError] = useState<string | null>(null);
  const [consentModalOpen, setConsentModalOpen] = useState(false);
  const [allowGemini, setAllowGemini] = useState(true);
  const [allowGroq, setAllowGroq] = useState(true);

  // Appeal edit state
  const [subjectLine, setSubjectLine] = useState('');
  const [letterBody, setLetterBody] = useState('');
  const [reviewChecked, setReviewChecked] = useState(false);

  // Chat input
  const [question, setQuestion] = useState('');

  // Citation inspection modal
  const [inspectModal, setInspectModal] = useState<{
    open: boolean;
    docId: string;
    page: number;
    quote?: string | null;
    chunks: DocumentChunk[];
    pdfUrl: string | null;
  }>({ open: false, docId: '', page: 1, chunks: [], pdfUrl: null });

  const loadCase = async () => {
    if (!caseId) return;
    setLoading(true);
    setError(null);
    try {
      const detail = await api.getCase(caseId);
      setClaimCase(detail.case);
      setDocuments(detail.documents);

      if (detail.analyses.length > 0) {
        const latestId = detail.analyses[0].analysis_id;
        const [fullAnalysis, appealsList, chatList] = await Promise.all([
          api.getAnalysis(latestId),
          api.listAppeals(latestId),
          api.getChat(latestId),
        ]);
        setAnalysis(fullAnalysis);
        setMessages(chatList);
        if (appealsList.length > 0) {
          const ap = appealsList[0];
          setAppeal(ap);
          setSubjectLine(ap.subject_line);
          setLetterBody(ap.generated_content);
          setReviewChecked(ap.review_status === 'reviewed_by_user');
        }
      }
      const chk = await api.getChecklist(caseId);
      setChecklist(chk);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to load case.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!sessionLoading) {
      loadCase();
    }
  }, [caseId, sessionLoading]);

  const handleUpload = async (file: File, expectedType: 'policy' | 'rejection_letter' | 'supporting_doc') => {
    if (!caseId) return;
    setError(null);
    setBusyAction(`upload-${expectedType}`);
    try {
      await api.uploadDocument(caseId, file, expectedType);
      await loadCase();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Upload failed.');
    } finally {
      setBusyAction(null);
    }
  };

  const handleConfirmType = async (docId: string, docType: 'policy' | 'rejection_letter' | 'supporting_doc') => {
    try {
      await api.confirmDocumentType(docId, docType);
      await loadCase();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not update document type.');
    }
  };

  const handleSaveConsent = async () => {
    if (!caseId) return;
    const providers: string[] = [];
    if (allowGemini) providers.push('gemini');
    if (allowGroq) providers.push('groq');
    if (providers.length === 0) {
      setError('Select at least one permitted AI provider to grant consent.');
      return;
    }
    setBusyAction('consent');
    setError(null);
    try {
      const updated = await api.updateAiConsent(caseId, true, providers);
      setClaimCase(updated);
      setConsentModalOpen(false);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to save AI consent.');
    } finally {
      setBusyAction(null);
    }
  };

  const handleAnalyze = async () => {
    if (!caseId) return;
    if (!claimCase?.ai_consent_granted) {
      setConsentModalOpen(true);
      return;
    }
    setError(null);
    setProviderError(null);
    setBusyAction('analyze');
    setAiStage('Preparing evidence');
    const t1 = setTimeout(() => setAiStage('Connecting to AI provider'), 500);
    const t2 = setTimeout(() => setAiStage('Analyzing policy clauses'), 1400);
    const t3 = setTimeout(() => setAiStage('Verifying citations'), 2600);
    try {
      const res = await api.analyzeCase(caseId, language);
      setAnalysis(res);
      setAiStage('Analysis completed');
      setTab('analysis');
      await loadCase();
    } catch (e) {
      setAiStage('AI provider unavailable');
      if (e instanceof ApiError && (e.status === 503 || e.status === 502)) {
        setProviderError(e.message);
      } else {
        setError(e instanceof ApiError ? e.message : 'Analysis failed.');
      }
    } finally {
      clearTimeout(t1);
      clearTimeout(t2);
      clearTimeout(t3);
      setBusyAction(null);
    }
  };

  const handleGenerateAppeal = async () => {
    if (!analysis) return;
    if (!claimCase?.ai_consent_granted) {
      setConsentModalOpen(true);
      return;
    }
    setError(null);
    setProviderError(null);
    setBusyAction('appeal');
    try {
      const res = await api.generateAppeal(analysis.analysis_id, { language });
      setAppeal(res);
      setSubjectLine(res.subject_line);
      setLetterBody(res.generated_content);
      setReviewChecked(false);
      setTab('appeal');
    } catch (e) {
      if (e instanceof ApiError && (e.status === 503 || e.status === 502)) {
        setProviderError(e.message);
      } else {
        setError(e instanceof ApiError ? e.message : 'Appeal generation failed.');
      }
    } finally {
      setBusyAction(null);
    }
  };

  const handleSaveAppeal = async () => {
    if (!appeal) return;
    setBusyAction('save-appeal');
    try {
      const updated = await api.updateAppeal(appeal.appeal_id, {
        subject_line: subjectLine,
        generated_content: letterBody,
        review_status: reviewChecked ? 'reviewed_by_user' : 'draft_requires_review',
      });
      setAppeal(updated);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Save failed.');
    } finally {
      setBusyAction(null);
    }
  };

  const handleSendChat = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!analysis || !question.trim()) return;
    if (!claimCase?.ai_consent_granted) {
      setConsentModalOpen(true);
      return;
    }
    setBusyAction('chat');
    setProviderError(null);
    try {
      const msg = await api.sendChat(analysis.analysis_id, question.trim(), language);
      setMessages((prev) => [
        ...prev,
        {
          message_id: `local-${Date.now()}`,
          analysis_id: analysis.analysis_id,
          role: 'user',
          content: question.trim(),
          citations: [],
          uncertainty: null,
          created_at: new Date().toISOString(),
        },
        msg,
      ]);
      setQuestion('');
    } catch (e) {
      if (e instanceof ApiError && (e.status === 503 || e.status === 502)) {
        setProviderError(e.message);
      } else {
        setError(e instanceof ApiError ? e.message : 'Chat failed.');
      }
    } finally {
      setBusyAction(null);
    }
  };

  const handleInspectCitation = async (docId: string, page: number, quote?: string | null) => {
    try {
      const [chunks, pdfUrl] = await Promise.all([
        api.getDocumentChunks(docId, page),
        api.fetchPrivatePdfBlobUrl(docId),
      ]);
      setInspectModal({ open: true, docId, page, quote, chunks, pdfUrl });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Unable to load source citation.');
    }
  };

  const closeInspectModal = () => {
    if (inspectModal.pdfUrl) URL.revokeObjectURL(inspectModal.pdfUrl);
    setInspectModal({ open: false, docId: '', page: 1, chunks: [], pdfUrl: null });
  };

  const handleDeleteMyCase = async () => {
    if (!caseId) return;
    if (!confirm('Delete this claim case and all uploaded documents, embeddings, and appeals?')) return;
    await api.deleteCase(caseId);
    navigate('/dashboard');
  };

  if (loading) {
    return (
      <AppLayout>
        <div className="space-y-4">
          <div className="skeleton h-10 w-72" />
          <div className="skeleton h-64 w-full" />
        </div>
      </AppLayout>
    );
  }

  return (
    <AppLayout>
      <div className="space-y-6">
        {/* Case Header */}
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2.5">
              <h1 className="text-2xl font-bold">{claimCase?.title}</h1>
              {claimCase && <StatusBadge status={claimCase.claim_status} />}
            </div>
            <p className="text-sm text-base-content/70 mt-1">
              {claimCase?.insurance_type.toUpperCase()}
              {claimCase?.insurer_name ? ` • ${claimCase.insurer_name}` : ''}
              {claimCase?.policy_number ? ` • Policy: ${claimCase.policy_number}` : ''}
              {claimCase?.claim_number ? ` • Claim: ${claimCase.claim_number}` : ''}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={handleDeleteMyCase}
              className="btn btn-ghost btn-sm text-error gap-1.5"
            >
              <Trash2 className="w-4 h-4" />
              Delete My Case
            </button>
            <button
              type="button"
              onClick={handleAnalyze}
              disabled={busyAction === 'analyze' || documents.length === 0}
              className="btn btn-primary gap-2"
            >
              <Play className="w-4 h-4" />
              {busyAction === 'analyze' ? 'Analyzing via Hybrid RAG...' : 'Run Claim Analysis'}
            </button>
          </div>
        </div>

        <AIProviderAlert error={providerError} />
        {aiStage && (
          <div className="alert bg-base-200 border border-base-300 text-xs py-2.5 flex justify-between">
            <span className="font-medium">AI Processing Status: {aiStage}</span>
            {busyAction === 'analyze' && <span className="loading loading-dots loading-xs text-primary" />}
          </div>
        )}
        {claimCase && !claimCase.ai_consent_granted && (
          <div className="alert alert-info text-xs py-2.5 flex flex-wrap justify-between gap-2">
            <span>
              <strong>AI Processing Consent Required:</strong> Before analyzing clauses, please review and grant
              consent to send minimal, PII-redacted excerpts to external free-tier AI providers.
            </span>
            <button type="button" onClick={() => setConsentModalOpen(true)} className="btn btn-xs btn-primary">
              Review &amp; Grant Consent
            </button>
          </div>
        )}
        {error && (
          <div role="alert" className="alert alert-error text-sm">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* Workspace Tabs */}
        <div role="tablist" className="tabs tabs-bordered overflow-x-auto">
          <button
            type="button"
            role="tab"
            className={`tab gap-1.5 ${tab === 'documents' ? 'tab-active font-semibold text-primary' : ''}`}
            onClick={() => setTab('documents')}
          >
            <UploadCloud className="w-4 h-4" />
            Documents ({documents.length})
          </button>
          <button
            type="button"
            role="tab"
            className={`tab gap-1.5 ${tab === 'analysis' ? 'tab-active font-semibold text-primary' : ''}`}
            onClick={() => setTab('analysis')}
          >
            <FileText className="w-4 h-4" />
            Analysis &amp; Evidence
          </button>
          <button
            type="button"
            role="tab"
            className={`tab gap-1.5 ${tab === 'appeal' ? 'tab-active font-semibold text-primary' : ''}`}
            onClick={() => setTab('appeal')}
          >
            <Save className="w-4 h-4" />
            Appeal Editor
          </button>
          <button
            type="button"
            role="tab"
            className={`tab gap-1.5 ${tab === 'chat' ? 'tab-active font-semibold text-primary' : ''}`}
            onClick={() => setTab('chat')}
          >
            <MessageSquare className="w-4 h-4" />
            AI Assistant
          </button>
          <button
            type="button"
            role="tab"
            className={`tab gap-1.5 ${tab === 'escalation' ? 'tab-active font-semibold text-primary' : ''}`}
            onClick={() => setTab('escalation')}
          >
            <ListChecks className="w-4 h-4" />
            Escalation Guide
          </button>
        </div>

        {/* TAB 1: DOCUMENTS */}
        {tab === 'documents' && (
          <div className="space-y-6">
            <div className="grid md:grid-cols-3 gap-4">
              <DropzoneCard
                title="1. Insurance Policy PDF"
                subtitle="Full policy wording, schedule & exclusions (PDF up to 10 MB)"
                busy={busyAction === 'upload-policy'}
                onSelectFile={(f) => handleUpload(f, 'policy')}
              />
              <DropzoneCard
                title="2. Claim Rejection Letter PDF"
                subtitle="Insurer or TPA repudiation / denial letter (PDF up to 10 MB)"
                busy={busyAction === 'upload-rejection_letter'}
                onSelectFile={(f) => handleUpload(f, 'rejection_letter')}
              />
              <DropzoneCard
                title="3. Supporting Documents (Optional)"
                subtitle="Discharge summary, bills, diagnostic reports, or FIR (PDF up to 10 MB)"
                busy={busyAction === 'upload-supporting_doc'}
                onSelectFile={(f) => handleUpload(f, 'supporting_doc')}
              />
            </div>

            {documents.length > 0 && (
              <div className="card bg-base-100 border border-base-300">
                <div className="card-body p-5 space-y-3">
                  <h3 className="font-bold text-base">Uploaded Case Documents</h3>
                  <div className="overflow-x-auto">
                    <table className="table table-sm">
                      <thead>
                        <tr>
                          <th>File</th>
                          <th>Type</th>
                          <th>Pages / OCR</th>
                          <th>Status</th>
                          <th>Action</th>
                        </tr>
                      </thead>
                      <tbody>
                        {documents.map((doc) => (
                          <tr key={doc.document_id}>
                            <td className="font-medium">{doc.original_filename}</td>
                            <td>
                              <span className="badge badge-outline badge-sm">{doc.document_type}</span>
                              {doc.needs_type_confirmation && (
                                <div className="mt-1 flex gap-1">
                                  <button
                                    type="button"
                                    className="btn btn-xs btn-warning"
                                    onClick={() => handleConfirmType(doc.document_id, 'policy')}
                                  >
                                    Confirm Policy
                                  </button>
                                  <button
                                    type="button"
                                    className="btn btn-xs btn-warning"
                                    onClick={() => handleConfirmType(doc.document_id, 'rejection_letter')}
                                  >
                                    Confirm Rejection
                                  </button>
                                </div>
                              )}
                            </td>
                            <td className="text-xs">
                              {doc.page_count} pg {doc.ocr_used ? '• OCR used' : '• Digital'}
                            </td>
                            <td>
                              <StatusBadge status={doc.processing_status} />
                            </td>
                            <td>
                              <button
                                type="button"
                                className="btn btn-xs btn-ghost text-primary"
                                onClick={() => handleInspectCitation(doc.document_id, 1)}
                              >
                                Inspect
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        {/* TAB 2: ANALYSIS */}
        {tab === 'analysis' && (
          <div className="space-y-6">
            {!analysis ? (
              <div className="card bg-base-200 border border-base-300">
                <div className="card-body items-center text-center py-10 space-y-3">
                  <p className="text-sm text-base-content/75">
                    Upload your policy and rejection letter, then click <strong>Run Claim Analysis</strong>.
                  </p>
                  <button
                    type="button"
                    onClick={handleAnalyze}
                    disabled={busyAction === 'analyze' || documents.length === 0}
                    className="btn btn-primary btn-sm"
                  >
                    Run Claim Analysis
                  </button>
                </div>
              </div>
            ) : (
              <>
                <div className="card bg-base-200 border border-base-300">
                  <div className="card-body p-5 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h2 className="font-bold text-lg">Rejection Summary</h2>
                      <div className="flex items-center gap-2">
                        {analysis.provider_used && (
                          <span className="badge badge-outline badge-sm">
                            {analysis.provider_used}: {analysis.model_used}
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={handleGenerateAppeal}
                          disabled={busyAction === 'appeal'}
                          className="btn btn-primary btn-sm"
                        >
                          {busyAction === 'appeal' ? 'Drafting Appeal...' : 'Generate Appeal Letter'}
                        </button>
                      </div>
                    </div>
                    <div className="p-3 rounded-box bg-base-100 border border-base-300 text-sm">
                      <span className="font-semibold text-error">Stated Rejection Reason: </span>
                      {analysis.rejection_reason}
                    </div>
                    <p className="text-sm leading-relaxed">{analysis.plain_language_summary}</p>
                    {analysis.uncertainty_notes && (
                      <div className="alert alert-info text-xs py-2">
                        <span>
                          <strong>Uncertainty &amp; Scope Note:</strong> {analysis.uncertainty_notes}
                        </span>
                      </div>
                    )}
                  </div>
                </div>

                {/* Evidence Comparison */}
                <div className="grid lg:grid-cols-3 gap-4">
                  <div className="space-y-3">
                    <h3 className="font-bold text-sm uppercase tracking-wide text-success">
                      Supporting Clauses ({analysis.supporting_evidence.length})
                    </h3>
                    {analysis.supporting_evidence.map((ev, i) => (
                      <EvidenceCard
                        key={i}
                        item={ev}
                        variant="supporting"
                        onInspectCitation={handleInspectCitation}
                      />
                    ))}
                  </div>
                  <div className="space-y-3">
                    <h3 className="font-bold text-sm uppercase tracking-wide text-error">
                      Contradicting Clauses ({analysis.contradicting_evidence.length})
                    </h3>
                    {analysis.contradicting_evidence.map((ev, i) => (
                      <EvidenceCard
                        key={i}
                        item={ev}
                        variant="contradicting"
                        onInspectCitation={handleInspectCitation}
                      />
                    ))}
                  </div>
                  <div className="space-y-3">
                    <h3 className="font-bold text-sm uppercase tracking-wide text-warning">
                      Conditional Clauses ({analysis.conditional_evidence.length})
                    </h3>
                    {analysis.conditional_evidence.map((ev, i) => (
                      <EvidenceCard
                        key={i}
                        item={ev}
                        variant="conditional"
                        onInspectCitation={handleInspectCitation}
                      />
                    ))}
                  </div>
                </div>

                {/* Neutral Evidence */}
                {analysis.neutral_evidence && analysis.neutral_evidence.length > 0 && (
                  <div className="space-y-3">
                    <h3 className="font-bold text-sm uppercase tracking-wide text-base-content/70">
                      Neutral Evidence ({analysis.neutral_evidence.length})
                    </h3>
                    <div className="grid md:grid-cols-2 gap-3">
                      {analysis.neutral_evidence.map((ev, i) => (
                        <EvidenceCard
                          key={i}
                          item={ev}
                          variant="neutral"
                          onInspectCitation={handleInspectCitation}
                        />
                      ))}
                    </div>
                  </div>
                )}

                {/* Appeal Recommendations */}
                {analysis.appeal_recommendations && analysis.appeal_recommendations.length > 0 && (
                  <div className="card bg-base-200 border border-base-300">
                    <div className="card-body p-5 space-y-2">
                      <h3 className="font-bold text-base">Appeal Recommendations</h3>
                      <ul className="list-disc pl-5 text-sm space-y-1">
                        {analysis.appeal_recommendations.map((rec, i) => (
                          <li key={i}>{rec}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                )}

                {/* Missing Information */}
                {analysis.missing_information.length > 0 && (
                  <div className="card bg-base-200 border border-base-300">
                    <div className="card-body p-5 space-y-2">
                      <h3 className="font-bold text-base">Missing Information &amp; Evidence Needed</h3>
                      <ul className="list-disc pl-5 text-sm space-y-1">
                        {analysis.missing_information.map((m, i) => (
                          <li key={i}>{m}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                )}

                {/* Verified Citations Table */}
                <div className="card bg-base-100 border border-base-300">
                  <div className="card-body p-5 space-y-3">
                    <h3 className="font-bold text-base">Independent Citation Verification</h3>
                    <div className="overflow-x-auto">
                      <table className="table table-sm">
                        <thead>
                          <tr>
                            <th>Status</th>
                            <th>Page / Clause</th>
                            <th>Source Excerpt</th>
                            <th>Action</th>
                          </tr>
                        </thead>
                        <tbody>
                          {analysis.citations.map((c) => (
                            <tr key={c.citation_id}>
                              <td>
                                {c.verified ? (
                                  <span className="badge badge-success badge-xs gap-1">
                                    <CheckCircle2 className="w-3 h-3" /> Verified
                                  </span>
                                ) : (
                                  <span className="badge badge-warning badge-xs">Unverified</span>
                                )}
                              </td>
                              <td className="text-xs whitespace-nowrap">
                                Pg {c.page_number} {c.clause_number ? `• ${c.clause_number}` : ''}
                              </td>
                              <td className="text-xs max-w-md">{c.source_text}</td>
                              <td>
                                <button
                                  type="button"
                                  className="btn btn-xs btn-ghost text-primary"
                                  onClick={() => handleInspectCitation(c.document_id, c.page_number, c.source_text)}
                                >
                                  View Page
                                </button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>
              </>
            )}
          </div>
        )}

        {/* TAB 3: APPEAL EDITOR */}
        {tab === 'appeal' && (
          <div className="space-y-4">
            {!appeal ? (
              <div className="card bg-base-200 border border-base-300">
                <div className="card-body items-center text-center py-10 space-y-3">
                  <p className="text-sm text-base-content/75">
                    Run the claim analysis first, then generate an evidence-backed appeal letter.
                  </p>
                  <button
                    type="button"
                    disabled={!analysis || busyAction === 'appeal'}
                    onClick={handleGenerateAppeal}
                    className="btn btn-primary btn-sm"
                  >
                    {busyAction === 'appeal' ? 'Generating...' : 'Generate Appeal Draft'}
                  </button>
                </div>
              </div>
            ) : (
              <div className="grid lg:grid-cols-12 gap-5">
                <div className="lg:col-span-8 card bg-base-100 border border-base-300">
                  <div className="card-body p-5 space-y-4">
                    <div className="alert alert-warning text-xs py-2">
                      <span>
                        <strong>Policyholder Review Required:</strong> Verify all dates, policy numbers, and factual
                        details before exporting and submitting to your insurer.
                      </span>
                    </div>

                    <fieldset className="fieldset">
                      <legend className="fieldset-legend">Subject Line</legend>
                      <input
                        type="text"
                        className="input input-bordered w-full bg-base-100"
                        value={subjectLine}
                        onChange={(e) => setSubjectLine(e.target.value)}
                      />
                    </fieldset>

                    <fieldset className="fieldset">
                      <legend className="fieldset-legend">Appeal Letter Body</legend>
                      <textarea
                        rows={16}
                        className="textarea textarea-bordered w-full bg-base-100 font-serif text-sm leading-relaxed"
                        value={letterBody}
                        onChange={(e) => setLetterBody(e.target.value)}
                      />
                    </fieldset>

                    <label className="label cursor-pointer justify-start gap-3">
                      <input
                        type="checkbox"
                        className="checkbox checkbox-primary checkbox-sm"
                        checked={reviewChecked}
                        onChange={(e) => setReviewChecked(e.target.checked)}
                      />
                      <span className="label-text text-sm">
                        I have reviewed and verified all facts, policy numbers, and dates in this letter.
                      </span>
                    </label>

                    <div className="flex flex-wrap gap-2 justify-end">
                      <button
                        type="button"
                        onClick={handleSaveAppeal}
                        disabled={busyAction === 'save-appeal'}
                        className="btn btn-outline btn-sm gap-1.5"
                      >
                        <Save className="w-4 h-4" />
                        Save Edits
                      </button>
                      <button
                        type="button"
                        onClick={() => api.downloadAppealPdf(appeal.appeal_id)}
                        className="btn btn-primary btn-sm gap-1.5"
                      >
                        <Download className="w-4 h-4" />
                        Export Appeal PDF
                      </button>
                    </div>
                  </div>
                </div>

                <div className="lg:col-span-4 space-y-4">
                  <div className="card bg-base-200 border border-base-300">
                    <div className="card-body p-5 space-y-3">
                      <h3 className="font-bold text-base">Attachment Checklist</h3>
                      <ul className="space-y-2 text-sm">
                        {appeal.attachment_checklist.map((item, i) => (
                          <li key={i} className="flex items-start gap-2">
                            <CheckCircle2 className="w-4 h-4 text-primary shrink-0 mt-0.5" />
                            <span>{item}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        {/* TAB 4: AI ASSISTANT */}
        {tab === 'chat' && (
          <div className="card bg-base-100 border border-base-300">
            <div className="card-body p-5 space-y-4">
              <div>
                <h3 className="font-bold text-base">Case-Scoped AI Assistant</h3>
                <p className="text-xs text-base-content/70">
                  Answers are retrieved strictly from your uploaded documents for this case.
                </p>
              </div>

              {!analysis ? (
                <p className="text-sm text-base-content/70">Run Claim Analysis first to enable the case assistant.</p>
              ) : (
                <>
                  <div className="space-y-3 max-h-96 overflow-y-auto p-3 rounded-box bg-base-200 border border-base-300">
                    {messages.length === 0 ? (
                      <p className="text-xs text-base-content/65">
                        Ask a question about your policy clauses, waiting periods, or rejection grounds.
                      </p>
                    ) : (
                      messages.map((m) => (
                        <div
                          key={m.message_id}
                          className={`chat ${m.role === 'user' ? 'chat-end' : 'chat-start'}`}
                        >
                          <div
                            className={`chat-bubble text-sm ${
                              m.role === 'user'
                                ? 'chat-bubble-primary'
                                : 'bg-base-100 text-base-content border border-base-300'
                            }`}
                          >
                            <p className="whitespace-pre-wrap">{m.content}</p>
                            {m.uncertainty && (
                              <p className="text-xs mt-2 opacity-75 italic">Note: {m.uncertainty}</p>
                            )}
                            {m.citations && m.citations.length > 0 && (
                              <div className="mt-2 pt-2 border-t border-base-300 flex flex-wrap gap-1.5">
                                {m.citations.map((cit, idx) => (
                                  <button
                                    key={idx}
                                    type="button"
                                    className="badge badge-xs badge-outline cursor-pointer"
                                    onClick={() =>
                                      cit.document_id &&
                                      cit.page_number &&
                                      handleInspectCitation(cit.document_id, cit.page_number, cit.quote)
                                    }
                                  >
                                    Pg {cit.page_number ?? '?'} {cit.clause_number ? `• ${cit.clause_number}` : ''}
                                  </button>
                                ))}
                              </div>
                            )}
                          </div>
                        </div>
                      ))
                    )}
                  </div>

                  <form onSubmit={handleSendChat} className="flex gap-2">
                    <input
                      type="text"
                      className="input input-bordered flex-1 bg-base-100"
                      placeholder="Ask about a clause, waiting period, or missing document..."
                      value={question}
                      onChange={(e) => setQuestion(e.target.value)}
                    />
                    <button
                      type="submit"
                      disabled={busyAction === 'chat' || !question.trim()}
                      className="btn btn-primary gap-1.5"
                    >
                      <Send className="w-4 h-4" />
                      Ask
                    </button>
                  </form>
                </>
              )}
            </div>
          </div>
        )}

        {/* TAB 5: ESCALATION */}
        {tab === 'escalation' && checklist && (
          <div className="space-y-4">
            {checklist.steps.map((step) => (
              <div key={step.step_number} className="card bg-base-100 border border-base-300">
                <div className="card-body p-5 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="badge badge-primary badge-sm">
                      Step {step.step_number}: {step.stage}
                    </span>
                    <span className="text-xs font-medium text-base-content/70">{step.timeline}</span>
                  </div>
                  <h3 className="font-bold text-base">{step.title}</h3>
                  <p className="text-sm text-base-content/85">{step.description}</p>
                  <div className="text-xs space-y-1 bg-base-200 p-3 rounded-box border border-base-300">
                    <div>
                      <strong>Official Channel:</strong> {step.official_channel}
                    </div>
                    <div>
                      <strong>Eligibility &amp; Limits:</strong> {step.eligibility_and_limits}
                    </div>
                  </div>
                  {step.attention_flag && (
                    <div className="alert alert-warning text-xs py-2">
                      <span>
                        <strong>Deadline Attention:</strong> {step.attention_flag}
                      </span>
                    </div>
                  )}
                  <div>
                    <div className="text-xs font-semibold mb-1">Required Documents:</div>
                    <ul className="list-disc pl-5 text-xs space-y-0.5 text-base-content/80">
                      {step.required_documents.map((d, i) => (
                        <li key={i}>{d}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* AI Processing Consent Modal */}
      {consentModalOpen && (
        <dialog open className="modal modal-open">
          <div className="modal-box bg-base-100 max-w-lg space-y-4">
            <h3 className="font-bold text-lg">External AI Processing Consent</h3>
            <p className="text-sm text-base-content/80 leading-relaxed">
              NyayaBima uses Hybrid RAG locally to retrieve only the minimum relevant policy and rejection excerpts,
              and redacts emails, phone numbers, and ID numbers before sending them for analysis. External free-tier
              AI APIs are not guaranteed private or confidential under enterprise terms.
            </p>
            <div className="space-y-2 bg-base-200 p-3 rounded-box border border-base-300 text-sm">
              <label className="label cursor-pointer justify-start gap-3">
                <input
                  type="checkbox"
                  className="checkbox checkbox-primary checkbox-sm"
                  checked={allowGemini}
                  onChange={(e) => setAllowGemini(e.target.checked)}
                />
                <span>Allow Google Gemini (Primary Free-Tier Provider)</span>
              </label>
              <label className="label cursor-pointer justify-start gap-3">
                <input
                  type="checkbox"
                  className="checkbox checkbox-primary checkbox-sm"
                  checked={allowGroq}
                  onChange={(e) => setAllowGroq(e.target.checked)}
                />
                <span>Allow Groq (Fallback Free-Tier Provider if primary fails)</span>
              </label>
            </div>
            <div className="modal-action">
              <button type="button" onClick={() => setConsentModalOpen(false)} className="btn btn-ghost btn-sm">
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSaveConsent}
                disabled={busyAction === 'consent'}
                className="btn btn-primary btn-sm"
              >
                {busyAction === 'consent' ? 'Saving...' : 'Grant Consent & Continue'}
              </button>
            </div>
          </div>
        </dialog>
      )}

      {/* Source Citation Modal */}
      {inspectModal.open && (
        <dialog open className="modal modal-open">
          <div className="modal-box max-w-4xl bg-base-100">
            <div className="flex items-center justify-between pb-3 border-b border-base-300">
              <h3 className="font-bold text-base">Source Document — Page {inspectModal.page}</h3>
              <div className="flex items-center gap-2">
                {inspectModal.pdfUrl && (
                  <a
                    href={`${inspectModal.pdfUrl}#page=${inspectModal.page}`}
                    target="_blank"
                    rel="noreferrer"
                    className="btn btn-xs btn-outline gap-1"
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                    Open PDF in Tab
                  </a>
                )}
                <button type="button" onClick={closeInspectModal} className="btn btn-xs btn-ghost">
                  Close
                </button>
              </div>
            </div>
            <div className="py-4 space-y-3 max-h-[65vh] overflow-y-auto">
              {inspectModal.quote && (
                <div className="p-3 rounded-box bg-base-200 border-l-4 border-l-primary text-xs">
                  <strong>Cited Quote:</strong> “{inspectModal.quote}”
                </div>
              )}
              {inspectModal.chunks.map((ch) => (
                <div key={ch.chunk_id} className="p-3 rounded-box bg-base-200 border border-base-300 text-xs space-y-1">
                  <div className="font-semibold text-primary">
                    {ch.section_heading || 'Section'} {ch.clause_number ? `• Clause ${ch.clause_number}` : ''}
                  </div>
                  <p className="whitespace-pre-wrap leading-relaxed">{ch.extracted_text}</p>
                </div>
              ))}
            </div>
          </div>
          <form method="dialog" className="modal-backdrop">
            <button type="button" onClick={closeInspectModal}>close</button>
          </form>
        </dialog>
      )}
    </AppLayout>
  );
}

function DropzoneCard({
  title,
  subtitle,
  busy,
  onSelectFile,
}: {
  title: string;
  subtitle: string;
  busy: boolean;
  onSelectFile: (file: File) => void;
}) {
  const [dragging, setDragging] = useState(false);

  const handleFiles = (files: FileList | null) => {
    if (files && files[0]) {
      onSelectFile(files[0]);
    }
  };

  return (
    <label
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        handleFiles(e.dataTransfer.files);
      }}
      className={`card cursor-pointer border-2 border-dashed transition-colors ${
        dragging ? 'border-primary bg-base-200' : 'border-base-300 bg-base-100 hover:border-primary/60'
      }`}
    >
      <div className="card-body items-center text-center p-6 space-y-2">
        <UploadCloud className="w-8 h-8 text-primary" />
        <h3 className="font-bold text-sm">{title}</h3>
        <p className="text-xs text-base-content/70">{subtitle}</p>
        {busy ? (
          <span className="loading loading-spinner loading-sm text-primary" />
        ) : (
          <span className="btn btn-xs btn-outline btn-primary mt-1">Choose PDF or Drag &amp; Drop</span>
        )}
        <input
          type="file"
          accept=".pdf,application/pdf"
          className="hidden"
          onChange={(e) => handleFiles(e.target.files)}
        />
      </div>
    </label>
  );
}
