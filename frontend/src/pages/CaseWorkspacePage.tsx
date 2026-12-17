import React, { useEffect, useRef, useState } from 'react';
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
  RefreshCw,
  Save,
  Send,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import { api, ApiError } from '../api/client';
import { AppLayout } from '../components/Layout';
import { AIProviderAlert, EvidenceCard, StatusBadge } from '../components/UI';
import { useAuth } from '../context/AuthContext';
import { t } from '../i18n/translations';
import type {
  AnalysisResult,
  AppealItem,
  ChatMessage,
  ClaimCase,
  DocumentChunk,
  DocumentItem,
  EscalationChecklist,
  LanguageCode,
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

  // Dynamic translation state (keeps old analysis visible without blank flash)
  const [translating, setTranslating] = useState(false);
  const [translationError, setTranslationError] = useState<string | null>(null);
  const translatingTargetRef = useRef<string | null>(null);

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
        if (fullAnalysis.language !== language && detail.case.ai_consent_granted) {
          try {
            const translated = await api.translateAnalysis(latestId, language);
            setAnalysis(translated);
          } catch {
            setAnalysis(fullAnalysis);
          }
        } else {
          setAnalysis(fullAnalysis);
        }
        setMessages(chatList);
        if (appealsList.length > 0) {
          const ap = appealsList[0];
          setAppeal(ap);
          setSubjectLine(ap.subject_line);
          setLetterBody(ap.generated_content);
          setReviewChecked(ap.review_status === 'reviewed_by_user');
        }
      }
      const chk = await api.getChecklist(caseId, language);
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

  const performAnalysisTranslation = async (targetLang: LanguageCode) => {
    if (!analysis || analysis.language === targetLang) return;
    if (translatingTargetRef.current === targetLang) return;
    if (!claimCase?.ai_consent_granted) return;

    translatingTargetRef.current = targetLang;
    setTranslating(true);
    setTranslationError(null);
    try {
      const translated = await api.translateAnalysis(analysis.analysis_id, targetLang);
      setAnalysis(translated);
    } catch (e) {
      setTranslationError(e instanceof ApiError ? e.message : 'Translation failed.');
    } finally {
      translatingTargetRef.current = null;
      setTranslating(false);
    }
  };

  // Dynamic language switch inside active case:
  // Preserves caseId, documents, chat history, unsaved inputs, and active tab.
  useEffect(() => {
    if (!caseId || loading) return;

    // 1. Immediately refresh deterministic escalation checklist in selected language
    api
      .getChecklist(caseId, language)
      .then(setChecklist)
      .catch(() => {
        // preserve existing checklist if request fails
      });

    // 2. Translate loaded analysis on-demand (cached on backend, never re-runs RAG)
    if (analysis && analysis.language !== language) {
      performAnalysisTranslation(language);
    } else {
      setTranslationError(null);
    }
  }, [language]);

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
    if (!confirm(t(language, 'confirmDeleteCase'))) return;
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
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="font-bold">{claimCase?.title}</h1>
              {claimCase && <StatusBadge status={claimCase.claim_status} />}
            </div>
            <p className="nb-meta text-base-content/75 mt-1">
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
              {t(language, 'deleteMyCase')}
            </button>
            <button
              type="button"
              onClick={handleAnalyze}
              disabled={busyAction === 'analyze' || documents.length === 0}
              className="btn btn-primary gap-2"
            >
              <Play className="w-4 h-4" />
              {busyAction === 'analyze' ? t(language, 'analyzingHybridRag') : t(language, 'runClaimAnalysis')}
            </button>
          </div>
        </div>

        <AIProviderAlert error={providerError} />

        {translating && (
          <div className="alert bg-base-200 border border-base-300 text-sm py-2.5 flex justify-between">
            <span className="font-medium">{t(language, 'translatingBanner')}</span>
            <span className="loading loading-spinner loading-xs text-primary" />
          </div>
        )}

        {translationError && (
          <div role="alert" className="alert alert-warning text-sm py-2.5 flex flex-wrap justify-between gap-2">
            <span>
              <strong>{t(language, 'translationFailed')}</strong> {translationError}
            </span>
            <button
              type="button"
              onClick={() => performAnalysisTranslation(language)}
              className="btn btn-xs btn-outline gap-1"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              {t(language, 'retryTranslation')}
            </button>
          </div>
        )}

        {aiStage && (
          <div className="alert bg-base-200 border border-base-300 text-sm py-2.5 flex justify-between">
            <span className="font-medium">
              {t(language, 'aiStatusPrefix')} {aiStage}
            </span>
            {busyAction === 'analyze' && <span className="loading loading-dots loading-xs text-primary" />}
          </div>
        )}

        {claimCase && !claimCase.ai_consent_granted && (
          <div className="alert alert-info text-sm py-3 flex flex-wrap justify-between gap-2">
            <span>
              <strong>{t(language, 'consentRequiredTitle')}</strong> {t(language, 'consentRequiredDesc')}
            </span>
            <button type="button" onClick={() => setConsentModalOpen(true)} className="btn btn-sm btn-primary">
              {t(language, 'reviewGrantConsent')}
            </button>
          </div>
        )}

        {error && (
          <div role="alert" className="alert alert-error text-base">
            <AlertCircle className="w-5 h-5 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* Workspace Tabs */}
        <div role="tablist" className="tabs tabs-bordered overflow-x-auto">
          <button
            type="button"
            role="tab"
            className={`tab text-sm sm:text-base gap-1.5 ${tab === 'documents' ? 'tab-active font-semibold text-primary' : ''}`}
            onClick={() => setTab('documents')}
          >
            <UploadCloud className="w-4 h-4" />
            {t(language, 'tabDocuments')} ({documents.length})
          </button>
          <button
            type="button"
            role="tab"
            className={`tab text-sm sm:text-base gap-1.5 ${tab === 'analysis' ? 'tab-active font-semibold text-primary' : ''}`}
            onClick={() => setTab('analysis')}
          >
            <FileText className="w-4 h-4" />
            {t(language, 'tabAnalysis')}
          </button>
          <button
            type="button"
            role="tab"
            className={`tab text-sm sm:text-base gap-1.5 ${tab === 'appeal' ? 'tab-active font-semibold text-primary' : ''}`}
            onClick={() => setTab('appeal')}
          >
            <Save className="w-4 h-4" />
            {t(language, 'tabAppeal')}
          </button>
          <button
            type="button"
            role="tab"
            className={`tab text-sm sm:text-base gap-1.5 ${tab === 'chat' ? 'tab-active font-semibold text-primary' : ''}`}
            onClick={() => setTab('chat')}
          >
            <MessageSquare className="w-4 h-4" />
            {t(language, 'tabChat')}
          </button>
          <button
            type="button"
            role="tab"
            className={`tab text-sm sm:text-base gap-1.5 ${tab === 'escalation' ? 'tab-active font-semibold text-primary' : ''}`}
            onClick={() => setTab('escalation')}
          >
            <ListChecks className="w-4 h-4" />
            {t(language, 'tabEscalation')}
          </button>
        </div>

        {/* TAB 1: DOCUMENTS */}
        {tab === 'documents' && (
          <div className="space-y-6">
            <div className="grid md:grid-cols-3 gap-4">
              <DropzoneCard
                title={t(language, 'uploadPolicyTitle')}
                subtitle={t(language, 'uploadPolicySub')}
                chooseLabel={t(language, 'choosePdfDrag')}
                busy={busyAction === 'upload-policy'}
                onSelectFile={(f) => handleUpload(f, 'policy')}
              />
              <DropzoneCard
                title={t(language, 'uploadRejectionTitle')}
                subtitle={t(language, 'uploadRejectionSub')}
                chooseLabel={t(language, 'choosePdfDrag')}
                busy={busyAction === 'upload-rejection_letter'}
                onSelectFile={(f) => handleUpload(f, 'rejection_letter')}
              />
              <DropzoneCard
                title={t(language, 'uploadSupportingTitle')}
                subtitle={t(language, 'uploadSupportingSub')}
                chooseLabel={t(language, 'choosePdfDrag')}
                busy={busyAction === 'upload-supporting_doc'}
                onSelectFile={(f) => handleUpload(f, 'supporting_doc')}
              />
            </div>

            {documents.length > 0 && (
              <div className="card bg-base-100 border border-base-300">
                <div className="card-body p-5 space-y-3">
                  <h3 className="font-bold">{t(language, 'uploadedDocsTitle')}</h3>
                  <div className="overflow-x-auto">
                    <table className="table table-md">
                      <thead>
                        <tr>
                          <th>{t(language, 'colFile')}</th>
                          <th>{t(language, 'colType')}</th>
                          <th>{t(language, 'colPagesOcr')}</th>
                          <th>{t(language, 'colStatus')}</th>
                          <th>{t(language, 'colAction')}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {documents.map((doc) => (
                          <tr key={doc.document_id}>
                            <td className="font-medium text-base">{doc.original_filename}</td>
                            <td>
                              <span className="badge badge-outline badge-sm">{doc.document_type}</span>
                              {doc.needs_type_confirmation && (
                                <div className="mt-1 flex gap-1">
                                  <button
                                    type="button"
                                    className="btn btn-xs btn-warning"
                                    onClick={() => handleConfirmType(doc.document_id, 'policy')}
                                  >
                                    Policy
                                  </button>
                                  <button
                                    type="button"
                                    className="btn btn-xs btn-warning"
                                    onClick={() => handleConfirmType(doc.document_id, 'rejection_letter')}
                                  >
                                    Rejection
                                  </button>
                                </div>
                              )}
                            </td>
                            <td className="nb-meta">
                              {doc.page_count} pg {doc.ocr_used ? '• OCR' : '• Digital'}
                            </td>
                            <td>
                              <StatusBadge status={doc.processing_status} />
                            </td>
                            <td>
                              <button
                                type="button"
                                className="btn btn-sm btn-ghost text-primary"
                                onClick={() => handleInspectCitation(doc.document_id, 1)}
                              >
                                {t(language, 'inspectBtn')}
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
                  <p className="nb-prose text-base-content/80">
                    {t(language, 'noAnalysisYet')}
                  </p>
                  <button
                    type="button"
                    onClick={handleAnalyze}
                    disabled={busyAction === 'analyze' || documents.length === 0}
                    className="btn btn-primary btn-md"
                  >
                    {t(language, 'runClaimAnalysis')}
                  </button>
                </div>
              </div>
            ) : (
              <>
                <div className="card bg-base-200 border border-base-300">
                  <div className="card-body p-5 md:p-6 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h2 className="font-bold">{t(language, 'rejectionSummary')}</h2>
                      <div className="flex flex-wrap items-center gap-2">
                        {analysis.provider_used && (
                          <span className="badge badge-outline badge-md">
                            {analysis.provider_used}: {analysis.model_used}
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={handleGenerateAppeal}
                          disabled={busyAction === 'appeal'}
                          className="btn btn-primary btn-sm"
                        >
                          {busyAction === 'appeal' ? t(language, 'draftingAppeal') : t(language, 'generateAppealLetter')}
                        </button>
                      </div>
                    </div>
                    <div className="p-4 rounded-box bg-base-100 border border-base-300 text-base">
                      <span className="font-semibold text-error">{t(language, 'statedRejectionReason')} </span>
                      {analysis.rejection_reason}
                    </div>
                    <p className="nb-prose">{analysis.plain_language_summary}</p>
                    {analysis.uncertainty_notes && (
                      <div className="alert alert-info text-sm py-3">
                        <span>
                          <strong>{t(language, 'uncertaintyScopeNote')}</strong> {analysis.uncertainty_notes}
                        </span>
                      </div>
                    )}
                  </div>
                </div>

                {/* Evidence Comparison */}
                <div className="grid lg:grid-cols-3 gap-4">
                  <div className="space-y-3">
                    <h3 className="font-bold text-sm uppercase tracking-wide text-success">
                      {t(language, 'supportingClauses')} ({analysis.supporting_evidence.length})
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
                      {t(language, 'contradictingClauses')} ({analysis.contradicting_evidence.length})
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
                      {t(language, 'conditionalClauses')} ({analysis.conditional_evidence.length})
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
                      {t(language, 'neutralEvidence')} ({analysis.neutral_evidence.length})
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
                    <div className="card-body p-5 space-y-2.5">
                      <h3 className="font-bold">{t(language, 'appealRecommendations')}</h3>
                      <ul className="list-disc pl-5 nb-prose space-y-1.5">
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
                    <div className="card-body p-5 space-y-2.5">
                      <h3 className="font-bold">{t(language, 'missingInfoTitle')}</h3>
                      <ul className="list-disc pl-5 nb-prose space-y-1.5">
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
                    <h3 className="font-bold">{t(language, 'citationVerifTitle')}</h3>
                    <div className="overflow-x-auto">
                      <table className="table table-md">
                        <thead>
                          <tr>
                            <th>{t(language, 'colStatus')}</th>
                            <th>{t(language, 'page')} / {t(language, 'clause')}</th>
                            <th>{t(language, 'citedQuote')}</th>
                            <th>{t(language, 'colAction')}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {analysis.citations.map((c) => (
                            <tr key={c.citation_id}>
                              <td>
                                {c.verified ? (
                                  <span className="badge badge-success badge-sm gap-1">
                                    <CheckCircle2 className="w-3.5 h-3.5" /> {t(language, 'verified')}
                                  </span>
                                ) : (
                                  <span className="badge badge-warning badge-sm">{t(language, 'unverified')}</span>
                                )}
                              </td>
                              <td className="nb-meta whitespace-nowrap">
                                {t(language, 'page')} {c.page_number} {c.clause_number ? `• ${c.clause_number}` : ''}
                              </td>
                              <td className="nb-quote max-w-md">{c.source_text}</td>
                              <td>
                                <button
                                  type="button"
                                  className="btn btn-sm btn-ghost text-primary"
                                  onClick={() => handleInspectCitation(c.document_id, c.page_number, c.source_text)}
                                >
                                  {t(language, 'viewPage')}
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
                  <p className="nb-prose text-base-content/80">
                    {t(language, 'noAppealYet')}
                  </p>
                  <button
                    type="button"
                    disabled={!analysis || busyAction === 'appeal'}
                    onClick={handleGenerateAppeal}
                    className="btn btn-primary btn-md"
                  >
                    {busyAction === 'appeal' ? t(language, 'generating') : t(language, 'generateAppealDraft')}
                  </button>
                </div>
              </div>
            ) : (
              <div className="grid lg:grid-cols-12 gap-5">
                <div className="lg:col-span-8 card bg-base-100 border border-base-300">
                  <div className="card-body p-5 md:p-6 space-y-4">
                    <div className="alert alert-warning text-sm py-3">
                      <span>{t(language, 'policyholderReviewNotice')}</span>
                    </div>

                    <fieldset className="fieldset">
                      <legend className="fieldset-legend text-sm font-semibold">{t(language, 'subjectLine')}</legend>
                      <input
                        type="text"
                        className="input input-bordered w-full bg-base-100 text-base"
                        value={subjectLine}
                        onChange={(e) => setSubjectLine(e.target.value)}
                      />
                    </fieldset>

                    <fieldset className="fieldset">
                      <legend className="fieldset-legend text-sm font-semibold">{t(language, 'appealLetterBody')}</legend>
                      <textarea
                        rows={16}
                        className="textarea textarea-bordered w-full bg-base-100 font-serif text-base leading-relaxed"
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
                      <span className="label-text text-base">
                        {t(language, 'appealVerifiedCheckbox')}
                      </span>
                    </label>

                    <div className="flex flex-wrap gap-2 justify-end">
                      <button
                        type="button"
                        onClick={handleSaveAppeal}
                        disabled={busyAction === 'save-appeal'}
                        className="btn btn-outline gap-1.5"
                      >
                        <Save className="w-4 h-4" />
                        {t(language, 'saveEdits')}
                      </button>
                      <button
                        type="button"
                        onClick={() => api.downloadAppealPdf(appeal.appeal_id)}
                        className="btn btn-primary gap-1.5"
                      >
                        <Download className="w-4 h-4" />
                        {t(language, 'exportAppealPdf')}
                      </button>
                    </div>
                  </div>
                </div>

                <div className="lg:col-span-4 space-y-4">
                  <div className="card bg-base-200 border border-base-300">
                    <div className="card-body p-5 space-y-3">
                      <h3 className="font-bold">{t(language, 'attachmentChecklist')}</h3>
                      <ul className="space-y-2 text-base">
                        {appeal.attachment_checklist.map((item, i) => (
                          <li key={i} className="flex items-start gap-2">
                            <CheckCircle2 className="w-4 h-4 text-primary shrink-0 mt-1" />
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
            <div className="card-body p-5 md:p-6 space-y-4">
              <div>
                <h3 className="font-bold">{t(language, 'chatTitle')}</h3>
                <p className="nb-meta text-base-content/75">
                  {t(language, 'chatSubtitle')}
                </p>
              </div>

              {!analysis ? (
                <p className="text-base text-base-content/75">{t(language, 'chatNeedAnalysis')}</p>
              ) : (
                <>
                  <div className="space-y-3 max-h-[28rem] overflow-y-auto p-4 rounded-box bg-base-200 border border-base-300">
                    {messages.length === 0 ? (
                      <p className="nb-meta text-base-content/70">
                        {t(language, 'chatEmptyHint')}
                      </p>
                    ) : (
                      messages.map((m) => (
                        <div
                          key={m.message_id}
                          className={`chat ${m.role === 'user' ? 'chat-end' : 'chat-start'}`}
                        >
                          <div
                            className={`chat-bubble text-base leading-relaxed ${
                              m.role === 'user'
                                ? 'chat-bubble-primary'
                                : 'bg-base-100 text-base-content border border-base-300'
                            }`}
                          >
                            <p className="whitespace-pre-wrap">{m.content}</p>
                            {m.uncertainty && (
                              <p className="nb-meta mt-2 opacity-80 italic">{m.uncertainty}</p>
                            )}
                            {m.citations && m.citations.length > 0 && (
                              <div className="mt-2 pt-2 border-t border-base-300 flex flex-wrap gap-1.5">
                                {m.citations.map((cit, idx) => (
                                  <button
                                    key={idx}
                                    type="button"
                                    className="badge badge-sm badge-outline cursor-pointer"
                                    onClick={() =>
                                      cit.document_id &&
                                      cit.page_number &&
                                      handleInspectCitation(cit.document_id, cit.page_number, cit.quote)
                                    }
                                  >
                                    {t(language, 'page')} {cit.page_number ?? '?'} {cit.clause_number ? `• ${cit.clause_number}` : ''}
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
                      className="input input-bordered flex-1 bg-base-100 text-base"
                      placeholder={t(language, 'chatPlaceholder')}
                      value={question}
                      onChange={(e) => setQuestion(e.target.value)}
                    />
                    <button
                      type="submit"
                      disabled={busyAction === 'chat' || !question.trim()}
                      className="btn btn-primary gap-1.5"
                    >
                      <Send className="w-4 h-4" />
                      {t(language, 'askBtn')}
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
                <div className="card-body p-5 md:p-6 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="badge badge-primary badge-md">
                      {step.step_number}. {step.stage}
                    </span>
                    <span className="nb-meta font-medium text-base-content/75">{step.timeline}</span>
                  </div>
                  <h3 className="font-bold">{step.title}</h3>
                  <p className="nb-prose text-base-content/90">{step.description}</p>
                  <div className="nb-meta space-y-1.5 bg-base-200 p-4 rounded-box border border-base-300">
                    <div>
                      <strong>{t(language, 'officialChannel')}</strong> {step.official_channel}
                    </div>
                    <div>
                      <strong>{t(language, 'eligibilityLimits')}</strong> {step.eligibility_and_limits}
                    </div>
                  </div>
                  {step.attention_flag && (
                    <div className="alert alert-warning text-sm py-2.5">
                      <span>
                        <strong>{t(language, 'deadlineAttention')}</strong> {step.attention_flag}
                      </span>
                    </div>
                  )}
                  <div>
                    <div className="nb-meta font-semibold mb-1.5">{t(language, 'requiredDocs')}</div>
                    <ul className="list-disc pl-5 text-base space-y-1 text-base-content/85">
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
            <h3 className="font-bold">{t(language, 'consentModalTitle')}</h3>
            <p className="nb-prose text-base-content/85">
              {t(language, 'consentModalDesc')}
            </p>
            <div className="space-y-2 bg-base-200 p-3.5 rounded-box border border-base-300 text-base">
              <label className="label cursor-pointer justify-start gap-3">
                <input
                  type="checkbox"
                  className="checkbox checkbox-primary checkbox-sm"
                  checked={allowGemini}
                  onChange={(e) => setAllowGemini(e.target.checked)}
                />
                <span>{t(language, 'allowGemini')}</span>
              </label>
              <label className="label cursor-pointer justify-start gap-3">
                <input
                  type="checkbox"
                  className="checkbox checkbox-primary checkbox-sm"
                  checked={allowGroq}
                  onChange={(e) => setAllowGroq(e.target.checked)}
                />
                <span>{t(language, 'allowGroq')}</span>
              </label>
            </div>
            <div className="modal-action">
              <button type="button" onClick={() => setConsentModalOpen(false)} className="btn btn-ghost">
                {t(language, 'cancelBtn')}
              </button>
              <button
                type="button"
                onClick={handleSaveConsent}
                disabled={busyAction === 'consent'}
                className="btn btn-primary"
              >
                {busyAction === 'consent' ? t(language, 'saving') : t(language, 'grantConsentContinue')}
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
              <h3 className="font-bold">
                {t(language, 'sourceDocPage')} {inspectModal.page}
              </h3>
              <div className="flex items-center gap-2">
                {inspectModal.pdfUrl && (
                  <a
                    href={`${inspectModal.pdfUrl}#page=${inspectModal.page}`}
                    target="_blank"
                    rel="noreferrer"
                    className="btn btn-sm btn-outline gap-1"
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                    {t(language, 'openPdfTab')}
                  </a>
                )}
                <button type="button" onClick={closeInspectModal} className="btn btn-sm btn-ghost">
                  {t(language, 'closeBtn')}
                </button>
              </div>
            </div>
            <div className="py-4 space-y-3 max-h-[65vh] overflow-y-auto">
              {inspectModal.quote && (
                <div className="p-3.5 rounded-box bg-base-200 border-l-4 border-l-primary nb-quote">
                  <strong>{t(language, 'citedQuote')}</strong> “{inspectModal.quote}”
                </div>
              )}
              {inspectModal.chunks.map((ch) => (
                <div key={ch.chunk_id} className="p-4 rounded-box bg-base-200 border border-base-300 text-base space-y-1.5">
                  <div className="font-semibold text-primary nb-meta">
                    {ch.section_heading || 'Section'} {ch.clause_number ? `• ${t(language, 'clause')} ${ch.clause_number}` : ''}
                  </div>
                  <p className="whitespace-pre-wrap leading-relaxed">{ch.extracted_text}</p>
                </div>
              ))}
            </div>
          </div>
          <form method="dialog" className="modal-backdrop">
            <button type="button" onClick={closeInspectModal}>{t(language, 'closeBtn')}</button>
          </form>
        </dialog>
      )}
    </AppLayout>
  );
}

function DropzoneCard({
  title,
  subtitle,
  chooseLabel,
  busy,
  onSelectFile,
}: {
  title: string;
  subtitle: string;
  chooseLabel: string;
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
      <div className="card-body items-center text-center p-6 space-y-2.5">
        <UploadCloud className="w-8 h-8 text-primary" />
        <h3 className="font-bold text-base">{title}</h3>
        <p className="nb-meta text-base-content/75">{subtitle}</p>
        {busy ? (
          <span className="loading loading-spinner loading-sm text-primary" />
        ) : (
          <span className="btn btn-sm btn-outline btn-primary mt-1">{chooseLabel}</span>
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
