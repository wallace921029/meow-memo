import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Check, ChevronDown, ChevronRight, FileText, Folder, FolderOpen, Search, Unlink } from "lucide-react";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { TruncatedText } from "@/components/ui/truncated-tooltip";
import type { FieldValidation } from "@/hooks/use-validation";
import { api } from "@/lib/api";
import type { NoteGroup, NoteSummary } from "@/types/api";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";

type NoteItem = Pick<NoteSummary, "id" | "group_id" | "title">;
interface NoteTree {
  groups: NoteGroup[];
  notes: NoteItem[];
}

interface LinkedNotePickerProps extends FieldValidation {
  value: string;
  onChange: (id: string) => void;
  label?: string;
  /** There is no "none" to choose. */
  required?: boolean;
}

const row = "flex min-h-10 w-full items-center gap-2 rounded-lg px-2 text-left hover:bg-accent focus-visible:bg-accent md:min-h-8";

export function LinkedNotePicker({ value, onChange, label, required, group: groupProps, field, error }: LinkedNotePickerProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [tree, setTree] = useState<NoteTree>();
  const [failed, setFailed] = useState(false);
  const shouldLoad = (open || !!value) && !tree && !failed;

  useEffect(() => {
    if (!shouldLoad) return;
    const controller = new AbortController();
    api.get<NoteTree>("/notes/tree", { signal: controller.signal })
      .then(({ data }) => setTree(data))
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [shouldLoad]);

  const { byGroup, groups, selected, expanded } = useMemo(() => {
    const byGroup = new Map<string | null, NoteItem[]>();
    const groups = new Map<string, NoteGroup>();
    const expanded = new Set<string>();
    function index(nodes: NoteGroup[]) {
      for (const group of nodes) {
        groups.set(group.id, group);
        index(group.children);
      }
    }
    index(tree?.groups ?? []);
    for (const note of tree?.notes ?? []) {
      const groupId = note.group_id && groups.has(note.group_id) ? note.group_id : null;
      if (!byGroup.has(groupId)) byGroup.set(groupId, []);
      byGroup.get(groupId)!.push(note);
    }
    const selected = tree?.notes.find((note) => note.id === value);
    let parent = selected?.group_id;
    while (parent) {
      expanded.add(parent);
      parent = groups.get(parent)?.parent_id;
    }
    return { byGroup, groups, selected, expanded };
  }, [tree, value]);

  function path(note: NoteItem) {
    const names = [];
    let group = note.group_id && groups.get(note.group_id);
    while (group) {
      names.unshift(group.name);
      group = group.parent_id && groups.get(group.parent_id);
    }
    return names.join(" / ");
  }

  function select(id: string) {
    onChange(id);
    setOpen(false);
    setQuery("");
  }

  function noteRow(note: NoteItem) {
    const folder = path(note);
    return (
      <button
        key={note.id}
        type="button"
        aria-pressed={value === note.id}
        onClick={() => select(note.id)}
        className={`${row} aria-pressed:bg-primary/10 aria-pressed:text-primary`}
      >
        <FileText className="size-4 shrink-0 text-muted-foreground" />
        <span className="min-w-0 flex-1">
          <TruncatedText text={note.title} side="right" className="block" />
          {query.trim() && (
            <TruncatedText
              text={folder || t("common.rootDirectory")}
              side="right"
              className="block text-xs text-muted-foreground"
            />
          )}
        </span>
        {note.id === value && <Check className="size-4 shrink-0" />}
      </button>
    );
  }

  function branch(group: NoteGroup) {
    const notes = byGroup.get(group.id) ?? [];
    const empty = !group.children.length && !notes.length;
    return (
      <Collapsible key={group.id} defaultOpen={expanded.has(group.id)}>
        <CollapsibleTrigger
          type="button"
          disabled={empty}
          className={`${row} group font-medium disabled:opacity-50`}
        >
          <ChevronRight className="size-3.5 shrink-0 text-muted-foreground transition-transform group-aria-expanded:rotate-90" />
          <Folder className="size-4 shrink-0 text-primary group-aria-expanded:hidden" />
          <FolderOpen className="hidden size-4 shrink-0 text-primary group-aria-expanded:block" />
          <TruncatedText text={group.name} side="right" className="min-w-0 flex-1" />
        </CollapsibleTrigger>
        <CollapsibleContent className="ml-3 border-l border-border/80 pl-2">
          {group.children.map(branch)}
          {notes.map(noteRow)}
        </CollapsibleContent>
      </Collapsible>
    );
  }

  const filter = query.trim().toLowerCase();
  const results =
    filter &&
    tree?.notes.filter((note) => {
      const noteFolder = path(note);
      const searchable = noteFolder ? `${noteFolder} / ${note.title}` : note.title;
      return searchable.toLowerCase().includes(filter);
    });
  const folder = selected && path(selected);
  return (
    <Field {...groupProps}>
      <FieldLabel htmlFor="memory-linked-note" className="md:text-xs">{label ?? t("memories.linkedNoteLabel")}</FieldLabel>
      <Popover open={open} onOpenChange={(next) => {
        setOpen(next);
        if (!next) setQuery("");
      }}>
        <PopoverTrigger
          id="memory-linked-note"
          type="button"
          {...field}
          className="flex h-11 w-full items-center gap-2 rounded-xl border border-input bg-card px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring aria-invalid:border-destructive aria-invalid:ring-3 aria-invalid:ring-destructive/20 md:h-9.5 md:bg-secondary dark:bg-input/30"
        >
          {value && <FileText className="size-4 shrink-0 text-primary" />}
          {folder && (
            <TruncatedText
              text={folder}
              side="top"
              className="max-w-[42%] text-muted-foreground"
            />
          )}
          {folder && <ChevronRight className="size-3.5 shrink-0 text-muted-foreground" />}
          <TruncatedText
            text={
              selected?.title ||
              t(
                value
                  ? "memories.linkedNoteSelected"
                  : required
                    ? "knowledge.chooseNote"
                    : "memories.linkedNoteNone",
              )
            }
            side="top"
            className="min-w-0 flex-1 text-left"
          />
          <ChevronDown className="ml-auto size-4 shrink-0 text-muted-foreground" />
        </PopoverTrigger>
        <PopoverContent
          align="start"
          initialFocus={false}
          aria-label={label ?? t("memories.linkedNoteLabel")}
          className="glass-popover max-h-[min(22rem,var(--available-height))] w-(--anchor-width) gap-1 rounded-2xl p-2"
        >
          <div className="relative">
            <Search className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              type="search"
              value={query}
              aria-label={t("memories.noteSearch")}
              placeholder={t("memories.noteSearch")}
              onChange={(event) => setQuery(event.target.value)}
              className="h-10 rounded-xl bg-secondary pl-9 md:h-9"
            />
          </div>
          <div className="min-h-0 overflow-y-auto overscroll-contain">
            {!required && (
              <button type="button" onClick={() => select("")} className={`${row} text-muted-foreground`}>
                <Unlink className="size-4" />
                {t("memories.linkedNoteNone")}
                {!value && <Check className="ml-auto size-4 text-primary" />}
              </button>
            )}
            {failed ? (
              <div className="p-3 text-center text-xs text-muted-foreground">
                {t("notes.loadListFailed")}
                <button type="button" className="ml-2 text-primary" onClick={() => setFailed(false)}>
                  {t("memories.retry")}
                </button>
              </div>
            ) : !tree || !tree.notes.length || (results && !results.length) ? (
              <p role="status" className="p-4 text-center text-sm text-muted-foreground">
                {!tree ? t("common.loading") : t(results ? "notes.noMatchingNotes" : "notes.emptyNotesTitle")}
              </p>
            ) : results ? results.map(noteRow) : (
              <>
                {tree.groups.map(branch)}
                {byGroup.get(null)?.map(noteRow)}
              </>
            )}
          </div>
        </PopoverContent>
      </Popover>
      <FieldError {...error} />
    </Field>
  );
}
