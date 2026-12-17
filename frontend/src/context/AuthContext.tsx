import React, { createContext, useContext, useEffect, useState } from 'react';
import { api } from '../api/client';
import type { LanguageCode, SessionInfo } from '../types';

interface SessionContextValue {
  session: SessionInfo | null;
  loading: boolean;
  theme: 'nyayabima' | 'nyayabima-dark';
  language: LanguageCode;
  setLanguage: (lang: LanguageCode) => void;
  toggleTheme: () => void;
  reloadSession: () => Promise<void>;
  deleteAllSessionData: () => Promise<void>;
}

const SessionContext = createContext<SessionContextValue | undefined>(undefined);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [theme, setTheme] = useState<'nyayabima' | 'nyayabima-dark'>(() => {
    const saved = localStorage.getItem('nyayabima_theme');
    return saved === 'nyayabima-dark' ? 'nyayabima-dark' : 'nyayabima';
  });
  const [language, setLanguage] = useState<LanguageCode>(() => {
    const saved = localStorage.getItem('nyayabima_lang');
    return saved === 'hi' || saved === 'te' ? saved : 'en';
  });

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem('nyayabima_theme', theme);
  }, [theme]);

  useEffect(() => {
    localStorage.setItem('nyayabima_lang', language);
  }, [language]);

  const reloadSession = async () => {
    const s = await api.initSession();
    setSession(s);
  };

  useEffect(() => {
    api
      .initSession()
      .then((s) => setSession(s))
      .catch(() => setSession(null))
      .finally(() => setLoading(false));
  }, []);

  const deleteAllSessionData = async () => {
    await api.deleteSession();
    const fresh = await api.initSession();
    setSession(fresh);
  };

  const toggleTheme = () => {
    setTheme((prev) => (prev === 'nyayabima' ? 'nyayabima-dark' : 'nyayabima'));
  };

  return (
    <SessionContext.Provider
      value={{
        session,
        loading,
        theme,
        language,
        setLanguage,
        toggleTheme,
        reloadSession,
        deleteAllSessionData,
      }}
    >
      {children}
    </SessionContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error('useAuth must be used inside SessionProvider');
  return ctx;
}
