import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  BookOpen,
  Check,
  ChevronRight,
  FileText,
  Folder,
  FolderOpen,
  Search,
  X,
} from "lucide-react";
import { getListDotClass, getListDotStyle } from "@/components/todos/todo-editor";
import type { KnowledgeBase, KnowledgeDocument, NoteGroup, NoteSummary } from "@/types/api";

interface KnowledgeBaseDocPickerProps {
  bases: KnowledgeBase[];
  docs: KnowledgeDocument[];
  selectedIds: string[];
  onChange: (next: string[]) => void;
}

export function KnowledgeBaseDocPicker({
  bases,
  docs,
  selectedIds,
  onChange,
}: KnowledgeBaseDocPickerProps) {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());

  const grouped = useMemo(() => {
    const q = query.trim().toLowerCase();
    const docsByBase = new Map<string, KnowledgeDocument[]>();
    for (const d of docs) {
      const list = docsByBase.get(d.base_id) ?? [];
      list.push(d);
      docsByBase.set(d.base_id, list);
    }

    const baseMap = new Map(bases.map((b) => [b.id, b]));
    const sections: Array<{
      id: string;
      name: string;
      color: string | null;
      items: KnowledgeDocument[];
    }> = [];

    for (const b of bases) {
      const allInBase = docsByBase.get(b.id) ?? [];
      if (allInBase.length === 0) continue;
      const baseMatches = q && b.name.toLowerCase().includes(q);
      const filtered =
        !q || baseMatches
          ? allInBase
          : allInBase.filter((d) => d.title.toLowerCase().includes(q));
      if (filtered.length > 0) {
        sections.push({ id: b.id, name: b.name, color: b.color ?? "cyan", items: filtered });
      }
    }

    // Fallback for any doc whose base wasn't in `bases`
    for (const [bid, items] of docsByBase.entries()) {
      if (baseMap.has(bid)) continue;
      const filtered = q ? items.filter((d) => d.title.toLowerCase().includes(q)) : items;
      if (filtered.length > 0) {
        sections.push({
          id: bid,
          name: items[0]?.base_name || "Knowledge",
          color: "cyan",
          items: filtered,
        });
      }
    }
    return sections;
  }, [bases, docs, query]);

  const toggleOne = (id: string) => {
    if (selectedIds.includes(id)) {
      onChange(selectedIds.filter((x) => x !== id));
    } else {
      onChange([...selectedIds, id]);
    }
  };

  const toggleSection = (items: KnowledgeDocument[]) => {
    const ids = items.map((d) => d.id);
    const allSelected = ids.every((id) => selectedIds.includes(id));
    if (allSelected) {
      onChange(selectedIds.filter((id) => !ids.includes(id)));
    } else {
      const merged = [...selectedIds];
      for (const id of ids) {
        if (!merged.includes(id)) merged.push(id);
      }
      onChange(merged);
    }
  };

  const toggleExpand = (id: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  return (
    <div className="flex flex-col gap-2 rounded-2xl border border-border/70 bg-card/60 p-3">
      <div className="flex items-center justify-between text-xs font-semibold">
        <span className="flex items-center gap-1.5">
          <BookOpen className="size-3.5 text-cyan-600 dark:text-cyan-400" />
          {t("wiki.selectDocs")}
        </span>
        <div className="flex items-center gap-2 text-[11px] font-normal text-muted-foreground">
          {selectedIds.length > 0 && (
            <>
              <span className="font-mono font-medium text-cyan-700 dark:text-cyan-300">
                {t("wiki.selectedCount", { count: selectedIds.length })}
              </span>
              <button
                type="button"
                onClick={() => onChange([])}
                className="text-muted-foreground hover:text-foreground"
              >
                {t("wiki.clearSelection")}
              </button>
            </>
          )}
        </div>
      </div>

      {docs.length > 0 && (
        <div className="flex h-8 items-center gap-1.5 rounded-xl bg-secondary/80 px-2.5">
          <Search className="size-3.5 shrink-0 text-muted-foreground/75" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("wiki.searchDocsPlaceholder")}
            className="min-w-0 flex-1 bg-transparent text-xs outline-none placeholder:text-muted-foreground/65"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery("")}
              className="text-muted-foreground hover:text-foreground"
            >
              <X className="size-3" />
            </button>
          )}
        </div>
      )}

      <div className="max-h-56 space-y-1.5 overflow-y-auto pr-1">
        {docs.length === 0 ? (
          <p className="py-5 text-center text-xs text-muted-foreground">{t("wiki.noReadyDocs")}</p>
        ) : grouped.length === 0 ? (
          <p className="py-5 text-center text-xs text-muted-foreground">
            {t("wiki.noMatchingItems")}
          </p>
        ) : (
          grouped.map((sec) => {
            const isExpanded = Boolean(query.trim()) || expanded.has(sec.id);
            const selectedInSec = sec.items.filter((d) => selectedIds.includes(d.id)).length;
            const allSelected = selectedInSec === sec.items.length && sec.items.length > 0;
            return (
              <div key={sec.id} className="space-y-0.5">
                <div className="flex items-center gap-1 rounded-lg px-1 py-1 hover:bg-muted/60">
                  <button
                    type="button"
                    onClick={() => toggleExpand(sec.id)}
                    className="flex min-w-0 flex-1 items-center gap-1.5 text-left text-xs font-semibold text-foreground/90"
                  >
                    <ChevronRight
                      className={`size-3.5 shrink-0 text-muted-foreground transition-transform ${
                        isExpanded ? "rotate-90" : ""
                      }`}
                    />
                    <span
                      className={`size-2 shrink-0 rounded-full ${getListDotClass(sec.color)}`}
                      style={getListDotStyle(sec.color)}
                    />
                    <span className="truncate">{sec.name}</span>
                    <span className="text-[10.5px] font-normal text-muted-foreground">
                      ({selectedInSec > 0 ? `${selectedInSec}/` : ""}
                      {sec.items.length})
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => toggleSection(sec.items)}
                    aria-label={sec.name}
                    className={`grid size-4 shrink-0 place-items-center rounded border transition-colors ${
                      allSelected
                        ? "border-cyan-600 bg-cyan-600 text-white"
                        : selectedInSec > 0
                          ? "border-cyan-500/70 bg-cyan-500/20 text-cyan-700 dark:text-cyan-300"
                          : "border-border hover:border-cyan-500/60"
                    }`}
                  >
                    {allSelected && <Check className="size-3" />}
                    {!allSelected && selectedInSec > 0 && (
                      <span className="h-0.5 w-2 rounded-full bg-current" />
                    )}
                  </button>
                </div>

                {isExpanded && (
                  <div className="space-y-0.5 pl-4">
                    {sec.items.map((doc) => {
                      const checked = selectedIds.includes(doc.id);
                      return (
                        <button
                          key={doc.id}
                          type="button"
                          onClick={() => toggleOne(doc.id)}
                          className={`flex w-full items-center gap-2 rounded-xl px-2 py-1.5 text-left text-xs transition-colors ${
                            checked
                              ? "bg-cyan-500/12 text-cyan-900 dark:text-cyan-100"
                              : "hover:bg-muted/70"
                          }`}
                        >
                          <span
                            className={`grid size-3.5 shrink-0 place-items-center rounded border ${
                              checked
                                ? "border-cyan-600 bg-cyan-600 text-white"
                                : "border-border"
                            }`}
                          >
                            {checked && <Check className="size-2.5" />}
                          </span>
                          <span className="min-w-0 flex-1 truncate">{doc.title}</span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

interface NoteTreePickerProps {
  groups: NoteGroup[];
  notes: NoteSummary[];
  wikiGroupId: string | null;
  selectedIds: string[];
  onChange: (next: string[]) => void;
}

export function NoteTreePicker({
  groups,
  notes,
  wikiGroupId,
  selectedIds,
  onChange,
}: NoteTreePickerProps) {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());

  const q = query.trim().toLowerCase();

  const notesByGroup = useMemo(() => {
    const map = new Map<string | null, NoteSummary[]>();
    for (const n of notes) {
      if (q && !n.title.toLowerCase().includes(q)) continue;
      const key = n.group_id ?? null;
      const arr = map.get(key) ?? [];
      arr.push(n);
      map.set(key, arr);
    }
    return map;
  }, [notes, q]);

  const ownGroups = useMemo(() => groups.filter((g) => !g.is_shared_with_me), [groups]);

  const collectGroupNoteIds = (group: NoteGroup): string[] => {
    const direct = (notesByGroup.get(group.id) ?? []).map((n) => n.id);
    const nested = (group.children ?? []).flatMap((c) => collectGroupNoteIds(c));
    return [...direct, ...nested];
  };

  const toggleOne = (id: string) => {
    if (selectedIds.includes(id)) {
      onChange(selectedIds.filter((x) => x !== id));
    } else {
      onChange([...selectedIds, id]);
    }
  };

  const toggleBatch = (ids: string[]) => {
    const allSelected = ids.length > 0 && ids.every((id) => selectedIds.includes(id));
    if (allSelected) {
      onChange(selectedIds.filter((id) => !ids.includes(id)));
    } else {
      const merged = [...selectedIds];
      for (const id of ids) {
        if (!merged.includes(id)) merged.push(id);
      }
      onChange(merged);
    }
  };

  const toggleExpand = (id: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const renderGroupNode = (group: NoteGroup, depth: number) => {
    const allIds = collectGroupNoteIds(group);
    if (allIds.length === 0) return null;

    const directNotes = notesByGroup.get(group.id) ?? [];
    const isWikiRoot = group.id === wikiGroupId;
    const isExpanded = Boolean(q) || expanded.has(group.id);
    const selectedInTree = allIds.filter((id) => selectedIds.includes(id)).length;
    const allSelected = selectedInTree === allIds.length && allIds.length > 0;

    return (
      <div key={group.id} className="space-y-0.5">
        <div
          className="flex items-center gap-1 rounded-lg px-1 py-1 hover:bg-muted/60"
          style={{ paddingLeft: `${depth * 12 + 4}px` }}
        >
          <button
            type="button"
            onClick={() => toggleExpand(group.id)}
            className="flex min-w-0 flex-1 items-center gap-1.5 text-left text-xs font-semibold text-foreground/90"
          >
            <ChevronRight
              className={`size-3.5 shrink-0 text-muted-foreground transition-transform ${
                isExpanded ? "rotate-90" : ""
              }`}
            />
            {isExpanded ? (
              <FolderOpen className="size-3.5 shrink-0 text-violet-500/85" />
            ) : (
              <Folder className="size-3.5 shrink-0 text-violet-500/85" />
            )}
            <span className="truncate">{group.name}</span>
            {isWikiRoot && (
              <span className="shrink-0 rounded bg-primary/12 px-1.5 py-0.2 text-[9.5px] font-medium text-primary">
                {t("wiki.wikiFolderBadge")}
              </span>
            )}
            <span className="text-[10.5px] font-normal text-muted-foreground">
              ({selectedInTree > 0 ? `${selectedInTree}/` : ""}
              {allIds.length})
            </span>
          </button>
          <button
            type="button"
            onClick={() => toggleBatch(allIds)}
            aria-label={group.name}
            className={`grid size-4 shrink-0 place-items-center rounded border transition-colors ${
              allSelected
                ? "border-violet-600 bg-violet-600 text-white"
                : selectedInTree > 0
                  ? "border-violet-500/70 bg-violet-500/20 text-violet-700 dark:text-violet-300"
                  : "border-border hover:border-violet-500/60"
            }`}
          >
            {allSelected && <Check className="size-3" />}
            {!allSelected && selectedInTree > 0 && (
              <span className="h-0.5 w-2 rounded-full bg-current" />
            )}
          </button>
        </div>

        {isExpanded && (
          <div className="space-y-0.5">
            {(group.children ?? []).map((child) => renderGroupNode(child, depth + 1))}
            {directNotes.map((n) => {
              const checked = selectedIds.includes(n.id);
              return (
                <button
                  key={n.id}
                  type="button"
                  onClick={() => toggleOne(n.id)}
                  style={{ paddingLeft: `${(depth + 1) * 12 + 16}px` }}
                  className={`flex w-full items-center gap-2 rounded-xl py-1.5 pr-2 text-left text-xs transition-colors ${
                    checked
                      ? "bg-violet-500/12 text-violet-900 dark:text-violet-100"
                      : "hover:bg-muted/70"
                  }`}
                >
                  <span
                    className={`grid size-3.5 shrink-0 place-items-center rounded border ${
                      checked ? "border-violet-600 bg-violet-600 text-white" : "border-border"
                    }`}
                  >
                    {checked && <Check className="size-2.5" />}
                  </span>
                  <span className="min-w-0 flex-1 truncate">{n.title}</span>
                </button>
              );
            })}
          </div>
        )}
      </div>
    );
  };

  const rootNotes = notesByGroup.get(null) ?? [];
  const rootExpanded = Boolean(q) || expanded.has("__root__");
  const hasVisibleGroups = ownGroups.some((g) => collectGroupNoteIds(g).length > 0);
  const hasAnyVisible = hasVisibleGroups || rootNotes.length > 0;

  return (
    <div className="flex flex-col gap-2 rounded-2xl border border-border/70 bg-card/60 p-3">
      <div className="flex items-center justify-between text-xs font-semibold">
        <span className="flex items-center gap-1.5">
          <FileText className="size-3.5 text-violet-600 dark:text-violet-400" />
          {t("wiki.selectNotes")}
        </span>
        <div className="flex items-center gap-2 text-[11px] font-normal text-muted-foreground">
          {selectedIds.length > 0 && (
            <>
              <span className="font-mono font-medium text-violet-700 dark:text-violet-300">
                {t("wiki.selectedCount", { count: selectedIds.length })}
              </span>
              <button
                type="button"
                onClick={() => onChange([])}
                className="text-muted-foreground hover:text-foreground"
              >
                {t("wiki.clearSelection")}
              </button>
            </>
          )}
        </div>
      </div>

      {notes.length > 0 && (
        <div className="flex h-8 items-center gap-1.5 rounded-xl bg-secondary/80 px-2.5">
          <Search className="size-3.5 shrink-0 text-muted-foreground/75" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("wiki.searchNotesPlaceholder")}
            className="min-w-0 flex-1 bg-transparent text-xs outline-none placeholder:text-muted-foreground/65"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery("")}
              className="text-muted-foreground hover:text-foreground"
            >
              <X className="size-3" />
            </button>
          )}
        </div>
      )}

      <div className="max-h-56 space-y-1.5 overflow-y-auto pr-1">
        {!hasAnyVisible ? (
          <p className="py-5 text-center text-xs text-muted-foreground">
            {t("wiki.noMatchingItems")}
          </p>
        ) : (
          <>
            {ownGroups.map((g) => renderGroupNode(g, 0))}
            {rootNotes.length > 0 && (
              <div className="space-y-0.5">
                <div className="flex items-center gap-1 rounded-lg px-1 py-1 hover:bg-muted/60">
                  <button
                    type="button"
                    onClick={() => toggleExpand("__root__")}
                    className="flex min-w-0 flex-1 items-center gap-1.5 text-left text-xs font-semibold text-foreground/85"
                  >
                    <ChevronRight
                      className={`size-3.5 shrink-0 text-muted-foreground transition-transform ${
                        rootExpanded ? "rotate-90" : ""
                      }`}
                    />
                    <FileText className="size-3.5 shrink-0 text-muted-foreground" />
                    <span className="truncate">{t("wiki.ungroupedNotes")}</span>
                    <span className="text-[10.5px] font-normal text-muted-foreground">
                      ({rootNotes.length})
                    </span>
                  </button>
                </div>
                {rootExpanded && (
                  <div className="space-y-0.5 pl-4">
                    {rootNotes.map((n) => {
                      const checked = selectedIds.includes(n.id);
                      return (
                        <button
                          key={n.id}
                          type="button"
                          onClick={() => toggleOne(n.id)}
                          className={`flex w-full items-center gap-2 rounded-xl px-2 py-1.5 text-left text-xs transition-colors ${
                            checked
                              ? "bg-violet-500/12 text-violet-900 dark:text-violet-100"
                              : "hover:bg-muted/70"
                          }`}
                        >
                          <span
                            className={`grid size-3.5 shrink-0 place-items-center rounded border ${
                              checked
                                ? "border-violet-600 bg-violet-600 text-white"
                                : "border-border"
                            }`}
                          >
                            {checked && <Check className="size-2.5" />}
                          </span>
                          <span className="min-w-0 flex-1 truncate">{n.title}</span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
