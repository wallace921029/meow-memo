import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Sparkles } from "lucide-react";
import { cn } from "cn";
import type { EmbeddingItemStatus } from "@/types/api";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";

export function EmbeddingBadge({
  status,
  hint,
  side = "top",
  className,
  fallback = null,
}: {
  status?: EmbeddingItemStatus;
  hint?: string;
  side?: "top" | "bottom" | "left" | "right";
  className?: string;
  /** Shown in its place while there is no status, such as the icon of a list row. */
  fallback?: ReactNode;
}) {
  const { t } = useTranslation();
  if (!status || status === "disabled") return fallback;

  const indexed = status === "indexed";
  const label = indexed ? t("embedding.itemIndexed") : t("embedding.itemPending");
  const tooltip = hint ?? (indexed ? t("embedding.itemIndexedHint") : t("embedding.itemPendingHint"));

  return (
    <SimpleTooltip content={tooltip} side={side}>
      <span
        role="img"
        aria-label={label}
        className={cn(
          "inline-flex size-4 shrink-0 items-center justify-center",
          indexed
            ? "text-cyan-600 dark:text-cyan-400"
            : "text-amber-500/85 dark:text-amber-400/85",
          className,
        )}
      >
        <Sparkles
          className={cn("size-3.5", indexed ? "fill-cyan-500/20" : "")}
          strokeWidth={indexed ? 2.1 : 1.8}
        />
      </span>
    </SimpleTooltip>
  );
}
