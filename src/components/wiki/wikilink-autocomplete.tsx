import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { BookOpen, FileText } from "lucide-react";
import { api } from "@/lib/api";
import type { KnowledgeDocument, KnowledgeDocumentPage, NoteSummary } from "@/types/api";

export interface WikiAutocompleteMatch {
  query: string;
  startIndex: number;
  endIndex: number;
}

/** Detect an open `[[query` token immediately preceding the caret. */
export function detectWikilinkQuery(text: string, caret: number): WikiAutocompleteMatch | null {
  const before = text.slice(0, caret);
  const openIdx = before.lastIndexOf("[[");
  if (openIdx === -1) return null;
  const inside = before.slice(openIdx + 2);
  if (inside.includes("]]") || inside.includes("\n") || inside.length > 80) return null;
  return { query: inside, startIndex: openIdx, endIndex: caret };
}

interface WikilinkAutocompleteProps {
  match: WikiAutocompleteMatch | null;
  notes: NoteSummary[];
  currentNoteId?: string | null;
  onSelect: (insertion: string) => void;
  onClose: () => void;
}

export function WikilinkAutocomplete({
  match,
  notes,
  currentNoteId,
  onSelect,
  onClose,
}: WikilinkAutocompleteProps) {
  const { t } = useTranslation();
  const [kbDocs, setKbDocs] = useState<KnowledgeDocument[]>([]);
  const [activeIndex, setActiveIndex] = useState(0);

  useEffect(() => {
    if (!match) return;
    let cancelled = false;
    const rawQ = match.query.toLowerCase().startsWith("kb:")
      ? match.query.slice(3).trim()
      : match.query.trim();
    api
      .get<KnowledgeDocumentPage>("/knowledge/documents", {
        params: { q: rawQ || undefined, limit: 8 },
      })
      .then(({ data }) => {
        if (!cancelled) setKbDocs(data.items);
      })
      .catch(() => {
        if (!cancelled) setKbDocs([]);
      });
    return () => {
      cancelled = true;
    };
  }, [match]);

  const items = useMemo(() => {
    if (!match) return [];
    const raw = match.query.trim().toLowerCase();
    const kbOnly = raw.startsWith("kb:");
    const q = kbOnly ? raw.slice(3).trim() : raw;

    const noteItems = kbOnly
      ? []
      : notes
          .filter((n) => n.id !== currentNoteId && (!q || n.title.toLowerCase().includes(q)))
          .slice(0, 6)
          .map((n) => ({
            key: `note:${n.id}`,
            kind: "note" as const,
            title: n.title,
            insertion: `[[${n.title}]]`,
          }));

    const kbItems = kbDocs
      .filter((d) => !q || d.title.toLowerCase().includes(q))
      .slice(0, 6)
      .map((d) => ({
        key: `kb:${d.id}`,
        kind: "kb" as const,
        title: d.title,
        insertion: `[[kb:${d.id}|${d.title}]]`,
      }));

    return [...noteItems, ...kbItems];
  }, [match, notes, kbDocs, currentNoteId]);

  useEffect(() => {
    setActiveIndex(0);
  }, [match?.query, items.length]);

  useEffect(() => {
    if (!match) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "ArrowDown" && items.length > 0) {
        e.preventDefault();
        setActiveIndex((i) => (i + 1) % items.length);
      } else if (e.key === "ArrowUp" && items.length > 0) {
        e.preventDefault();
        setActiveIndex((i) => (i - 1 + items.length) % items.length);
      } else if ((e.key === "Enter" || e.key === "Tab") && items.length > 0) {
        e.preventDefault();
        const picked = items[activeIndex] ?? items[0];
        if (picked) onSelect(picked.insertion);
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [match, items, activeIndex, onSelect, onClose]);

  if (!match) return null;

  return (
    <div className="glass-popover absolute right-4 bottom-4 left-4 z-30 max-h-60 overflow-y-auto rounded-2xl border border-border/80 p-2 shadow-xl md:right-auto md:w-96">
      <div className="mb-1.5 flex items-center justify-between px-2 text-[11px] font-medium text-muted-foreground">
        <span>{t("wiki.autocompleteTitle")}</span>
        <span className="font-mono text-[10px]">↑↓ · Enter · Esc</span>
      </div>
      {items.length === 0 ? (
        <div className="px-2 py-3 text-center text-xs text-muted-foreground">
          {t("wiki.autocompleteEmpty")}
        </div>
      ) : (
        <div className="space-y-0.5">
          {items.map((item, idx) => (
            <button
              key={item.key}
              type="button"
              onMouseDown={(e) => {
                e.preventDefault();
                onSelect(item.insertion);
              }}
              className={`flex w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-left text-xs transition-colors ${
                idx === activeIndex
                  ? "bg-primary/12 text-foreground"
                  : "text-foreground/85 hover:bg-muted/70"
              }`}
            >
              {item.kind === "kb" ? (
                <BookOpen className="size-3.5 shrink-0 text-cyan-600 dark:text-cyan-400" />
              ) : (
                <FileText className="size-3.5 shrink-0 text-violet-600 dark:text-violet-400" />
              )}
              <span className="min-w-0 flex-1 truncate font-medium">{item.title}</span>
              <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                {item.kind === "kb" ? t("wiki.autocompleteKb") : t("wiki.autocompleteNotes")}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
