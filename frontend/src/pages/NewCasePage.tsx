import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useNavigate } from 'react-router-dom';
import { api, ApiError } from '../api/client';
import { AppLayout } from '../components/Layout';
import { useAuth } from '../context/AuthContext';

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
          <h1 className="text-2xl font-bold">Start a New Claim Appeal Case</h1>
          <p className="text-sm text-base-content/70">
            Provide basic claim details. You will upload your policy and rejection letter PDFs in the next step.
          </p>
        </div>

        {error && (
          <div role="alert" className="alert alert-error text-sm">
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={form.handleSubmit(onSubmit)} className="card bg-base-200 border border-base-300">
          <div className="card-body p-6 space-y-4">
            <fieldset className="fieldset">
              <legend className="fieldset-legend">Case Title *</legend>
              <input
                type="text"
                className="input input-bordered w-full bg-base-100"
                placeholder="e.g., Appendicitis Hospitalization Claim — Star Health"
                {...form.register('title')}
              />
              {form.formState.errors.title && (
                <p className="text-error text-xs">{form.formState.errors.title.message}</p>
              )}
            </fieldset>

            <div className="grid sm:grid-cols-2 gap-4">
              <fieldset className="fieldset">
                <legend className="fieldset-legend">Insurance Category</legend>
                <select className="select select-bordered w-full bg-base-100" {...form.register('insurance_type')}>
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
                <legend className="fieldset-legend">Explanation Language</legend>
                <select className="select select-bordered w-full bg-base-100" {...form.register('preferred_language')}>
                  <option value="en">English</option>
                  <option value="hi">हिन्दी (Hindi)</option>
                  <option value="te">తెలుగు (Telugu)</option>
                </select>
              </fieldset>
            </div>

            <fieldset className="fieldset">
              <legend className="fieldset-legend">Insurer Name (optional)</legend>
              <input
                type="text"
                className="input input-bordered w-full bg-base-100"
                placeholder="e.g., HDFC ERGO, Star Health, ICICI Lombard"
                {...form.register('insurer_name')}
              />
            </fieldset>

            <div className="grid sm:grid-cols-2 gap-4">
              <fieldset className="fieldset">
                <legend className="fieldset-legend">Policy Number (optional)</legend>
                <input
                  type="text"
                  className="input input-bordered w-full bg-base-100"
                  placeholder="Auto-extracted if left blank"
                  {...form.register('policy_number')}
                />
              </fieldset>
              <fieldset className="fieldset">
                <legend className="fieldset-legend">Claim Number (optional)</legend>
                <input
                  type="text"
                  className="input input-bordered w-full bg-base-100"
                  placeholder="Auto-extracted if left blank"
                  {...form.register('claim_number')}
                />
              </fieldset>
            </div>

            <div className="card-actions justify-end pt-2">
              <button type="submit" disabled={busy} className="btn btn-primary">
                {busy ? 'Creating...' : 'Create Case & Upload Documents'}
              </button>
            </div>
          </div>
        </form>
      </div>
    </AppLayout>
  );
}
