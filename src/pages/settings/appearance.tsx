import { InstallApp } from "@/components/settings/install-app";
import { useTranslation } from "react-i18next";
import { motion } from "motion/react";
import { ArrowDown, ArrowUp, CircleUserRound, Globe, Monitor, Moon, RotateCcw, Smartphone, Sun } from "lucide-react";
import { useLanguage } from "@/context/language-context";
import { useTheme } from "@/context/theme-context";
import {
  ALL_DOCK_MODULES,
  MAX_DOCK_MODULES,
  MIN_DOCK_MODULES,
  useMobileDockModules,
} from "@/lib/mobile-dock";
import { SPRING_SNAPPY } from "@/lib/motion";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import type { LanguagePreference } from "@/i18n";

export default function AppearancePage() {
  const { t } = useTranslation();
  const { theme, setTheme } = useTheme();
  const { language, setLanguage } = useLanguage();
  const { moduleIds, items: dockItems, toggleModule, moveModule, reset } = useMobileDockModules();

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
      <InstallApp />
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

      {/* Mobile Bottom Dock Customizer */}
      <div className="space-y-4 border-t border-border/60 pt-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold">
              <Smartphone className="size-4 text-primary" />
              {t("wiki.dockSectionTitle")}
            </h2>
            <p className="mt-1 text-xs leading-5 text-muted-foreground">
              {t("wiki.dockSectionDesc")}
            </p>
          </div>
          <Button
            size="sm"
            variant="outline"
            className="h-8 shrink-0 rounded-xl text-xs"
            onClick={reset}
          >
            <RotateCcw className="size-3.5" />
            {t("wiki.dockReset")}
          </Button>
        </div>

        {/* Live Dock Preview */}
        <div className="rounded-2xl border border-border/70 bg-secondary/45 p-3">
          <div className="mb-2 flex items-center justify-between px-1 text-[11px] text-muted-foreground">
            <span>
              {t("wiki.dockLimitHint", { count: moduleIds.length, max: MAX_DOCK_MODULES })}
            </span>
          </div>
          <div className="mx-auto flex max-w-sm items-center justify-around rounded-2xl border border-border/80 bg-card/95 px-2 py-2 shadow-xs">
            {dockItems.map(({ id, labelKey, icon: Icon }) => (
              <div
                key={id}
                className="flex flex-1 flex-col items-center gap-0.5 text-[10px] font-medium text-foreground/85"
              >
                <Icon className="size-4 text-primary" />
                <span className="truncate">{t(labelKey)}</span>
              </div>
            ))}
            <div className="flex flex-1 flex-col items-center gap-0.5 text-[10px] font-medium text-muted-foreground">
              <CircleUserRound className="size-4" />
              <span className="truncate">{t("nav.me")}</span>
            </div>
          </div>
        </div>

        {/* Module Toggles & Order */}
        <div className="divide-y divide-border/60 overflow-hidden rounded-2xl border border-border/70 bg-card/70">
          {[
            ...moduleIds
              .map((id) => ALL_DOCK_MODULES.find((m) => m.id === id))
              .filter((m): m is (typeof ALL_DOCK_MODULES)[number] => Boolean(m)),
            ...ALL_DOCK_MODULES.filter((m) => !moduleIds.includes(m.id)),
          ].map((mod) => {
            const Icon = mod.icon;
            const enabledIdx = moduleIds.indexOf(mod.id);
            const enabled = enabledIdx !== -1;
            const disableToggle =
              (enabled && moduleIds.length <= MIN_DOCK_MODULES) ||
              (!enabled && moduleIds.length >= MAX_DOCK_MODULES);
            return (
              <div key={mod.id} className="flex items-center gap-3 px-4 py-2.5">
                <span
                  className={`grid size-8 shrink-0 place-items-center rounded-[10px] ${
                    enabled
                      ? "bg-primary/12 text-primary"
                      : "bg-muted text-muted-foreground"
                  }`}
                >
                  <Icon className="size-4" />
                </span>
                <span className="min-w-0 flex-1 text-sm font-medium">{t(mod.labelKey)}</span>
                {enabled && (
                  <div className="flex items-center gap-0.5">
                    <Button
                      size="icon-sm"
                      variant="ghost"
                      className="size-7 rounded-lg text-muted-foreground"
                      disabled={enabledIdx === 0}
                      onClick={() => moveModule(mod.id, -1)}
                      aria-label="Move up"
                    >
                      <ArrowUp className="size-3.5" />
                    </Button>
                    <Button
                      size="icon-sm"
                      variant="ghost"
                      className="size-7 rounded-lg text-muted-foreground"
                      disabled={enabledIdx === moduleIds.length - 1}
                      onClick={() => moveModule(mod.id, 1)}
                      aria-label="Move down"
                    >
                      <ArrowDown className="size-3.5" />
                    </Button>
                  </div>
                )}
                <Switch
                  checked={enabled}
                  disabled={disableToggle}
                  onCheckedChange={() => toggleModule(mod.id)}
                  aria-label={t(mod.labelKey)}
                />
              </div>
            );
          })}

          <div className="flex items-center gap-3 bg-muted/25 px-4 py-2.5">
            <span className="grid size-8 shrink-0 place-items-center rounded-[10px] bg-muted text-muted-foreground">
              <CircleUserRound className="size-4" />
            </span>
            <div className="min-w-0 flex-1">
              <div className="text-sm font-medium">{t("nav.me")}</div>
              <div className="text-[11px] text-muted-foreground">{t("wiki.dockFixedMe")}</div>
            </div>
            <Switch checked disabled aria-label={t("nav.me")} />
          </div>
        </div>
      </div>
    </div>
  );
}
