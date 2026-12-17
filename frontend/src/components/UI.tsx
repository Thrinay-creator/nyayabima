import { AlertTriangle, CheckCircle2, FileText, HelpCircle, ShieldAlert } from 'lucide-react';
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
  const styles = {
    supporting: {
      border: 'border-l-4 border-l-success',
      badge: 'badge-success',
      label: 'Supporting Evidence',
      icon: <CheckCircle2 className="w-4 h-4 text-success shrink-0" />,
    },
    contradicting: {
      border: 'border-l-4 border-l-error',
      badge: 'badge-error',
      label: 'Contradicting Evidence',
      icon: <ShieldAlert className="w-4 h-4 text-error shrink-0" />,
    },
    conditional: {
      border: 'border-l-4 border-l-warning',
      badge: 'badge-warning',
      label: 'Conditional Evidence',
      icon: <HelpCircle className="w-4 h-4 text-warning shrink-0" />,
    },
    neutral: {
      border: 'border-l-4 border-l-neutral/40',
      badge: 'badge-ghost',
      label: 'Neutral Evidence',
      icon: <FileText className="w-4 h-4 text-base-content/70 shrink-0" />,
    },
  }[variant];

  return (
    <div className={`card bg-base-100 border border-base-300 shadow-xs ${styles.border}`}>
      <div className="card-body p-4 gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            {styles.icon}
            <h4 className="font-semibold text-sm">{item.title}</h4>
          </div>
          <div className="flex items-center gap-1.5">
            <span className={`badge badge-xs ${styles.badge}`}>{styles.label}</span>
            <span className="badge badge-xs badge-outline">
              {item.fact_vs_interpretation}
            </span>
          </div>
        </div>

        <p className="text-sm text-base-content/85 leading-relaxed">{item.explanation}</p>

        {item.quote && (
          <blockquote className="bg-base-200 rounded-box p-3 text-xs italic border border-base-300">
            “{item.quote}”
          </blockquote>
        )}

        {(item.document_id || item.page_number || item.clause_number) && (
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs text-base-content/70">
            <span>
              {item.clause_number ? `Clause ${item.clause_number} • ` : ''}
              {item.page_number ? `Page ${item.page_number}` : ''}
            </span>
            {item.document_id && item.page_number && onInspectCitation && (
              <button
                type="button"
                className="btn btn-xs btn-ghost text-primary gap-1"
                onClick={() => onInspectCitation(item.document_id!, item.page_number!, item.quote)}
              >
                <FileText className="w-3.5 h-3.5" />
                Inspect Source Page
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export function AIProviderAlert({ error }: { error: string | null }) {
  if (!error) return null;
  return (
    <div role="alert" className="alert alert-warning shadow-xs">
      <AlertTriangle className="w-5 h-5 shrink-0" />
      <div className="text-sm">
        <div className="font-semibold">AI Provider Unavailable</div>
        <div className="opacity-90">{error}</div>
      </div>
    </div>
  );
}
