import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "@/components/ui/toast";

declare const __MEOW_BUILD_ID__: string;

export function UpdateNotice() {
  const { t } = useTranslation();
  const notified = useRef(false);
  useEffect(() => {
    const controller = new AbortController();
    let checking = false;
    async function check() {
      if (checking || notified.current || document.hidden) return;
      checking = true;
      try {
        const response = await fetch("/version.json", {
          cache: "no-store",
          credentials: "omit",
          signal: controller.signal,
        });
        if (!response.ok) return;
        const { buildId } = await response.json();
        if (
          !buildId ||
          typeof buildId !== "string" ||
          buildId === __MEOW_BUILD_ID__ ||
          controller.signal.aborted
        )
          return;
        notified.current = true;
        toast.add({
          title: t("install.update"),
          description: t("install.saveFirst"),
          type: "info",
          timeout: 0,
          actionProps: { children: t("common.refresh"), onClick: () => window.location.reload() },
        });
      } catch {
        // An unavailable version endpoint must never interrupt editing.
      } finally {
        checking = false;
      }
    }
    void check();
    const timer = window.setInterval(check, 30 * 60 * 1000);
    document.addEventListener("visibilitychange", check);
    window.addEventListener("online", check);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
      window.removeEventListener("online", check);
    };
  }, [t]);
  return null;
}
