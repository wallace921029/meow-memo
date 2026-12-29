import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import { zhCN } from "./locales/zh-CN";
import { en } from "./locales/en";

export type LanguagePreference = "system" | "zh-CN" | "en";
export type ResolvedLanguage = "zh-CN" | "en";

export const LANGUAGE_STORAGE_KEY = "meow_memo_language";

export function detectSystemLanguage(): ResolvedLanguage {
  if (typeof navigator === "undefined") return "zh-CN";
  const candidates =
    Array.isArray(navigator.languages) && navigator.languages.length > 0
      ? navigator.languages
      : [navigator.language];
  for (const lang of candidates) {
    if (!lang) continue;
    const normalized = lang.toLowerCase();
    if (normalized.startsWith("zh")) return "zh-CN";
    if (normalized.startsWith("en")) return "en";
  }
  return "en";
}

export function readStoredLanguagePreference(): LanguagePreference {
  if (typeof window === "undefined") return "system";
  try {
    const saved = localStorage.getItem(LANGUAGE_STORAGE_KEY);
    if (saved === "system" || saved === "zh-CN" || saved === "en") {
      return saved;
    }
  } catch {
    // ignore storage errors
  }
  return "system";
}

export function resolveLanguage(pref: LanguagePreference): ResolvedLanguage {
  return pref === "system" ? detectSystemLanguage() : pref;
}

const initialLanguage = resolveLanguage(readStoredLanguagePreference());

void i18n.use(initReactI18next).init({
  resources: {
    "zh-CN": { translation: zhCN },
    en: { translation: en },
  },
  lng: initialLanguage,
  fallbackLng: "zh-CN",
  interpolation: {
    escapeValue: false,
  },
});

if (typeof document !== "undefined") {
  document.documentElement.lang = initialLanguage;
  document.title = i18n.t("common.appTitle");
}

export default i18n;
