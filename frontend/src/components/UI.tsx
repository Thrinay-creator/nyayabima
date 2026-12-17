import { AlertTriangle, CheckCircle2, FileText, HelpCircle, ShieldAlert } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { t } from '../i18n/translations';
import type { EvidenceItem } from '../types';

export function StatusBadge({ status }: { status: string }) {
  const map: Record<string, string> = {
    completed: 'badge-success',
    analyzed: 'badge-success',
    reviewed_by_user: 'badge-success',
    processing: 'badge-info',
    documents_uploaded: 'badge-info',
    pending: 'badge-warning',
    draft: 'badge-ghost',
    draft_requires_review: 'badge-warning',
    failed: 'badge-error',
  };
  return (
    <span className={`badge badge-sm font-medium ${map[status] ?? 'badge-ghost'}`}>
      {status.replace(/_/g, ' ')}
    </span>
  );
}

export function EvidenceCard({
  item,
  variant,
  onInspectCitation,
}: {
  item: EvidenceItem;
  variant: 'supporting' | 'contradicting' | 'conditional' | 'neutral';
  onInspectCitation?: (docId: string, pageNumber: number, quote?: string | null) => void;
}) {
  const { language } = useAuth();
  const styles = {
    supporting: {
      border: 'border-l-4 border-l-success',
      badge: 'badge-success',
      label: t(language, 'supportingEvidence'),
      icon: <CheckCircle2 className="w-4 h-4 text-success shrink-0" />,
    },
    contradicting: {
      border: 'border-l-4 border-l-error',
      badge: 'badge-error',
      label: t(language, 'contradictingEvidence'),
      icon: <ShieldAlert className="w-4 h-4 text-error shrink-0" />,
    },
    conditional: {
      border: 'border-l-4 border-l-warning',
      badge: 'badge-warning',
      label: t(language, 'conditionalEvidence'),
      icon: <HelpCircle className="w-4 h-4 text-warning shrink-0" />,
    },
    neutral: {
      border: 'border-l-4 border-l-neutral/40',
      badge: 'badge-ghost',
      label: t(language, 'neutralEvidence'),
      icon: <FileText className="w-4 h-4 text-base-content/70 shrink-0" />,
    },
  }[variant];

  return (
    <div className={`card bg-base-100 border border-base-300 shadow-xs ${styles.border}`}>
      <div className="card-body p-4 md:p-5 gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            {styles.icon}
            <h4 className="font-semibold text-base leading-snug">{item.title}</h4>
          </div>
          <div className="flex items-center gap-1.5">
            <span className={`badge badge-sm ${styles.badge}`}>{styles.label}</span>
            <span className="badge badge-sm badge-outline">
              {item.fact_vs_interpretation}
            </span>
          </div>
        </div>

        <p className="nb-prose text-base-content/90">{item.explanation}</p>

        {item.quote && (
          <blockquote className="bg-base-200 rounded-box p-3.5 nb-quote italic border border-base-300">
            “{item.quote}”
          </blockquote>
        )}

        {(item.document_id || item.page_number || item.clause_number) && (
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1 nb-meta text-base-content/75">
            <span>
              {item.clause_number ? `${t(language, 'clause')} ${item.clause_number} • ` : ''}
              {item.page_number ? `${t(language, 'page')} ${item.page_number}` : ''}
            </span>
            {item.document_id && item.page_number && onInspectCitation && (
              <button
                type="button"
                className="btn btn-sm btn-ghost text-primary gap-1.5"
                onClick={() => onInspectCitation(item.document_id!, item.page_number!, item.quote)}
              >
                <FileText className="w-4 h-4" />
                {t(language, 'inspectSourcePage')}
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export function AIProviderAlert({ error }: { error: string | null }) {
  const { language } = useAuth();
  if (!error) return null;
  return (
    <div role="alert" className="alert alert-warning shadow-xs">
      <AlertTriangle className="w-5 h-5 shrink-0" />
      <div className="text-base">
        <div className="font-semibold">{t(language, 'aiProviderUnavailable')}</div>
        <div className="nb-meta opacity-90">{error}</div>
      </div>
    </div>
  );
}
