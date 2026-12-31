import { useTranslation } from "react-i18next";
import { Globe } from "lucide-react";
import { cn } from "@/lib/utils";
import type { LlmProvider } from "@/types/api";
import { searchNeedsActivation } from "./llm-providers";

/** Tells whether the key of the model is all a provider needs to search the web. */
export function WebSearchBadge({
  provider,
  supported,
  className,
}: {
  provider: LlmProvider;
  /** The providers that search the web with the key of the model. */
  supported: LlmProvider[];
  className?: string;
}) {
  const { t } = useTranslation();
  const searches = supported.includes(provider);
  const activation = searches && searchNeedsActivation(provider);
  return (
    <span
      className={cn(
        "inline-flex h-5 shrink-0 items-center gap-1 rounded-md px-1.5 text-[10.5px] font-medium whitespace-nowrap",
        !searches
          ? "bg-muted text-muted-foreground"
          : activation
            ? "bg-amber-500/12 text-amber-700 dark:text-amber-300"
            : "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300",
        className,
      )}
    >
      {searches && <Globe className="size-3" />}
      {!searches
        ? t("llm.webSearchNo")
        : activation
          ? t("llm.webSearchActivate")
          : t("llm.webSearchYes")}
    </span>
  );
}
