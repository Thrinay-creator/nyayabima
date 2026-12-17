const RAW_API_BASE = (
  import.meta.env.VITE_API_BASE_URL ??
  import.meta.env.VITE_API_BASE ??
  ''
).replace(/\/$/, '');

function buildApiUrl(path: string): string {
  if (!RAW_API_BASE) return path;
  if (RAW_API_BASE === '/api' && path.startsWith('/api')) return path;
  return `${RAW_API_BASE}${path}`;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const resp = await fetch(buildApiUrl(path), {
    ...init,
    headers,
    credentials: 'include',
  });
  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`;
    try {
      const errJson = await resp.json();
      detail = errJson.detail || detail;
    } catch {
      // ignore non-json error body
    }
    throw new ApiError(resp.status, detail);
  }
  if (resp.status === 204) {
    return undefined as T;
  }
  return resp.json() as Promise<T>;
}

export const api = {
  health: () => request<import('../types').HealthStatus>('/api/health'),
  initSession: () =>
    request<import('../types').SessionInfo>('/api/session', { method: 'POST' }),
  getSession: () =>
    request<import('../types').SessionInfo>('/api/session'),
  refreshSession: () =>
    request<import('../types').SessionInfo>('/api/session/refresh', { method: 'POST' }),
  deleteSession: () =>
    request<void>('/api/session', { method: 'DELETE' }),

  listCases: () => request<import('../types').ClaimCase[]>('/api/cases'),
  createCase: (body: {
    title: string;
    insurance_type: string;
    insurer_name?: string;
    policy_number?: string;
    claim_number?: string;
    preferred_language: string;
  }) =>
    request<import('../types').ClaimCase>('/api/cases', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getCase: (caseId: string) =>
    request<{
      case: import('../types').ClaimCase;
      documents: import('../types').DocumentItem[];
      analyses: Array<{
        analysis_id: string;
        analysis_status: string;
        rejection_reason: string | null;
        language: string;
        provider_used: string | null;
        model_used: string | null;
        created_at: string;
      }>;
    }>(`/api/cases/${caseId}`),
  deleteCase: (caseId: string) =>
    request<void>(`/api/cases/${caseId}`, { method: 'DELETE' }),
  updateAiConsent: (caseId: string, consentGranted: boolean, allowedProviders: string[]) =>
    request<import('../types').ClaimCase>(`/api/cases/${caseId}/consent`, {
      method: 'POST',
      body: JSON.stringify({ consent_granted: consentGranted, allowed_providers: allowedProviders }),
    }),
  getChecklist: (caseId: string, language?: string) =>
    request<import('../types').EscalationChecklist>(
      `/api/cases/${caseId}/checklist${language ? `?language=${language}` : ''}`
    ),

  uploadDocument: (caseId: string, file: File, documentType?: string) => {
    const form = new FormData();
    form.append('case_id', caseId);
    if (documentType) form.append('document_type', documentType);
    form.append('file', file);
    return request<import('../types').DocumentItem>('/api/documents/upload', {
      method: 'POST',
      body: form,
    });
  },
  confirmDocumentType: (documentId: string, documentType: 'policy' | 'rejection_letter' | 'supporting_doc') =>
    request<import('../types').DocumentItem>(`/api/documents/${documentId}/confirm-type`, {
      method: 'POST',
      body: JSON.stringify({ document_type: documentType }),
    }),
  getDocumentChunks: (documentId: string, page?: number) =>
    request<import('../types').DocumentChunk[]>(
      `/api/documents/${documentId}/chunks${page ? `?page=${page}` : ''}`
    ),
  fetchPrivatePdfBlobUrl: async (documentId: string): Promise<string> => {
    const resp = await fetch(buildApiUrl(`/api/documents/${documentId}/view`), {
      credentials: 'include',
    });
    if (!resp.ok) throw new ApiError(resp.status, 'Unable to load private PDF.');
    const blob = await resp.blob();
    return URL.createObjectURL(blob);
  },

  analyzeCase: (caseId: string, language?: string) =>
    request<import('../types').AnalysisResult>(`/api/cases/${caseId}/analyze`, {
      method: 'POST',
      body: JSON.stringify({ language }),
    }),
  getAnalysis: (analysisId: string) =>
    request<import('../types').AnalysisResult>(`/api/analysis/${analysisId}`),
  translateAnalysis: (analysisId: string, language: string) =>
    request<import('../types').AnalysisResult>(`/api/analysis/${analysisId}/translate`, {
      method: 'POST',
      body: JSON.stringify({ language }),
    }),

  generateAppeal: (analysisId: string, body?: { language?: string; policyholder_name?: string; policyholder_address?: string }) =>
    request<import('../types').AppealItem>(`/api/analysis/${analysisId}/appeal`, {
      method: 'POST',
      body: JSON.stringify(body ?? {}),
    }),
  listAppeals: (analysisId: string) =>
    request<import('../types').AppealItem[]>(`/api/analysis/${analysisId}/appeals`),
  updateAppeal: (appealId: string, body: { subject_line: string; generated_content: string; review_status: 'draft_requires_review' | 'reviewed_by_user' }) =>
    request<import('../types').AppealItem>(`/api/appeals/${appealId}`, {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
  downloadAppealPdf: async (appealId: string) => {
    const resp = await fetch(buildApiUrl(`/api/appeals/${appealId}/download`), {
      credentials: 'include',
    });
    if (!resp.ok) throw new ApiError(resp.status, 'Failed to download appeal PDF.');
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `nyayabima-appeal-${appealId}.pdf`;
    a.click();
    URL.revokeObjectURL(url);
  },

  getChat: (analysisId: string) =>
    request<import('../types').ChatMessage[]>(`/api/analysis/${analysisId}/chat`),
  sendChat: (analysisId: string, question: string, language?: string) =>
    request<import('../types').ChatMessage>(`/api/analysis/${analysisId}/chat`, {
      method: 'POST',
      body: JSON.stringify({ question, language }),
    }),
};
