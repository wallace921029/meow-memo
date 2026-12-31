import { useTranslation } from "react-i18next";
import { AlertCircle } from "lucide-react";
import type { KnowledgeDocument } from "@/types/api";
import { EmbeddingBadge } from "@/components/ui/embedding-badge";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { Spinner } from "@/components/ui/spinner";

export function isProcessing(document: KnowledgeDocument): boolean {
  return ["pending", "parsing", "indexing"].includes(document.status);
}

/** Passages that could have a vector but do not. `semantic`: a model is in use. */
export function missingVectors(document: KnowledgeDocument, semantic: boolean): number {
  if (!semantic || document.status !== "ready") return 0;
  return document.passage_count - document.indexed_count;
}

/** Inline title-row status indicator: spinner while processing, unified 14px icon for failed / vectorized. */
export function DocumentStatus({
  document,
  semantic,
  onFailedClick,
}: {
  document: KnowledgeDocument;
  semantic: boolean;
  onFailedClick?: () => void;
}) {
  const { t } = useTranslation();
  if (isProcessing(document)) {
    const label = {
      pending: t("knowledge.statusPending"),
      parsing: t("knowledge.statusParsing"),
      indexing: t("knowledge.statusIndexing"),
    }[document.status as "pending" | "parsing" | "indexing"];
    const percent = document.passage_count
      ? Math.floor((document.indexed_count / document.passage_count) * 100)
      : 0;
    return (
      <span className="inline-flex shrink-0 items-center gap-1.5 text-[11px] font-medium text-primary tabular-nums">
        <Spinner className="size-3" />
        {label}
        {document.status === "indexing" && semantic && ` ${percent}%`}
      </span>
    );
  }
  if (document.status === "failed") {
    const reason = document.error || t("knowledge.statusFailed");
    if (onFailedClick) {
      return (
        <SimpleTooltip content={reason} side="top">
          <button
            type="button"
            aria-label={t("knowledge.failedReasonLabel")}
            onClick={(e) => {
              e.stopPropagation();
              onFailedClick();
            }}
            className="inline-flex size-4 shrink-0 items-center justify-center rounded-full text-destructive transition-transform hover:scale-110 active:scale-95"
          >
            <AlertCircle className="size-3.5" strokeWidth={2.1} />
          </button>
        </SimpleTooltip>
      );
    }
    return (
      <SimpleTooltip content={reason} side="top">
        <span
          role="img"
          aria-label={t("knowledge.statusFailed")}
          className="inline-flex size-4 shrink-0 items-center justify-center text-destructive"
        >
          <AlertCircle className="size-3.5" strokeWidth={2.1} />
        </span>
      </SimpleTooltip>
    );
  }
  if (!semantic || document.passage_count === 0) return null;
  const missing = missingVectors(document, semantic);
  return (
    <EmbeddingBadge
      status={missing === 0 ? "indexed" : "pending"}
      hint={
        missing === 0
          ? t("knowledge.vectorizedHint", { count: document.indexed_count })
          : (document.index_error ?? t("knowledge.keywordsOnlyHint", { count: missing }))
      }
    />
  );
}
