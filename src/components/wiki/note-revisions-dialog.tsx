import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { ArrowLeft, ChevronRight, History, RotateCcw } from "lucide-react";
import { useIsMobile } from "@/hooks/use-mobile";
import { api, getApiError } from "@/lib/api";
import { computeLineDiff } from "@/lib/wikilinks";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  ResponsiveModal,
  ResponsiveModalBody,
  ResponsiveModalDescription,
  ResponsiveModalFooter,
  ResponsiveModalHeader,
  ResponsiveModalTitle,
} from "@/components/ui/responsive-modal";
import { toast } from "@/components/ui/toast";
import type { Note, NoteRevisionItem } from "@/types/api";

interface NoteRevisionsDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  note: Note | null;
  readOnly?: boolean;
  onRestored: (updated: Note) => void;
}

export function NoteRevisionsDialog(props: NoteRevisionsDialogProps) {
  if (!props.open) return null;
  return <NoteRevisionsDialogContent key={props.note?.id} {...props} />;
}

function NoteRevisionsDialogContent({
  open,
  onOpenChange,
  note,
  readOnly = false,
  onRestored,
}: NoteRevisionsDialogProps) {
  const { t } = useTranslation();
  const isMobile = useIsMobile();
  const [revisions, setRevisions] = useState<NoteRevisionItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [mobileViewingDiff, setMobileViewingDiff] = useState(false);
  const [restoring, setRestoring] = useState(false);

  useEffect(() => {
    if (!open || !note?.id) return;
    let cancelled = false;
    api
      .get<NoteRevisionItem[]>(`/notes/${note.id}/revisions`)
      .then(({ data }) => {
        if (cancelled) return;
        setRevisions(data);
        setSelectedId(data[0]?.id ?? null);
      })
      .catch((err) => {
        if (!cancelled) toast.add({ title: getApiError(err), type: "error" });
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, note?.id]);

  const selected = useMemo(
    () => revisions.find((r) => r.id === selectedId) ?? revisions[0] ?? null,
    [revisions, selectedId],
  );

  const diffLines = useMemo(() => {
    if (!selected || !note) return [];
    return computeLineDiff(selected.content, note.content);
  }, [selected, note]);

  const sourceLabel = (src: NoteRevisionItem["change_source"]) => {
    if (src === "llm_wiki") return t("wiki.revisionSourceLlm");
    if (src === "mcp") return t("wiki.revisionSourceMcp");
    if (src === "restore") return t("wiki.revisionSourceRestore");
    return t("wiki.revisionSourceHuman");
  };

  const handleRestore = async (rev: NoteRevisionItem) => {
    if (!note) return;
    setRestoring(true);
    try {
      const { data } = await api.post<Note>(`/notes/${note.id}/revisions/${rev.id}/restore`);
      toast.add({
        title: t("wiki.revisionRestored", { version: rev.version }),
        type: "success",
      });
      onRestored(data);
      onOpenChange(false);
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setRestoring(false);
    }
  };

  const diffView = selected && (
    <div className="min-h-0 flex-1 overflow-y-auto bg-background/60 p-3 font-mono text-[11.5px] leading-5">
      {diffLines.map((line, idx) => (
        <div
          key={idx}
          className={
            line.type === "added"
              ? "rounded bg-emerald-500/12 px-1.5 text-emerald-800 dark:text-emerald-300"
              : line.type === "removed"
                ? "rounded bg-rose-500/12 px-1.5 text-rose-800 line-through decoration-rose-400/60 dark:text-rose-300"
                : "px-1.5 text-muted-foreground"
          }
        >
          <span className="mr-2 inline-block w-3 select-none opacity-60">
            {line.type === "added" ? "+" : line.type === "removed" ? "-" : " "}
          </span>
          <span className="whitespace-pre-wrap break-all">{line.text || " "}</span>
        </div>
      ))}
    </div>
  );

  return (
    <ResponsiveModal
      open={open}
      onOpenChange={onOpenChange}
      mobileVariant="fullscreen"
      desktopClassName="sm:max-w-3xl"
    >
      <ResponsiveModalHeader>
        {isMobile && mobileViewingDiff && selected ? (
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              className="-ml-1.5 rounded-xl"
              onClick={() => setMobileViewingDiff(false)}
              aria-label={t("common.back")}
            >
              <ArrowLeft className="size-4" />
            </Button>
            <div className="min-w-0 flex-1">
              <ResponsiveModalTitle className="flex items-center gap-2 truncate">
                <span className="font-mono">
                  {t("wiki.revisionVersion", { version: selected.version })}
                </span>
                <Badge variant="secondary" className="h-4 rounded px-1.5 text-[10px]">
                  {sourceLabel(selected.change_source)}
                </Badge>
              </ResponsiveModalTitle>
              <ResponsiveModalDescription className="truncate">
                {t("wiki.diffHint")}
              </ResponsiveModalDescription>
            </div>
          </div>
        ) : (
          <>
            <ResponsiveModalTitle className="flex items-center gap-2">
              <History className="size-4 text-primary" />
              <span>{t("wiki.revisionsTitle")}</span>
              {note && (
                <Badge variant="secondary" className="rounded-md text-[11px]">
                  {t("wiki.revisionCurrent", { version: note.version })}
                </Badge>
              )}
            </ResponsiveModalTitle>
            <ResponsiveModalDescription>{t("wiki.revisionsDesc")}</ResponsiveModalDescription>
          </>
        )}
      </ResponsiveModalHeader>

      {loading ? (
        <ResponsiveModalBody className="flex items-center justify-center py-16 text-xs text-muted-foreground">
          {t("common.loading")}
        </ResponsiveModalBody>
      ) : revisions.length === 0 ? (
        <ResponsiveModalBody className="flex items-center justify-center py-16 text-center text-xs text-muted-foreground">
          {t("wiki.revisionsEmpty")}
        </ResponsiveModalBody>
      ) : isMobile ? (
        mobileViewingDiff && selected ? (
          <>
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
              <div className="shrink-0 border-b border-border/50 bg-muted/30 px-4 py-2 text-xs">
                <div className="truncate font-semibold">{selected.title}</div>
                <div className="text-[11px] text-muted-foreground">
                  {dayjs(selected.created_at).format("YYYY-MM-DD HH:mm:ss")}
                  {selected.change_summary ? ` · ${selected.change_summary}` : ""}
                </div>
              </div>
              {diffView}
            </div>
            {!readOnly && (
              <ResponsiveModalFooter>
                <Button
                  type="button"
                  variant="outline"
                  className="rounded-xl"
                  onClick={() => setMobileViewingDiff(false)}
                >
                  {t("common.back")}
                </Button>
                <Button
                  type="button"
                  className="rounded-xl"
                  disabled={restoring}
                  onClick={() => void handleRestore(selected)}
                >
                  <RotateCcw className="size-3.5" />
                  {t("wiki.revisionRestore")}
                </Button>
              </ResponsiveModalFooter>
            )}
          </>
        ) : (
          <ResponsiveModalBody className="space-y-2 pb-[calc(1rem+env(safe-area-inset-bottom))]">
            {revisions.map((rev) => (
              <button
                key={rev.id}
                type="button"
                onClick={() => {
                  setSelectedId(rev.id);
                  setMobileViewingDiff(true);
                }}
                className="flex w-full items-center gap-3 rounded-2xl border border-border/70 bg-card/80 p-3.5 text-left transition-colors active:bg-muted/70"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-sm font-semibold">
                      {t("wiki.revisionVersion", { version: rev.version })}
                    </span>
                    <Badge variant="secondary" className="h-4.5 rounded px-1.5 text-[10.5px]">
                      {sourceLabel(rev.change_source)}
                    </Badge>
                    <span className="ml-auto text-[11px] text-muted-foreground tabular-nums">
                      {dayjs(rev.created_at).format("MM-DD HH:mm")}
                    </span>
                  </div>
                  <div className="mt-1 truncate text-xs font-medium text-foreground/90">
                    {rev.title}
                  </div>
                  {rev.change_summary && (
                    <div className="mt-0.5 line-clamp-1 text-[11.5px] text-muted-foreground">
                      {rev.change_summary}
                    </div>
                  )}
                </div>
                <ChevronRight className="size-4 shrink-0 text-muted-foreground/60" />
              </button>
            ))}
          </ResponsiveModalBody>
        )
      ) : (
        <div className="grid max-h-[65dvh] min-h-0 flex-1 grid-cols-[230px_1fr] divide-x divide-border/60 overflow-hidden">
          <div className="space-y-1 overflow-y-auto p-3">
            {revisions.map((rev) => {
              const active = selected?.id === rev.id;
              return (
                <button
                  key={rev.id}
                  type="button"
                  onClick={() => setSelectedId(rev.id)}
                  className={`w-full rounded-xl border p-2.5 text-left transition-colors ${
                    active
                      ? "border-primary/40 bg-primary/[0.08]"
                      : "border-transparent hover:bg-muted/60"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1.5">
                    <span className="font-mono text-xs font-semibold">
                      {t("wiki.revisionVersion", { version: rev.version })}
                    </span>
                    <Badge variant="secondary" className="h-4 rounded px-1.5 text-[10px]">
                      {sourceLabel(rev.change_source)}
                    </Badge>
                  </div>
                  <div className="mt-1 text-[11px] text-muted-foreground">
                    {dayjs(rev.created_at).format("MM-DD HH:mm:ss")}
                  </div>
                  {rev.change_summary && (
                    <div className="mt-1 line-clamp-2 text-[11px] text-foreground/80">
                      {rev.change_summary}
                    </div>
                  )}
                </button>
              );
            })}
          </div>

          <div className="flex min-h-0 flex-col overflow-hidden">
            {selected && (
              <>
                <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border/60 bg-muted/25 px-4 py-2.5">
                  <div className="min-w-0">
                    <div className="truncate text-xs font-semibold">{selected.title}</div>
                    <div className="text-[11px] text-muted-foreground">{t("wiki.diffHint")}</div>
                  </div>
                  {!readOnly && (
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-8 rounded-xl text-xs"
                      disabled={restoring}
                      onClick={() => void handleRestore(selected)}
                    >
                      <RotateCcw className="size-3.5" />
                      {t("wiki.revisionRestore")}
                    </Button>
                  )}
                </div>
                {diffView}
              </>
            )}
          </div>
        </div>
      )}
    </ResponsiveModal>
  );
}
