import React from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  FilePlus2,
  LayoutDashboard,
  Menu,
  Moon,
  Scale,
  ShieldCheck,
  Sun,
  Trash2,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { t } from '../i18n/translations';
import type { LanguageCode } from '../types';

export function AppLayout({ children }: { children: React.ReactNode }) {
  const { session, theme, toggleTheme, language, setLanguage, deleteAllSessionData } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  const handleDeleteAll = async () => {
    if (!confirm(t(language, 'confirmDeleteAll'))) return;
    await deleteAllSessionData();
    navigate('/');
  };

  return (
    <div className="drawer lg:drawer-open min-h-screen bg-base-100">
      <input id="nyayabima-drawer" type="checkbox" className="drawer-toggle" />

      <div className="drawer-content flex flex-col">
        {/* Top Navbar */}
        <header className="navbar bg-base-100 border-b border-base-300 px-3 sm:px-5 sticky top-0 z-20 gap-2">
          <div className="flex-none lg:hidden">
            <label htmlFor="nyayabima-drawer" aria-label="open sidebar" className="btn btn-square btn-sm btn-ghost">
              <Menu className="w-5 h-5" />
            </label>
          </div>
          <div className="flex-1 min-w-0 flex items-center gap-2">
            <Link to="/dashboard" className="lg:hidden flex items-center gap-1.5 font-bold text-primary truncate">
              <Scale className="w-4 h-4 shrink-0" />
              <span className="truncate">NyayaBima</span>
            </Link>
            <span className="hidden sm:inline-flex badge badge-ghost badge-md">
              {t(language, 'anonymousSession')} • {session ? `${session.retention_days}-${t(language, 'dayRetention')}` : '...'}
            </span>
          </div>
          <div className="flex-none flex items-center gap-1.5 sm:gap-2">
            <select
              aria-label="Explanation language"
              className="select select-bordered select-sm bg-base-100 max-w-28 sm:max-w-none"
              value={language}
              onChange={(e) => setLanguage(e.target.value as LanguageCode)}
            >
              <option value="en">English</option>
              <option value="hi">हिन्दी (Hindi)</option>
              <option value="te">తెలుగు (Telugu)</option>
            </select>
            <button
              type="button"
              onClick={toggleTheme}
              className="btn btn-ghost btn-sm btn-square"
              aria-label="Toggle theme"
              title="Toggle light/dark theme"
            >
              {theme === 'nyayabima' ? <Moon className="w-4 h-4" /> : <Sun className="w-4 h-4" />}
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 md:p-6 lg:p-8 max-w-7xl w-full mx-auto text-base">{children}</main>
      </div>

      {/* Sidebar Drawer */}
      <div className="drawer-side z-30">
        <label htmlFor="nyayabima-drawer" aria-label="close sidebar" className="drawer-overlay" />
        <aside className="bg-base-200 border-r border-base-300 w-72 min-h-full flex flex-col justify-between p-4">
          <div>
            <Link to="/" className="flex items-center gap-2.5 px-2 py-3 mb-4">
              <div className="w-9 h-9 rounded-lg bg-primary text-primary-content flex items-center justify-center">
                <Scale className="w-5 h-5" />
              </div>
              <div>
                <div className="font-bold text-lg leading-tight text-primary">NyayaBima</div>
                <div className="nb-meta text-base-content/70">{t(language, 'appTagline')}</div>
              </div>
            </Link>

            <ul className="menu menu-md gap-1.5 w-full p-0 text-base">
              <li>
                <Link
                  to="/dashboard"
                  className={location.pathname === '/dashboard' ? 'active font-semibold' : ''}
                >
                  <LayoutDashboard className="w-4 h-4" />
                  {t(language, 'myCases')}
                </Link>
              </li>
              <li>
                <Link
                  to="/cases/new"
                  className={location.pathname === '/cases/new' ? 'active font-semibold' : ''}
                >
                  <FilePlus2 className="w-4 h-4" />
                  {t(language, 'newClaimAppeal')}
                </Link>
              </li>
            </ul>

            <div className="mt-6 p-3.5 rounded-box bg-base-100 border border-base-300 nb-meta space-y-1.5">
              <div className="flex items-center gap-1.5 font-semibold text-primary">
                <ShieldCheck className="w-4 h-4" />
                <span>{t(language, 'consentGatedRag')}</span>
              </div>
              <p className="text-base-content/80 leading-relaxed">
                {t(language, 'sidebarPrivacyNote')}
              </p>
            </div>
          </div>

          <div className="border-t border-base-300 pt-4 space-y-2">
            {session && (
              <div className="px-2 nb-meta text-base-content/75">
                {t(language, 'aiRequests')}: {session.ai_requests_used}/{session.max_ai_requests}
              </div>
            )}
            <button
              type="button"
              onClick={handleDeleteAll}
              className="btn btn-ghost btn-sm text-error w-full justify-start gap-2"
            >
              <Trash2 className="w-4 h-4" />
              {t(language, 'deleteAllMyData')}
            </button>
          </div>
        </aside>
      </div>
    </div>
  );
}
