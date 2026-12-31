import { createContext, useContext } from "react";
import type { LanguagePreference, ResolvedLanguage } from "@/i18n";

export interface LanguageContextValue {
  language: LanguagePreference;
  resolvedLanguage: ResolvedLanguage;
  setLanguage: (next: LanguagePreference) => void;
}

export const LanguageContext = createContext<LanguageContextValue | null>(null);

export function useLanguage() {
  const ctx = useContext(LanguageContext);
  if (!ctx) {
    throw new Error("useLanguage must be used within LanguageProvider");
  }
  return ctx;
}
