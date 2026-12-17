import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { FilePlus2, FolderOpen, Trash2 } from 'lucide-react';
import { api, ApiError } from '../api/client';
import { AppLayout } from '../components/Layout';
import { AIProviderAlert, StatusBadge } from '../components/UI';
import { useAuth } from '../context/AuthContext';
import { t } from '../i18n/translations';
import type { ClaimCase, HealthStatus } from '../types';

export function DashboardPage() {
  const { loading: sessionLoading, language } = useAuth();
  const [cases, setCases] = useState<ClaimCase[]>([]);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [caseList, healthData] = await Promise.all([api.listCases(), api.health()]);
      setCases(caseList);
      setHealth(healthData);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to load dashboard.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!sessionLoading) {
      load();
    }
  }, [sessionLoading]);

  const handleDelete = async (caseId: string) => {
    if (!confirm(t(language, 'confirmDeleteCase'))) return;
    try {
      await api.deleteCase(caseId);
      setCases((prev) => prev.filter((c) => c.case_id !== caseId));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Delete failed.');
    }
  };

  const analyzedCount = cases.filter((c) => c.claim_status === 'analyzed').length;
  const uploadedCount = cases.filter((c) => c.claim_status === 'documents_uploaded').length;

  return (
    <AppLayout>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="font-bold">{t(language, 'dashboardTitle')}</h1>
            <p className="text-base text-base-content/75 mt-1">
              {t(language, 'dashboardSubtitle')}
            </p>
          </div>
          <Link to="/cases/new" className="btn btn-primary gap-2">
            <FilePlus2 className="w-4 h-4" />
            {t(language, 'newClaimCase')}
          </Link>
        </div>

        {health && !health.ai_providers.available && <AIProviderAlert error={health.ai_providers.error} />}
        {error && (
          <div role="alert" className="alert alert-error text-base">
            <span>{error}</span>
          </div>
        )}

        {/* Compact Statistics */}
        <div className="stats stats-vertical sm:stats-horizontal bg-base-200 border border-base-300 w-full">
          <div className="stat">
            <div className="stat-title text-sm">{t(language, 'totalCases')}</div>
            <div className="stat-value text-primary text-2xl">{cases.length}</div>
          </div>
          <div className="stat">
            <div className="stat-title text-sm">{t(language, 'analyzed')}</div>
            <div className="stat-value text-success text-2xl">{analyzedCount}</div>
          </div>
          <div className="stat">
            <div className="stat-title text-sm">{t(language, 'awaitingAnalysis')}</div>
            <div className="stat-value text-secondary text-2xl">{uploadedCount}</div>
          </div>
          <div className="stat">
            <div className="stat-title text-sm">{t(language, 'aiProviderStatus')}</div>
            <div className="stat-value text-sm mt-1">
              {health?.ai_providers.available ? (
                <span className="badge badge-success badge-md">
                  {health.ai_providers.primary_provider.toUpperCase()} {t(language, 'providerReady')}
                </span>
              ) : (
                <span className="badge badge-warning badge-md">{t(language, 'providerUnconfigured')}</span>
              )}
            </div>
          </div>
        </div>

        {/* Cases List */}
        {loading ? (
          <div className="space-y-3">
            <div className="skeleton h-20 w-full" />
            <div className="skeleton h-20 w-full" />
          </div>
        ) : cases.length === 0 ? (
          <div className="card bg-base-200 border border-base-300">
            <div className="card-body items-center text-center py-12 space-y-3">
              <FolderOpen className="w-10 h-10 text-primary/70" />
              <h2 className="font-bold">{t(language, 'noCasesTitle')}</h2>
              <p className="nb-prose text-base-content/80">
                {t(language, 'noCasesDesc')}
              </p>
              <Link to="/cases/new" className="btn btn-primary btn-md">
                {t(language, 'createFirstCase')}
              </Link>
            </div>
          </div>
        ) : (
          <div className="grid md:grid-cols-2 gap-4">
            {cases.map((c) => (
              <div key={c.case_id} className="card bg-base-100 border border-base-300 hover:border-primary/50 transition-colors">
                <div className="card-body p-5 gap-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="font-bold">{c.title}</h3>
                      <p className="nb-meta text-base-content/70">
                        {c.insurance_type.toUpperCase()} {c.insurer_name ? `• ${c.insurer_name}` : ''}
                      </p>
                    </div>
                    <StatusBadge status={c.claim_status} />
                  </div>
                  <div className="nb-meta text-base-content/75 flex flex-wrap gap-3">
                    {c.policy_number && <span>{t(language, 'policyNumberOptional').split(' ')[0]}: {c.policy_number}</span>}
                    {c.claim_number && <span>{t(language, 'claimNumberOptional').split(' ')[0]}: {c.claim_number}</span>}
                  </div>
                  <div className="card-actions justify-end pt-2 border-t border-base-200">
                    <button
                      type="button"
                      onClick={() => handleDelete(c.case_id)}
                      className="btn btn-ghost btn-sm text-error gap-1"
                    >
                      <Trash2 className="w-4 h-4" />
                      {t(language, 'deleteBtn')}
                    </button>
                    <Link to={`/cases/${c.case_id}`} className="btn btn-primary btn-sm">
                      {t(language, 'openCase')}
                    </Link>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </AppLayout>
  );
}
