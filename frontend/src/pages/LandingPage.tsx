import { Link } from 'react-router-dom';
import { motion } from 'motion/react';
import {
  ArrowRight,
  Car,
  CheckCircle2,
  FileSearch,
  FileText,
  HeartPulse,
  Lock,
  Plane,
  Scale,
  Shield,
  Sparkles,
  Umbrella,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { t } from '../i18n/translations';
import type { LanguageCode } from '../types';

export function LandingPage() {
  const { language, setLanguage } = useAuth();

  return (
    <div className="min-h-screen bg-base-100 text-base-content text-base">
      {/* Top Navbar */}
      <header className="navbar bg-base-100/95 border-b border-base-300 px-3 sm:px-6 md:px-10 sticky top-0 z-20 gap-2">
        <div className="flex-1 min-w-0">
          <Link to="/" className="flex items-center gap-2 font-bold text-lg sm:text-xl text-primary truncate">
            <div className="w-8 h-8 sm:w-9 sm:h-9 rounded-lg bg-primary text-primary-content flex items-center justify-center shrink-0">
              <Scale className="w-4 h-4 sm:w-5 sm:h-5" />
            </div>
            <span className="truncate">NyayaBima</span>
          </Link>
        </div>
        <div className="flex-none flex items-center gap-1.5 sm:gap-2">
          <select
            aria-label="Language"
            className="select select-bordered select-sm bg-base-100 max-w-24 sm:max-w-none"
            value={language}
            onChange={(e) => setLanguage(e.target.value as LanguageCode)}
          >
            <option value="en">EN</option>
            <option value="hi">हिन्दी</option>
            <option value="te">తెలుగు</option>
          </select>
          <Link to="/dashboard" className="btn btn-ghost btn-sm hidden sm:inline-flex">
            {t(language, 'myCases')}
          </Link>
          <Link to="/cases/new" className="btn btn-primary btn-sm whitespace-nowrap">
            {t(language, 'startAnalysis')}
          </Link>
        </div>
      </header>

      <main>
      {/* Hero Section */}
      <section className="max-w-6xl mx-auto px-4 md:px-8 py-12 md:py-20">
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35 }}
          className="grid lg:grid-cols-12 gap-10 items-center"
        >
          <div className="lg:col-span-7 space-y-6">
            <div className="badge badge-secondary badge-outline h-auto py-1.5 px-3 text-sm font-medium leading-snug text-center">
              {t(language, 'heroBadge')}
            </div>
            <h1 className="font-bold tracking-tight text-neutral">
              {t(language, 'heroTitle')}
            </h1>
            <p className="nb-prose text-base-content/85">
              {t(language, 'heroSubtitle')}
            </p>
            <div className="flex flex-wrap gap-3 pt-2">
              <Link to="/cases/new" className="btn btn-primary btn-lg gap-2">
                {t(language, 'startClaimAnalysis')}
                <ArrowRight className="w-4 h-4" />
              </Link>
              <Link to="/dashboard" className="btn btn-outline btn-lg">
                {t(language, 'viewSavedCases')}
              </Link>
            </div>
            <div className="flex flex-wrap items-center gap-5 pt-2 nb-meta text-base-content/75">
              <span className="flex items-center gap-1.5">
                <Lock className="w-4 h-4 text-primary" />
                {t(language, 'privateDocHandling')}
              </span>
              <span className="flex items-center gap-1.5">
                <CheckCircle2 className="w-4 h-4 text-primary" />
                {t(language, 'independentCitationVerif')}
              </span>
              <span className="flex items-center gap-1.5">
                <Sparkles className="w-4 h-4 text-primary" />
                {t(language, 'multilingualBadge')}
              </span>
            </div>
          </div>

          <div className="lg:col-span-5">
            <div className="card bg-base-200 border border-base-300 shadow-sm">
              <div className="card-body p-6 space-y-4">
                <div className="flex items-center justify-between">
                  <span className="nb-meta font-semibold uppercase tracking-wider text-primary">
                    Evidence-First Pipeline
                  </span>
                  <span className="badge badge-success badge-sm">{t(language, 'verified')}</span>
                </div>
                <div className="space-y-3">
                  <div className="p-3.5 rounded-box bg-base-100 border border-base-300">
                    <div className="nb-meta font-semibold text-error">Insurer Rejection Reason</div>
                    <div className="text-base mt-1">
                      “Claim repudiated under Clause 4.1 — 36-month Pre-Existing Disease waiting period.”
                    </div>
                  </div>
                  <div className="p-3.5 rounded-box bg-base-100 border-l-4 border-l-success border border-base-300">
                    <div className="nb-meta font-semibold text-success">Supporting Policy Clause Found</div>
                    <div className="text-base mt-1">
                      Clause 4.2 (Page 11): Emergency hospitalization due to acute onset is covered from Day 1.
                    </div>
                  </div>
                  <div className="p-3.5 rounded-box bg-base-100 border-l-4 border-l-warning border border-base-300">
                    <div className="nb-meta font-semibold text-warning">Missing Evidence Flagged</div>
                    <div className="text-base mt-1">
                      Attending doctor’s certificate confirming no prior diagnosis before policy inception.
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </motion.div>
      </section>

      {/* Four-Step Workflow */}
      <section className="bg-base-200 border-y border-base-300 py-14">
        <div className="max-w-6xl mx-auto px-4 md:px-8 space-y-8">
          <div className="text-center max-w-2xl mx-auto space-y-2">
            <h2 className="font-bold">{t(language, 'howItWorksTitle')}</h2>
            <p className="text-base text-base-content/80">
              {t(language, 'howItWorksSubtitle')}
            </p>
          </div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-5">
            {[
              { step: '01', title: t(language, 'step1Title'), desc: t(language, 'step1Desc'), icon: <FileText className="w-5 h-5 text-primary" /> },
              { step: '02', title: t(language, 'step2Title'), desc: t(language, 'step2Desc'), icon: <FileSearch className="w-5 h-5 text-primary" /> },
              { step: '03', title: t(language, 'step3Title'), desc: t(language, 'step3Desc'), icon: <Scale className="w-5 h-5 text-primary" /> },
              { step: '04', title: t(language, 'step4Title'), desc: t(language, 'step4Desc'), icon: <Shield className="w-5 h-5 text-primary" /> },
            ].map((item) => (
              <div key={item.step} className="card bg-base-100 border border-base-300">
                <div className="card-body p-5 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="p-2 rounded-lg bg-base-200">{item.icon}</span>
                    <span className="nb-meta font-bold text-secondary">STEP {item.step}</span>
                  </div>
                  <h3 className="font-bold">{item.title}</h3>
                  <p className="text-base text-base-content/80 leading-relaxed">{item.desc}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Supported Categories + Privacy */}
      <section className="max-w-6xl mx-auto px-4 md:px-8 py-14 grid md:grid-cols-2 gap-8 items-start">
        <div className="space-y-4">
          <h2 className="font-bold">{t(language, 'supportedCategoriesTitle')}</h2>
          <p className="text-base text-base-content/80">
            {t(language, 'supportedCategoriesDesc')}
          </p>
          <div className="grid grid-cols-2 gap-3">
            {[
              { label: 'Health Insurance', icon: <HeartPulse className="w-4 h-4 text-primary" /> },
              { label: 'Motor Insurance', icon: <Car className="w-4 h-4 text-primary" /> },
              { label: 'Life & Term Cover', icon: <Umbrella className="w-4 h-4 text-primary" /> },
              { label: 'Travel & Property', icon: <Plane className="w-4 h-4 text-primary" /> },
            ].map((cat) => (
              <div key={cat.label} className="flex items-center gap-2.5 p-3.5 rounded-box bg-base-200 border border-base-300">
                {cat.icon}
                <span className="text-base font-medium">{cat.label}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="card bg-base-200 border border-base-300">
          <div className="card-body p-6 space-y-3">
            <div className="flex items-center gap-2 text-primary font-bold text-lg">
              <Lock className="w-5 h-5" />
              <span>{t(language, 'privacyBoundariesTitle')}</span>
            </div>
            <ul className="space-y-2 text-base text-base-content/85">
              <li>• Documents are stored privately and never exposed via public URLs.</li>
              <li>• Every policy claim is verified against stored document chunks and page numbers.</li>
              <li>• NyayaBima is an AI decision-support tool, not a substitute for legal counsel.</li>
              <li>• You always review, edit, and approve your appeal letter before submission.</li>
            </ul>
          </div>
        </div>
      </section>
      </main>

      <footer className="footer footer-center p-6 bg-base-200 border-t border-base-300 nb-meta text-base-content/75">
        <p>{t(language, 'footerText')}</p>
      </footer>
    </div>
  );
}
