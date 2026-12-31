import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Check, Copy, Download } from "lucide-react";
import { formatBytes } from "@/lib/user-levels";
import type { KnowledgeDocument } from "@/types/api";
import { useCopyText } from "@/hooks/use-copy-text";
import { KnowledgeDocIcon } from "@/components/knowledge/document-icon";
import { detectKnowledgeFileKind } from "@/components/knowledge/document-kind";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";

type KnowledgeFile = NonNullable<KnowledgeDocument["file"]>;

function getExtension(filename: string): string {
  const idx = filename.lastIndexOf(".");
  return idx >= 0 ? filename.slice(idx).toLowerCase() : "";
}

export function SourceFileViewer({
  file,
  page,
  hasExtractedText,
  onSwitchToText,
}: {
  file: KnowledgeFile;
  page?: number | null;
  hasExtractedText: boolean;
  onSwitchToText: () => void;
}) {
  const { t } = useTranslation();
  const { copiedId, copyText } = useCopyText();
  const ext = getExtension(file.filename);
  const isPdf = file.mime_type === "application/pdf" || ext === ".pdf";
  const isPlainText =
    ext === ".md" ||
    ext === ".markdown" ||
    ext === ".txt" ||
    file.mime_type.startsWith("text/");

  const [preview, setPreview] = useState<{ url: string; text?: string; error?: string } | null>(null);
  const loadingText = preview?.url !== file.signed_url;
  const rawText = preview?.text ?? "";
  const textError = preview?.error;

  useEffect(() => {
    if (!isPlainText) return;
    const controller = new AbortController();
    fetch(file.signed_url, { signal: controller.signal })
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.text();
      })
      .then((text) => {
        if (!controller.signal.aborted) setPreview({ url: file.signed_url, text });
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setPreview({ url: file.signed_url, error: err instanceof Error ? err.message : t("knowledge.sourceLoadFailed") });
        }
      });
    return () => controller.abort();
  }, [file.signed_url, isPlainText, t]);

  const pdfSrc = page && page > 1 ? `${file.signed_url}#page=${page}` : file.signed_url;

  if (isPdf) {
    return (
      <div className="relative min-h-0 flex-1 bg-muted/30">
        <iframe
          title={file.filename}
          src={pdfSrc}
          className="h-full w-full border-0 bg-white dark:bg-zinc-900"
        />
      </div>
    );
  }

  if (isPlainText) {
    return (
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-5 sm:px-8">
        <div className="mx-auto max-w-4xl">
          {loadingText ? (
            <div className="flex items-center justify-center gap-2 py-20 text-xs text-muted-foreground">
              <Spinner className="size-4" />
              <span>{t("common.loading")}</span>
            </div>
          ) : textError ? (
            <div className="py-16 text-center text-xs text-destructive">
              {t("knowledge.sourceLoadFailed")} ({textError})
            </div>
          ) : (
            <div className="relative">
              {rawText !== null && (
                <Button
                  variant="secondary"
                  size="xs"
                  className="absolute top-3 right-3 rounded-lg"
                  onClick={() => void copyText(file.id, rawText)}
                >
                  {copiedId === file.id ? (
                    <Check className="size-3.5 text-emerald-600" />
                  ) : (
                    <Copy className="size-3.5" />
                  )}
                  <span>{t("common.copy")}</span>
                </Button>
              )}
              <pre className="glass-card overflow-x-auto rounded-2xl p-5 pr-20 font-mono text-[12.5px] leading-6 whitespace-pre-wrap break-words text-foreground/90">
                {rawText}
              </pre>
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 items-center justify-center overflow-y-auto p-6">
      <div className="glass-card flex w-full max-w-md flex-col items-center rounded-3xl px-6 py-10 text-center">
        <KnowledgeDocIcon
          kind={detectKnowledgeFileKind(file.filename, file.mime_type)}
          size="lg"
          className="mb-3"
        />
        <div className="max-w-full truncate text-sm font-semibold text-foreground">
          {file.filename}
        </div>
        <div className="mt-1 text-xs text-muted-foreground">
          {ext ? ext.slice(1).toUpperCase() : file.mime_type} · {formatBytes(file.size_bytes)}
        </div>
        <p className="mt-3 text-xs leading-5 text-muted-foreground">
          {t("knowledge.sourcePreviewUnsupported")}
        </p>
        <div className="mt-5 flex flex-wrap justify-center gap-2">
          <Button
            size="sm"
            className="rounded-xl"
            onClick={() => window.location.assign(file.download_url)}
          >
            <Download className="size-3.5" />
            {t("knowledge.download")}
          </Button>
          {hasExtractedText && (
            <Button
              size="sm"
              variant="outline"
              className="rounded-xl"
              onClick={onSwitchToText}
            >
              {t("knowledge.viewExtracted")}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
