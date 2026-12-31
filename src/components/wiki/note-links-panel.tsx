import { useTranslation } from "react-i18next";
import { AlertTriangle, BookOpen, FileText, Globe, Link2, Plus } from "lucide-react";
import type { NoteLinksResponse } from "@/types/api";

interface NoteLinksPanelProps {
  links: NoteLinksResponse | null;
  onOpenNote: (noteId: string) => void;
  onOpenKnowledgeDoc: (docId: string) => void;
  onCreateMissingNote?: (title: string) => void;
}

export function NoteLinksPanel({
  links,
  onOpenNote,
  onOpenKnowledgeDoc,
  onCreateMissingNote,
}: NoteLinksPanelProps) {
  const { t } = useTranslation();
  if (!links) return null;

  const brokenNoteLinks = links.outlinks.filter((l) => l.target_type === "note" && l.is_broken);
  const hasAny =
    links.cited_sources.length > 0 || links.backlinks.length > 0 || brokenNoteLinks.length > 0;
  if (!hasAny) return null;

  return (
    <div className="mt-8 space-y-3 border-t border-border/60 pt-5">
      {links.cited_sources.length > 0 && (
        <div className="rounded-2xl border border-cyan-500/20 bg-cyan-500/[0.04] p-3.5">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-cyan-700 dark:text-cyan-300">
            <BookOpen className="size-3.5" />
            <span>{t("wiki.citedSources")}</span>
            <span className="text-[11px] font-normal opacity-75">
              ({links.cited_sources.length})
            </span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {links.cited_sources.map((src) => (
              <button
                key={src.document_id}
                type="button"
                onClick={() => onOpenKnowledgeDoc(src.document_id)}
                className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-cyan-500/30 bg-background/85 px-2.5 py-1 text-xs font-medium text-cyan-800 transition-colors hover:bg-cyan-500/12 dark:text-cyan-200"
              >
                {src.kind === "web" ? (
                  <Globe className="size-3 shrink-0 text-cyan-600 dark:text-cyan-400" />
                ) : (
                  <FileText className="size-3 shrink-0 text-cyan-600 dark:text-cyan-400" />
                )}
                <span className="truncate">{src.display_text || src.title}</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {links.backlinks.length > 0 && (
        <div className="rounded-2xl border border-violet-500/20 bg-violet-500/[0.04] p-3.5">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-violet-700 dark:text-violet-300">
            <Link2 className="size-3.5" />
            <span>{t("wiki.backlinks")}</span>
            <span className="text-[11px] font-normal opacity-75">({links.backlinks.length})</span>
          </div>
          <div className="space-y-1.5">
            {links.backlinks.map((bl) => (
              <button
                key={bl.note_id}
                type="button"
                onClick={() => onOpenNote(bl.note_id)}
                className="flex w-full flex-col items-start gap-0.5 rounded-xl border border-transparent bg-background/70 px-3 py-2 text-left transition-colors hover:border-violet-500/30 hover:bg-background"
              >
                <span className="text-xs font-semibold text-violet-700 dark:text-violet-300">
                  [[{bl.title}]]
                </span>
                {bl.context_snippet && (
                  <span className="line-clamp-1 text-[11.5px] text-muted-foreground">
                    {bl.context_snippet}
                  </span>
                )}
              </button>
            ))}
          </div>
        </div>
      )}

      {brokenNoteLinks.length > 0 && (
        <div className="rounded-2xl border border-rose-500/20 bg-rose-500/[0.03] p-3.5">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-rose-700 dark:text-rose-300">
            <AlertTriangle className="size-3.5" />
            <span>{t("wiki.brokenOutlinks")}</span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {brokenNoteLinks.map((bl) => (
              <button
                key={bl.id}
                type="button"
                disabled={!onCreateMissingNote}
                onClick={() => onCreateMissingNote?.(bl.target_ref)}
                className="inline-flex items-center gap-1 rounded-full border border-dashed border-rose-500/40 bg-background/80 px-2.5 py-1 text-xs font-medium text-rose-700 transition-colors hover:bg-rose-500/10 disabled:cursor-default dark:text-rose-300"
              >
                <Plus className="size-3" />
                <span>{bl.target_ref}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
