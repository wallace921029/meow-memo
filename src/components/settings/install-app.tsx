import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ChevronDown, Download } from "lucide-react";
import { promptInstall, useInstallState } from "@/lib/install";

export function InstallApp() {
  const { t } = useTranslation();
  const state = useInstallState();
  const [expanded, setExpanded] = useState(false);
  if (state === "installed") return null;

  const ios =
    /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const android = /Android/i.test(navigator.userAgent);
  const ready = state === "ready";
  async function install() {
    if (!ready) {
      setExpanded((v) => !v);
      return;
    }
    try {
      const result = await promptInstall();
      setExpanded(result?.outcome !== "accepted");
    } catch {
      setExpanded(true);
    }
  }
  return (
    <section className="overflow-hidden rounded-2xl border border-border/60 bg-card/80">
      <button
        type="button"
        onClick={() => void install()}
        aria-expanded={ready ? undefined : expanded}
        className="flex w-full items-center gap-3 p-4 text-left hover:bg-accent/40"
      >
        <img src="/icons/apple-touch-icon.png" alt="" width={44} height={44} className="rounded-xl" />
        <span className="flex-1">
          <span className="block text-sm font-semibold">
            {t(ready ? "install.install" : "install.add")}
          </span>
          <span className="mt-1 block text-xs text-muted-foreground">{t("install.hint")}</span>
        </span>
        {ready ? (
          <Download className="size-5 text-primary" />
        ) : (
          <ChevronDown className={`size-4 text-muted-foreground ${expanded ? "rotate-180" : ""}`} />
        )}
      </button>
      {expanded && (
        <div className="space-y-2 border-t border-border/60 px-4 py-3 text-sm leading-6">
          {!window.isSecureContext && (
            <p className="text-amber-700 dark:text-amber-300">{t("install.https")}</p>
          )}
          <p>{t(ios ? "install.ios" : android ? "install.android" : "install.desktop")}</p>
          <p className="text-xs text-muted-foreground">{t("install.shortcuts")}</p>
        </div>
      )}
    </section>
  );
}
