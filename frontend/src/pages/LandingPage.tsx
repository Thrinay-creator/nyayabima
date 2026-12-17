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

export function LandingPage() {
  return (
    <div className="min-h-screen bg-base-100 text-base-content">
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
          <Link to="/dashboard" className="btn btn-ghost btn-xs sm:btn-sm">
            My Cases
          </Link>
          <Link to="/cases/new" className="btn btn-primary btn-xs sm:btn-sm whitespace-nowrap">
            Start Analysis
          </Link>
        </div>
      </header>

      {/* Hero Section */}
      <section className="max-w-6xl mx-auto px-4 md:px-8 py-14 md:py-20">
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35 }}
          className="grid lg:grid-cols-12 gap-10 items-center"
        >
          <div className="lg:col-span-7 space-y-6">
            <div className="badge badge-secondary badge-outline font-medium px-3 py-3">
              Built for Indian Policyholders • 100% Free &amp; Local-First AI
            </div>
            <h1 className="text-3xl md:text-5xl font-bold tracking-tight leading-tight text-neutral">
              Understand Why Your Insurance Claim Was Rejected — and Appeal With Verified Evidence.
            </h1>
            <p className="text-base md:text-lg text-base-content/80 leading-relaxed max-w-2xl">
              NyayaBima compares your insurer’s rejection letter against your actual policy wording using
              Hybrid RAG, highlights supporting and contradicting clauses with page-level citations, and
              drafts a structured appeal letter ready for review.
            </p>
            <div className="flex flex-wrap gap-3 pt-2">
              <Link to="/cases/new" className="btn btn-primary btn-lg gap-2">
                Start Claim Analysis
                <ArrowRight className="w-4 h-4" />
              </Link>
              <Link to="/dashboard" className="btn btn-outline btn-lg">
                View Saved Cases
              </Link>
            </div>
            <div className="flex flex-wrap items-center gap-5 pt-2 text-xs text-base-content/70">
              <span className="flex items-center gap-1.5">
                <Lock className="w-4 h-4 text-primary" />
                Private Document Handling
              </span>
              <span className="flex items-center gap-1.5">
                <CheckCircle2 className="w-4 h-4 text-primary" />
                Independent Citation Verification
              </span>
              <span className="flex items-center gap-1.5">
                <Sparkles className="w-4 h-4 text-primary" />
                English, हिन्दी &amp; తెలుగు
              </span>
            </div>
          </div>

          <div className="lg:col-span-5">
            <div className="card bg-base-200 border border-base-300 shadow-sm">
              <div className="card-body p-6 space-y-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase tracking-wider text-primary">
                    Evidence-First Pipeline
                  </span>
                  <span className="badge badge-success badge-sm">Verified Citations</span>
                </div>
                <div className="space-y-3">
                  <div className="p-3 rounded-box bg-base-100 border border-base-300">
                    <div className="text-xs font-semibold text-error">Insurer Rejection Reason</div>
                    <div className="text-sm mt-1">
                      “Claim repudiated under Clause 4.1 — 36-month Pre-Existing Disease waiting period.”
                    </div>
                  </div>
                  <div className="p-3 rounded-box bg-base-100 border-l-4 border-l-success border border-base-300">
                    <div className="text-xs font-semibold text-success">Supporting Policy Clause Found</div>
                    <div className="text-sm mt-1">
                      Clause 4.2 (Page 11): Emergency hospitalization due to acute onset is covered from Day 1.
                    </div>
                  </div>
                  <div className="p-3 rounded-box bg-base-100 border-l-4 border-l-warning border border-base-300">
                    <div className="text-xs font-semibold text-warning">Missing Evidence Flagged</div>
                    <div className="text-sm mt-1">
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
            <h2 className="text-2xl md:text-3xl font-bold">How NyayaBima Works in 4 Steps</h2>
            <p className="text-sm md:text-base text-base-content/75">
              Designed for clarity, transparency, and strict source grounding.
            </p>
          </div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-5">
            {[
              {
                step: '01',
                title: 'Upload PDFs',
                desc: 'Upload your policy wording and claim rejection letter privately (digital or scanned).',
                icon: <FileText className="w-5 h-5 text-primary" />,
              },
              {
                step: '02',
                title: 'Extract & Index',
                desc: 'PyMuPDF + Tesseract OCR extract clauses, preserving page numbers and headings.',
                icon: <FileSearch className="w-5 h-5 text-primary" />,
              },
              {
                step: '03',
                title: 'Hybrid RAG Analysis',
                desc: 'Semantic + keyword retrieval with reranking compares rejection grounds to policy wording.',
                icon: <Scale className="w-5 h-5 text-primary" />,
              },
              {
                step: '04',
                title: 'Appeal & Escalate',
                desc: 'Edit your cited appeal letter, export PDF, and follow the IRDAI & Ombudsman checklist.',
                icon: <Shield className="w-5 h-5 text-primary" />,
              },
            ].map((item) => (
              <div key={item.step} className="card bg-base-100 border border-base-300">
                <div className="card-body p-5 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="p-2 rounded-lg bg-base-200">{item.icon}</span>
                    <span className="text-xs font-bold text-secondary">STEP {item.step}</span>
                  </div>
                  <h3 className="font-bold text-base">{item.title}</h3>
                  <p className="text-sm text-base-content/75 leading-relaxed">{item.desc}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Supported Categories + Privacy */}
      <section className="max-w-6xl mx-auto px-4 md:px-8 py-14 grid md:grid-cols-2 gap-8 items-start">
        <div className="space-y-4">
          <h2 className="text-2xl font-bold">Supported Insurance Categories</h2>
          <p className="text-sm text-base-content/75">
            Works across major Indian retail insurance policies and TPA rejection letters.
          </p>
          <div className="grid grid-cols-2 gap-3">
            {[
              { label: 'Health Insurance', icon: <HeartPulse className="w-4 h-4 text-primary" /> },
              { label: 'Motor Insurance', icon: <Car className="w-4 h-4 text-primary" /> },
              { label: 'Life & Term Cover', icon: <Umbrella className="w-4 h-4 text-primary" /> },
              { label: 'Travel & Property', icon: <Plane className="w-4 h-4 text-primary" /> },
            ].map((cat) => (
              <div key={cat.label} className="flex items-center gap-2.5 p-3 rounded-box bg-base-200 border border-base-300">
                {cat.icon}
                <span className="text-sm font-medium">{cat.label}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="card bg-base-200 border border-base-300">
          <div className="card-body p-6 space-y-3">
            <div className="flex items-center gap-2 text-primary font-bold">
              <Lock className="w-5 h-5" />
              <span>Privacy, Security &amp; Honest AI Boundaries</span>
            </div>
            <ul className="space-y-2 text-sm text-base-content/80">
              <li>• Documents are stored privately and never exposed via public URLs.</li>
              <li>• Every policy claim is verified against stored document chunks and page numbers.</li>
              <li>• NyayaBima is an AI decision-support tool, not a substitute for legal counsel.</li>
              <li>• You always review, edit, and approve your appeal letter before submission.</li>
            </ul>
          </div>
        </div>
      </section>

      <footer className="footer footer-center p-6 bg-base-200 border-t border-base-300 text-xs text-base-content/70">
        <p>NyayaBima • Free &amp; Open-Source Insurance Claim Appeal Assistant for India</p>
      </footer>
    </div>
  );
}
