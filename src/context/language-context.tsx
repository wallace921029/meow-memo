import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import i18n, {
  LANGUAGE_STORAGE_KEY,
  detectSystemLanguage,
  readStoredLanguagePreference,
  type LanguagePreference,
  type ResolvedLanguage,
} from "@/i18n";

interface LanguageContextValue {
  language: LanguagePreference;
  resolvedLanguage: ResolvedLanguage;
  setLanguage: (next: LanguagePreference) => void;
}

const LanguageContext = createContext<LanguageContextValue | null>(null);

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguageState] = useState<LanguagePreference>(readStoredLanguagePreference);
  const [systemLang, setSystemLang] = useState<ResolvedLanguage>(detectSystemLanguage);

  const resolvedLanguage: ResolvedLanguage = language === "system" ? systemLang : language;

  useEffect(() => {
    const onLanguageChange = () => {
      setSystemLang(detectSystemLanguage());
    };
    window.addEventListener("languagechange", onLanguageChange);
    return () => window.removeEventListener("languagechange", onLanguageChange);
  }, []);

  useEffect(() => {
    if (i18n.language !== resolvedLanguage) {
      void i18n.changeLanguage(resolvedLanguage);
    }
    document.documentElement.lang = resolvedLanguage;
    document.title = i18n.t("common.appTitle", { lng: resolvedLanguage });
  }, [resolvedLanguage]);

  const setLanguage = useCallback((next: LanguagePreference) => {
    setLanguageState(next);
    try {
      localStorage.setItem(LANGUAGE_STORAGE_KEY, next);
    } catch {
      // ignore storage errors
    }
  }, []);

  const value = useMemo(
    () => ({ language, resolvedLanguage, setLanguage }),
    [language, resolvedLanguage, setLanguage],
  );

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}

export function useLanguage() {
  const ctx = useContext(LanguageContext);
  if (!ctx) {
    throw new Error("useLanguage must be used within LanguageProvider");
  }
  return ctx;
}
