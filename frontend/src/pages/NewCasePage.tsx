import { useEffect, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useNavigate } from 'react-router-dom';
import { api, ApiError } from '../api/client';
import { AppLayout } from '../components/Layout';
import { useAuth } from '../context/AuthContext';
import { t } from '../i18n/translations';

const caseSchema = z.object({
  title: z.string().min(3, 'Enter a descriptive case title'),
  insurance_type: z.enum(['health', 'motor', 'life', 'term', 'travel', 'property', 'other']),
  insurer_name: z.string().optional(),
  policy_number: z.string().optional(),
  claim_number: z.string().optional(),
  preferred_language: z.enum(['en', 'hi', 'te']),
});

export function NewCasePage() {
  const { language } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const form = useForm<z.infer<typeof caseSchema>>({
    resolver: zodResolver(caseSchema),
    defaultValues: {
      insurance_type: 'health',
      preferred_language: language,
    },
  });

  useEffect(() => {
    form.setValue('preferred_language', language);
  }, [language, form]);

  const onSubmit = async (values: z.infer<typeof caseSchema>) => {
    setError(null);
    setBusy(true);
    try {
      const created = await api.createCase(values);
      navigate(`/cases/${created.case_id}`);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to create case.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <AppLayout>
      <div className="max-w-2xl mx-auto space-y-6">
        <div>
          <h1 className="font-bold">{t(language, 'newCaseTitle')}</h1>
          <p className="text-base text-base-content/75 mt-1">
            {t(language, 'newCaseSubtitle')}
          </p>
        </div>

        {error && (
          <div role="alert" className="alert alert-error text-base">
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={form.handleSubmit(onSubmit)} className="card bg-base-200 border border-base-300">
          <div className="card-body p-6 space-y-4">
            <fieldset className="fieldset">
              <legend className="fieldset-legend text-sm font-semibold">{t(language, 'caseTitleLabel')}</legend>
              <input
                type="text"
                className="input input-bordered w-full bg-base-100 text-base"
                placeholder={t(language, 'caseTitlePlaceholder')}
                {...form.register('title')}
              />
              {form.formState.errors.title && (
                <p className="text-error nb-meta mt-1">{form.formState.errors.title.message}</p>
              )}
            </fieldset>

            <div className="grid sm:grid-cols-2 gap-4">
              <fieldset className="fieldset">
                <legend className="fieldset-legend text-sm font-semibold">{t(language, 'insuranceCategory')}</legend>
                <select className="select select-bordered w-full bg-base-100 text-base" {...form.register('insurance_type')}>
                  <option value="health">Health Insurance</option>
                  <option value="motor">Motor Insurance</option>
                  <option value="life">Life Insurance</option>
                  <option value="term">Term Insurance</option>
                  <option value="travel">Travel Insurance</option>
                  <option value="property">Property Insurance</option>
                  <option value="other">Other</option>
                </select>
              </fieldset>

              <fieldset className="fieldset">
                <legend className="fieldset-legend text-sm font-semibold">{t(language, 'explanationLanguage')}</legend>
                <select className="select select-bordered w-full bg-base-100 text-base" {...form.register('preferred_language')}>
                  <option value="en">English</option>
                  <option value="hi">हिन्दी (Hindi)</option>
                  <option value="te">తెలుగు (Telugu)</option>
                </select>
              </fieldset>
            </div>

            <fieldset className="fieldset">
              <legend className="fieldset-legend text-sm font-semibold">{t(language, 'insurerNameOptional')}</legend>
              <input
                type="text"
                className="input input-bordered w-full bg-base-100 text-base"
                placeholder="e.g., HDFC ERGO, Star Health, ICICI Lombard"
                {...form.register('insurer_name')}
              />
            </fieldset>

            <div className="grid sm:grid-cols-2 gap-4">
              <fieldset className="fieldset">
                <legend className="fieldset-legend text-sm font-semibold">{t(language, 'policyNumberOptional')}</legend>
                <input
                  type="text"
                  className="input input-bordered w-full bg-base-100 text-base"
                  placeholder={t(language, 'autoExtractedPlaceholder')}
                  {...form.register('policy_number')}
                />
              </fieldset>
              <fieldset className="fieldset">
                <legend className="fieldset-legend text-sm font-semibold">{t(language, 'claimNumberOptional')}</legend>
                <input
                  type="text"
                  className="input input-bordered w-full bg-base-100 text-base"
                  placeholder={t(language, 'autoExtractedPlaceholder')}
                  {...form.register('claim_number')}
                />
              </fieldset>
            </div>

            <div className="card-actions justify-end pt-2">
              <button type="submit" disabled={busy} className="btn btn-primary">
                {busy ? t(language, 'creating') : t(language, 'createCaseAndUpload')}
              </button>
            </div>
          </div>
        </form>
      </div>
    </AppLayout>
  );
}
