import { useTranslation } from "react-i18next";
import { AlertCircle } from "lucide-react";
import type { KnowledgeDocument } from "@/types/api";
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

/** Says what is unusual about a document, and nothing when it is ready. */
export function DocumentStatus({
  document,
  semantic,
}: {
  document: KnowledgeDocument;
  semantic: boolean;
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
    return (
      <span className="inline-flex shrink-0 items-center gap-1 text-[11px] font-medium text-destructive">
        <AlertCircle className="size-3" />
        {t("knowledge.statusFailed")}
      </span>
    );
  }
  const missing = missingVectors(document, semantic);
  if (missing === 0) return null;
  return (
    <SimpleTooltip
      content={document.index_error ?? t("knowledge.keywordsOnlyHint", { count: missing })}
    >
      <span className="inline-flex shrink-0 items-center gap-1 text-[11px] font-medium text-amber-700 dark:text-amber-300">
        <AlertCircle className="size-3" />
        {t("knowledge.keywordsOnly")}
      </span>
    </SimpleTooltip>
  );
}
