import { useTranslation } from "react-i18next";
import { motion } from "motion/react";
import { Globe, Monitor, Moon, Sun } from "lucide-react";
import { useLanguage } from "@/context/language-context";
import { useTheme } from "@/context/theme-context";
import { SPRING_SNAPPY } from "@/lib/motion";
import type { LanguagePreference } from "@/i18n";

export default function AppearancePage() {
  const { t } = useTranslation();
  const { theme, setTheme } = useTheme();
  const { language, setLanguage } = useLanguage();

  const languageCards: Array<{
    value: LanguagePreference;
    title: string;
    desc: string;
    badge: string;
  }> = [
    {
      value: "system",
      title: t("language.system"),
      desc: t("language.systemDesc"),
      badge: "Auto",
    },
    {
      value: "zh-CN",
      title: t("language.zhCN"),
      desc: t("language.zhCNDesc"),
      badge: "中",
    },
    {
      value: "en",
      title: t("language.en"),
      desc: t("language.enDesc"),
      badge: "EN",
    },
  ];

  return (
    <div className="space-y-8">
      <div className="space-y-5">
        <div>
          <h2 className="text-base font-semibold">{t("theme.sectionTitle")}</h2>
          <p className="mt-1 text-xs text-muted-foreground">{t("theme.sectionDesc")}</p>
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <motion.button
            type="button"
            whileHover={{ y: -2 }}
            whileTap={{ scale: 0.985 }}
            transition={SPRING_SNAPPY}
            onClick={() => setTheme("system")}
            className={`flex flex-col gap-3 rounded-2xl border p-3.5 text-left transition-colors ${
              theme === "system"
                ? "border-primary bg-accent/40 ring-2 ring-primary/20"
                : "border-border bg-secondary/60 hover:border-primary/40"
            }`}
          >
            <div className="flex h-22 w-full overflow-hidden rounded-xl border border-border">
              <div className="flex w-1/2 flex-col gap-1.5 bg-[#f3f2f7] p-2">
                <div className="h-2 w-7 rounded bg-[#6c5ce7]" />
                <div className="flex-1 rounded-md bg-white p-1.5 shadow-2xs">
                  <div className="h-1.5 w-8 rounded bg-black/15" />
                  <div className="mt-1 h-1.5 w-full rounded bg-black/8" />
                </div>
              </div>
              <div className="flex w-1/2 flex-col gap-1.5 bg-[#09090b] p-2">
                <div className="h-2 w-7 rounded bg-[#8b7cf6]" />
                <div className="flex-1 rounded-md bg-[#131316] p-1.5">
                  <div className="h-1.5 w-8 rounded bg-white/20" />
                  <div className="mt-1 h-1.5 w-full rounded bg-white/10" />
                </div>
              </div>
            </div>
            <div className="flex items-center justify-between gap-1">
              <div className="flex items-center gap-1.5 text-xs font-semibold">
                <Monitor className="size-3.5 text-primary" />
                {t("theme.system")}
              </div>
              {theme === "system" && (
                <span className="rounded-full bg-primary px-2 py-0.5 text-[10px] font-semibold text-primary-foreground">
                  {t("common.current")}
                </span>
              )}
            </div>
          </motion.button>

          <motion.button
            type="button"
            whileHover={{ y: -2 }}
            whileTap={{ scale: 0.985 }}
            transition={SPRING_SNAPPY}
            onClick={() => setTheme("light")}
            className={`flex flex-col gap-3 rounded-2xl border p-3.5 text-left transition-colors ${
              theme === "light"
                ? "border-primary bg-accent/40 ring-2 ring-primary/20"
                : "border-border bg-secondary/60 hover:border-primary/40"
            }`}
          >
            <div className="flex h-22 w-full gap-1.5 rounded-xl border border-black/8 bg-[#f3f2f7] p-2">
              <div className="w-10 space-y-1.5 rounded-lg p-1">
                <div className="h-2 w-7 rounded bg-[#6c5ce7]" />
                <div className="h-1.5 w-8 rounded bg-black/10" />
                <div className="h-1.5 w-6 rounded bg-black/10" />
              </div>
              <div className="flex-1 space-y-1.5 rounded-lg bg-white p-2 shadow-2xs">
                <div className="h-2 w-12 rounded bg-black/15" />
                <div className="h-1.5 w-full rounded bg-black/8" />
                <div className="h-1.5 w-3/4 rounded bg-black/8" />
              </div>
            </div>
            <div className="flex items-center justify-between gap-1">
              <div className="flex items-center gap-1.5 text-xs font-semibold">
                <Sun className="size-3.5 text-primary" />
                {t("theme.lightMode")}
              </div>
              {theme === "light" && (
                <span className="rounded-full bg-primary px-2 py-0.5 text-[10px] font-semibold text-primary-foreground">
                  {t("common.current")}
                </span>
              )}
            </div>
          </motion.button>

          <motion.button
            type="button"
            whileHover={{ y: -2 }}
            whileTap={{ scale: 0.985 }}
            transition={SPRING_SNAPPY}
            onClick={() => setTheme("dark")}
            className={`flex flex-col gap-3 rounded-2xl border p-3.5 text-left transition-colors ${
              theme === "dark"
                ? "border-primary bg-accent/40 ring-2 ring-primary/20"
                : "border-border bg-secondary/60 hover:border-primary/40"
            }`}
          >
            <div className="flex h-22 w-full gap-1.5 rounded-xl border border-white/10 bg-[#09090b] p-2">
              <div className="w-10 space-y-1.5 rounded-lg p-1">
                <div className="h-2 w-7 rounded bg-[#8b7cf6]" />
                <div className="h-1.5 w-8 rounded bg-white/12" />
                <div className="h-1.5 w-6 rounded bg-white/12" />
              </div>
              <div className="flex-1 space-y-1.5 rounded-lg bg-[#131316] p-2">
                <div className="h-2 w-12 rounded bg-white/20" />
                <div className="h-1.5 w-full rounded bg-white/10" />
                <div className="h-1.5 w-3/4 rounded bg-white/10" />
              </div>
            </div>
            <div className="flex items-center justify-between gap-1">
              <div className="flex items-center gap-1.5 text-xs font-semibold">
                <Moon className="size-3.5 text-primary" />
                {t("theme.darkMode")}
              </div>
              {theme === "dark" && (
                <span className="rounded-full bg-primary px-2 py-0.5 text-[10px] font-semibold text-primary-foreground">
                  {t("common.current")}
                </span>
              )}
            </div>
          </motion.button>
        </div>
      </div>

      {/* Language 3-Card Selector */}
      <div className="space-y-5 border-t border-border/60 pt-6">
        <div>
          <h2 className="text-base font-semibold">{t("language.sectionTitle")}</h2>
          <p className="mt-1 text-xs text-muted-foreground">{t("language.sectionDesc")}</p>
        </div>

        <div className="grid gap-3.5 sm:grid-cols-3">
          {languageCards.map((card) => {
            const active = language === card.value;
            return (
              <motion.button
                key={card.value}
                type="button"
                whileHover={{ y: -2 }}
                whileTap={{ scale: 0.985 }}
                transition={SPRING_SNAPPY}
                onClick={() => setLanguage(card.value)}
                className={`flex flex-col gap-2.5 rounded-2xl border p-4 text-left transition-colors ${
                  active
                    ? "border-primary bg-accent/40 ring-2 ring-primary/20"
                    : "border-border bg-secondary/60 hover:border-primary/40"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex size-8 items-center justify-center rounded-xl bg-accent text-xs font-bold text-accent-foreground">
                    {card.value === "system" ? (
                      <Globe className="size-4 text-primary" />
                    ) : (
                      card.badge
                    )}
                  </span>
                  {active && (
                    <span className="rounded-full bg-primary px-2 py-0.5 text-[10px] font-semibold text-primary-foreground">
                      {t("common.current")}
                    </span>
                  )}
                </div>
                <div>
                  <div className="text-xs font-semibold">{card.title}</div>
                  <div className="mt-0.5 text-[11px] text-muted-foreground">
                    {card.desc}
                  </div>
                </div>
              </motion.button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
