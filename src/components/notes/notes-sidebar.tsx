import { memo, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { AnimatePresence, motion } from "motion/react";
import {
  Bot,
  ChevronRight,
  Download,
  FileArchive,
  FileText,
  Folder,
  FolderInput,
  FolderOpen,
  FolderPlus,
  Globe,
  GripVertical,
  MoreHorizontal,
  Pencil,
  Pin,
  PinOff,
  Plus,
  Search,
  Share2,
  Trash2,
  Upload,
  Users,
  X,
} from "lucide-react";
import { SPRING_GENTLE, SPRING_SNAPPY } from "@/lib/motion";
import type { NoteGroup, NoteSummary } from "@/types/api";
import { Button } from "@/components/ui/button";
import { EmbeddingBadge } from "@/components/ui/embedding-badge";
import { MeowEmptyCat } from "@/components/ui/meow-logo";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { TruncatedText } from "@/components/ui/truncated-tooltip";
import { SidebarPortal } from "@/components/layout/app-shell";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

export type NotesSidebarActions = {
  selectNote: (noteId: string) => void;
  createNote: (groupId: string | null) => void;
  renameNote: (note: NoteSummary) => void;
  togglePinNote: (note: NoteSummary) => void;
  moveNote: (note: NoteSummary) => void;
  moveNoteToGroup: (noteId: string, groupId: string | null) => void;
  shareNote: (note: NoteSummary) => void;
  exportNote: (note: NoteSummary) => void;
  deleteNote: (note: NoteSummary) => void;
  toggleGroup: (groupId: string) => void;
  createGroup: (parentId: string | null) => void;
  renameGroup: (group: NoteGroup) => void;
  shareGroup: (group: NoteGroup) => void;
  deleteGroup: (group: NoteGroup) => void;
  importNotes: (groupId: string | null) => void;
  exportAll: () => void;
};

interface NotesSidebarProps {
  groups: NoteGroup[];
  groupNameMap: Map<string, string>;
  notes: NoteSummary[];
  loading: boolean;
  selectedNoteId: string | null;
  expandedIds: Set<string>;
  /** Must stay the same between renders, or typing in a note renders the whole tree again. */
  actions: NotesSidebarActions;
}

function countSubtreeNotes(group: NoteGroup, notesByGroup: Map<string | null, NoteSummary[]>): number {
  let count = (notesByGroup.get(group.id) || []).length;
  for (const child of group.children) {
    count += countSubtreeNotes(child, notesByGroup);
  }
  return count;
}

/** The tree of notes: in the sidebar on desktop, as a page of its own on mobile. */
export const NotesSidebar = memo(function NotesSidebar({
  groups,
  groupNameMap,
  notes,
  loading,
  selectedNoteId,
  expandedIds,
  actions,
}: NotesSidebarProps) {
  const { t } = useTranslation();
  const [listQuery, setListQuery] = useState("");
  const [draggingNoteId, setDraggingNoteId] = useState<string | null>(null);
  const [dropTarget, setDropTarget] = useState<string | null>(null); // groupId or "__root__"

  const { ownGroups, sharedGroups, sharedGroupIds } = useMemo(() => {
    const shared: NoteGroup[] = [];
    const sharedIds = new Set<string>();

    const collectSubtreeIds = (node: NoteGroup) => {
      sharedIds.add(node.id);
      node.children.forEach(collectSubtreeIds);
    };

    const walk = (nodes: NoteGroup[]): NoteGroup[] => {
      const kept: NoteGroup[] = [];
      for (const g of nodes) {
        const isCollab = Boolean(g.is_shared_with_me || (g.collaborator_count ?? 0) > 0);
        if (isCollab) {
          shared.push(g);
          collectSubtreeIds(g);
        } else {
          const nextChildren = walk(g.children);
          kept.push(nextChildren === g.children ? g : { ...g, children: nextChildren });
        }
      }
      return kept;
    };

    return { ownGroups: walk(groups), sharedGroups: shared, sharedGroupIds: sharedIds };
  }, [groups]);

  const { notesByGroup, sharedStandaloneNotes } = useMemo(() => {
    const map = new Map<string | null, NoteSummary[]>();
    const standaloneShared: NoteSummary[] = [];
    for (const n of notes) {
      const inSharedGroup = Boolean(n.group_id && sharedGroupIds.has(n.group_id));
      const isCollabNote = Boolean(n.is_shared_with_me || (n.collaborator_count ?? 0) > 0);
      if (!inSharedGroup && isCollabNote) {
        standaloneShared.push(n);
        continue;
      }
      const key = n.group_id || null;
      const arr = map.get(key) || [];
      arr.push(n);
      map.set(key, arr);
    }
    return { notesByGroup: map, sharedStandaloneNotes: standaloneShared };
  }, [notes, sharedGroupIds]);

  const pinnedNotes = useMemo(() => notes.filter((n) => n.is_pinned), [notes]);
  const ownRootNotes = useMemo(() => notesByGroup.get(null) || [], [notesByGroup]);
  const draggingNote = useMemo(
    () => (draggingNoteId ? notes.find((n) => n.id === draggingNoteId) || null : null),
    [draggingNoteId, notes],
  );

  const isFiltering = Boolean(listQuery.trim());
  const filteredNotes = useMemo(() => {
    if (!isFiltering) return notes;
    const tokens = listQuery.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const tagTokens = tokens.filter((t) => t.startsWith("#")).map((t) => t.slice(1));
    const textTokens = tokens.filter((t) => !t.startsWith("#"));

    return notes.filter((n) => {
      for (const tagQ of tagTokens) {
        if (!tagQ) {
          if (n.tags.length === 0) return false;
        } else if (!n.tags.some((t) => t.toLowerCase().includes(tagQ))) {
          return false;
        }
      }
      for (const word of textTokens) {
        const hit =
          n.title.toLowerCase().includes(word) ||
          n.excerpt.toLowerCase().includes(word) ||
          n.tags.some((t) => t.toLowerCase().includes(word));
        if (!hit) return false;
      }
      return true;
    });
  }, [notes, isFiltering, listQuery]);

  const renderNoteRow = (n: NoteSummary, showPinIcon = false) => {
    const selected = n.id === selectedNoteId;
    const isDragging = draggingNoteId === n.id;

    return (
      <div
        key={`${showPinIcon ? "pin-" : ""}${n.id}`}
        draggable
        onDragStart={(e) => {
          setDraggingNoteId(n.id);
          e.dataTransfer.setData("text/plain", n.id);
          e.dataTransfer.effectAllowed = "move";
        }}
        onDragEnd={() => {
          setDraggingNoteId(null);
          setDropTarget(null);
        }}
        className={`group relative flex w-full items-center gap-1.5 rounded-[11px] border border-transparent px-2.5 py-1.5 transition-colors ${
          isDragging ? "opacity-45" : ""
        } ${
          selected
            ? "font-semibold text-foreground"
            : "text-muted-foreground hover:bg-foreground/[0.045] hover:text-foreground"
        }`}
      >
        {selected && (
          <motion.span
            layoutId={showPinIcon ? "active-pin-note-pill" : "active-note-row-pill"}
            transition={SPRING_SNAPPY}
            className="glass-active-row pointer-events-none absolute inset-0 rounded-[11px]"
          />
        )}
        <button
          type="button"
          onClick={() => actions.selectNote(n.id)}
          className="relative z-10 flex min-w-0 flex-1 items-center gap-2 text-left"
        >
          <span className="relative flex size-4 shrink-0 items-center justify-center">
            <GripVertical className="hidden size-3.5 cursor-grab text-muted-foreground/45 md:group-hover:block" />
            <EmbeddingBadge
              status={n.embedding_status}
              side="right"
              className="md:group-hover:hidden"
              fallback={
                showPinIcon ? (
                  <Pin
                    className={`size-3.5 md:group-hover:hidden ${
                      selected ? "text-primary" : "text-primary/75"
                    }`}
                  />
                ) : (
                  <FileText
                    className={`size-3.5 md:group-hover:hidden ${
                      selected ? "text-primary" : "text-muted-foreground/70"
                    }`}
                  />
                )
              }
            />
          </span>
          <TruncatedText
            text={n.title}
            side="right"
            className="min-w-0 flex-1 text-[13.5px] leading-6 md:text-[13px]"
          />
          {showPinIcon && (n.is_shared_with_me || (n.collaborator_count ?? 0) > 0) && (
            <SimpleTooltip
              content={
                n.is_shared_with_me && n.owner
                  ? t("collab.sharedByShort", { name: n.owner.display_name })
                  : t("collab.collaboratingTooltip", { count: n.collaborator_count ?? 0 })
              }
              side="right"
            >
              <span className="shrink-0 text-primary/80">
                <Users className="size-3" />
              </span>
            </SimpleTooltip>
          )}
          {n.is_shared && (
            <SimpleTooltip content={t("notes.sharedBadge")} side="right">
              <span className="shrink-0 text-emerald-500/85">
                <Globe className="size-3" />
              </span>
            </SimpleTooltip>
          )}
          {n.source_type === "mcp" && (
            <SimpleTooltip
              content={t("notes.aiTooltip", { label: n.source_label || "MCP" })}
              side="right"
            >
              <span className="shrink-0 text-violet-600/80 dark:text-violet-400">
                <Bot className="size-3" />
              </span>
            </SimpleTooltip>
          )}
        </button>

        {/* Fixed-size right slot so hovering never shifts row height or width */}
        <div className="relative z-10 flex h-6 w-9 shrink-0 items-center justify-end">
          <span className="hidden text-[11px] text-muted-foreground/65 tabular-nums transition-opacity md:inline md:group-hover:opacity-0 md:group-focus-within:opacity-0 group-has-[[data-popup-open]]:opacity-0">
            {dayjs(n.updated_at).format("MM/DD")}
          </span>

          <DropdownMenu>
            <SimpleTooltip content={t("notes.noteActions")} side="right">
              <DropdownMenuTrigger
                onClick={(e) => e.stopPropagation()}
                className="flex size-6 items-center justify-center rounded-md text-muted-foreground transition-opacity outline-none hover:bg-foreground/[0.08] hover:text-foreground md:absolute md:right-0 md:opacity-0 md:group-hover:opacity-100 md:focus-within:opacity-100 data-[popup-open]:opacity-100"
              >
                <MoreHorizontal className="size-3.5" />
              </DropdownMenuTrigger>
            </SimpleTooltip>
            <DropdownMenuContent align="end" className="w-44">
              {n.my_role !== "viewer" && (
                <>
                  <DropdownMenuItem onClick={() => actions.renameNote(n)}>
                    <Pencil className="size-3.5" />
                    {t("notes.rename")}
                  </DropdownMenuItem>
                  <DropdownMenuItem onClick={() => actions.togglePinNote(n)}>
                    {n.is_pinned ? <PinOff className="size-3.5" /> : <Pin className="size-3.5" />}
                    {n.is_pinned ? t("notes.unpinNote") : t("notes.pinNote")}
                  </DropdownMenuItem>
                  {n.my_role === "owner" && (
                    <DropdownMenuItem onClick={() => actions.moveNote(n)}>
                      <FolderInput className="size-3.5" />
                      {t("notes.moveToGroupMenu")}
                    </DropdownMenuItem>
                  )}
                </>
              )}
              <DropdownMenuItem
                onClick={() => actions.shareNote(n)}
              >
                <Share2 className="size-3.5" />
                {t("notes.shareNote")}
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => actions.exportNote(n)}>
                <Download className="size-3.5" />
                {t("notes.exportMd")}
              </DropdownMenuItem>
              {(n.my_role === "owner" || (n.my_role === "editor" && Boolean(n.group_id))) && (
                <>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem
                    variant="destructive"
                    onClick={() => actions.deleteNote(n)}
                  >
                    <Trash2 className="size-3.5" />
                    {t("notes.moveToTrash")}
                  </DropdownMenuItem>
                </>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>
    );
  };

  const renderGroupBranch = (nodes: NoteGroup[]) =>
    nodes.map((group) => {
      const expanded = expandedIds.has(group.id);
      const directNotes = notesByGroup.get(group.id) || [];
      const totalCount = countSubtreeNotes(group, notesByGroup);
      const isDropOver = dropTarget === group.id;

      return (
        <div
          key={group.id}
          className="select-none"
          onDragOver={(e) => {
            if (!draggingNoteId) return;
            e.preventDefault();
            e.stopPropagation();
            e.dataTransfer.dropEffect = "move";
            if (dropTarget !== group.id) setDropTarget(group.id);
          }}
          onDragLeave={(e) => {
            if (!draggingNoteId) return;
            e.stopPropagation();
            if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
              if (dropTarget === group.id) setDropTarget(null);
            }
          }}
          onDrop={(e) => {
            e.preventDefault();
            e.stopPropagation();
            const noteId = draggingNoteId || e.dataTransfer.getData("text/plain");
            setDraggingNoteId(null);
            setDropTarget(null);
            if (noteId) {
              actions.moveNoteToGroup(noteId, group.id);
            }
          }}
        >
          {/* Folder Row */}
          <div
            className={`group flex items-center gap-1 rounded-[10px] px-2 py-2 transition-all md:py-1.5 ${
              isDropOver
                ? "bg-accent ring-1 ring-primary/50"
                : "hover:bg-foreground/[0.045]"
            }`}
          >
            <button
              type="button"
              onClick={() => actions.toggleGroup(group.id)}
              className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
            >
              <motion.span
                animate={{ rotate: expanded ? 90 : 0 }}
                transition={SPRING_SNAPPY}
                className="flex size-4 shrink-0 items-center justify-center text-muted-foreground/70"
              >
                <ChevronRight className="size-3.5" />
              </motion.span>
              {expanded || isDropOver ? (
                <FolderOpen className="size-4 shrink-0 text-primary" />
              ) : (
                <Folder className="size-4 shrink-0 text-primary/75" />
              )}
              <TruncatedText
                text={group.name}
                side="right"
                className="min-w-0 flex-1 text-[13.5px] font-medium text-foreground/90 md:text-[13px]"
              />
            </button>

            {isDropOver ? (
              <span className="shrink-0 rounded-md bg-primary/15 px-1.5 py-0.5 text-[10px] font-medium text-primary">
                {t("notes.dropToMoveIn")}
              </span>
            ) : (
              /* Fixed-size right slot: count aligned right, swapped to actions on hover (same as notes) */
              <div className="relative flex h-6 w-12.5 shrink-0 items-center justify-end">
                {totalCount > 0 && (
                  <span className="hidden pr-0.5 text-[11px] text-muted-foreground/65 tabular-nums transition-opacity md:inline md:group-hover:opacity-0 md:group-focus-within:opacity-0 group-has-[[data-popup-open]]:opacity-0">
                    {totalCount}
                  </span>
                )}

                <div className="flex items-center gap-0.5 transition-opacity md:absolute md:right-0 md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100 group-has-[[data-popup-open]]:opacity-100">
                  {group.my_role !== "viewer" && (
                    <SimpleTooltip content={t("notes.newNoteInGroup")} side="top">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          actions.createNote(group.id);
                        }}
                        className="flex size-6 items-center justify-center rounded-md text-muted-foreground hover:bg-foreground/[0.07] hover:text-foreground"
                      >
                        <Plus className="size-3.5" />
                      </button>
                    </SimpleTooltip>
                  )}

                  <DropdownMenu>
                    <SimpleTooltip content={t("notes.groupActions")} side="right">
                      <DropdownMenuTrigger
                        onClick={(e) => e.stopPropagation()}
                        className="flex size-6 items-center justify-center rounded-md text-muted-foreground outline-none hover:bg-foreground/[0.07] hover:text-foreground"
                      >
                        <MoreHorizontal className="size-3.5" />
                      </DropdownMenuTrigger>
                    </SimpleTooltip>
                    <DropdownMenuContent align="end" className="w-44">
                      {group.my_role !== "viewer" && (
                        <>
                          <DropdownMenuItem onClick={() => actions.createNote(group.id)}>
                            <Plus className="size-3.5" />
                            {t("notes.newNote")}
                          </DropdownMenuItem>
                          <DropdownMenuItem onClick={() => actions.createGroup(group.id)}>
                            <FolderPlus className="size-3.5" />
                            {t("notes.newSubgroup")}
                          </DropdownMenuItem>
                          {group.my_role === "owner" && (
                            <DropdownMenuItem onClick={() => actions.importNotes(group.id)}>
                              <Upload className="size-3.5" />
                              {t("notes.importMdHere")}
                            </DropdownMenuItem>
                          )}
                          <DropdownMenuSeparator />
                        </>
                      )}
                      {(group.my_role === "owner" ||
                        (group.my_role === "editor" && Boolean(group.parent_id))) && (
                        <DropdownMenuItem onClick={() => actions.renameGroup(group)}>
                          <Pencil className="size-3.5" />
                          {t("notes.rename")}
                        </DropdownMenuItem>
                      )}
                      <DropdownMenuItem onClick={() => actions.shareGroup(group)}>
                        <Users className="size-3.5" />
                        {t("collab.folderCollaborators")}
                      </DropdownMenuItem>
                      {(group.my_role === "owner" ||
                        (group.my_role === "editor" && Boolean(group.parent_id))) && (
                        <>
                          <DropdownMenuSeparator />
                          <DropdownMenuItem
                            variant="destructive"
                            onClick={() => actions.deleteGroup(group)}
                          >
                            <Trash2 className="size-3.5" />
                            {t("notes.deleteGroup")}
                          </DropdownMenuItem>
                        </>
                      )}
                    </DropdownMenuContent>
                  </DropdownMenu>
                </div>
              </div>
            )}
          </div>

          {/* Indented Children & Direct Notes with Hairline Tree Guide */}
          <AnimatePresence initial={false}>
            {expanded && (
              <motion.div
                initial={{ height: 0, opacity: 0, y: -6 }}
                animate={{ height: "auto", opacity: 1, y: 0 }}
                exit={{ height: 0, opacity: 0, y: -6 }}
                transition={SPRING_GENTLE}
                className="overflow-hidden"
              >
                <div className="mt-0.5 ml-3.5 space-y-0.5 border-l border-border/70 pl-2">
                  {group.children.length > 0 && renderGroupBranch(group.children)}
                  {directNotes.map((n) => renderNoteRow(n))}
                  {group.children.length === 0 && directNotes.length === 0 && (
                    <button
                      type="button"
                      onClick={() => actions.createNote(group.id)}
                      className="flex w-full items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs text-muted-foreground/65 transition-colors hover:bg-foreground/[0.03] hover:text-foreground"
                    >
                      <Plus className="size-3" />
                      {t("notes.emptyGroupHint")}
                    </button>
                  )}
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      );
    });

  const sidebarTreeContent = (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      {/* Compact Single-Row Search & New Note Controls */}
      <div className="flex items-center gap-1.5 px-1 pb-2.5 md:px-0">
        <div className="glass-pill flex h-8.5 min-w-0 flex-1 items-center gap-2 rounded-[11px] px-2.5 transition-colors focus-within:border-primary/60">
          <Search className="size-3.5 shrink-0 text-muted-foreground/75" />
          <input
            placeholder={t("notes.filterPlaceholder")}
            value={listQuery}
            onChange={(e) => setListQuery(e.target.value)}
            className="min-w-0 flex-1 bg-transparent text-xs text-foreground outline-none placeholder:text-muted-foreground/70"
          />
          {listQuery && (
            <button
              type="button"
              onClick={() => setListQuery("")}
              className="shrink-0 text-muted-foreground hover:text-foreground"
            >
              <X className="size-3.5" />
            </button>
          )}
        </div>

        <SimpleTooltip content={t("notes.newNote")} side="bottom">
          <Button
            size="icon-sm"
            className="size-8.5 shrink-0 rounded-[11px] shadow-2xs"
            onClick={() => actions.createNote(null)}
          >
            <Plus className="size-4" />
          </Button>
        </SimpleTooltip>

        <DropdownMenu>
          <SimpleTooltip content={t("notes.moreActions")} side="bottom">
            <DropdownMenuTrigger className="flex size-8.5 shrink-0 items-center justify-center rounded-[11px] text-muted-foreground transition-colors outline-none hover:bg-foreground/[0.06] hover:text-foreground">
              <MoreHorizontal className="size-4" />
            </DropdownMenuTrigger>
          </SimpleTooltip>
          <DropdownMenuContent align="end" className="w-48">
            <DropdownMenuItem onClick={() => actions.createGroup(null)}>
              <FolderPlus className="size-3.5" />
              {t("notes.newGroup")}
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={() => actions.importNotes(null)}>
              <Upload className="size-3.5" />
              {t("notes.importMd")}
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => actions.exportAll()}>
              <FileArchive className="size-3.5" />
              {t("notes.exportAllZip")}
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      {/* Unified Tree / Filtered Search Results */}
      <motion.div layoutScroll className="flex-1 overflow-y-auto pr-0.5 pb-24 md:pb-4">
        {loading ? (
          <div className="py-12 text-center text-xs text-muted-foreground">
            {t("common.loading")}
          </div>
        ) : isFiltering ? (
          <div className="space-y-1 pt-1">
            <div className="flex items-center justify-between px-2 pb-1 text-[11px] text-muted-foreground">
              <span>{t("notes.matchResults", { count: filteredNotes.length })}</span>
              <button
                type="button"
                onClick={() => setListQuery("")}
                className="text-primary hover:underline"
              >
                {t("notes.backToTree")}
              </button>
            </div>
            {filteredNotes.length === 0 ? (
              <div className="py-10 text-center text-xs text-muted-foreground">
                {t("notes.noMatchingNotes")}
              </div>
            ) : (
              filteredNotes.map((n) => {
                const selected = n.id === selectedNoteId;
                const gName = n.group_id ? groupNameMap.get(n.group_id) : null;
                return (
                  <button
                    key={n.id}
                    type="button"
                    onClick={() => actions.selectNote(n.id)}
                    className={`flex w-full flex-col gap-1 rounded-xl px-2.5 py-2 text-left transition-colors ${
                      selected
                        ? "bg-card text-foreground shadow-xs"
                        : "hover:bg-foreground/[0.045]"
                    }`}
                  >
                    <div className="flex items-center gap-1.5">
                      <EmbeddingBadge
                        status={n.embedding_status}
                        side="right"
                        className="size-3.5"
                        fallback={
                          <FileText
                            className={`size-3.5 shrink-0 ${
                              selected ? "text-primary" : "text-muted-foreground/70"
                            }`}
                          />
                        }
                      />
                      <TruncatedText
                        text={n.title}
                        side="right"
                        className="min-w-0 flex-1 text-[13px] font-medium"
                      />
                      {gName && (
                        <span className="ml-auto shrink-0 rounded-md bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                          {gName}
                        </span>
                      )}
                    </div>
                    {n.excerpt && (
                      <p className="line-clamp-1 pl-5 text-[11.5px] text-muted-foreground">
                        {n.excerpt}
                      </p>
                    )}
                  </button>
                );
              })
            )}
          </div>
        ) : (
          <div className="space-y-4 pt-0.5">
            {pinnedNotes.length > 0 && (
              <div className="space-y-0.5">
                <div className="px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                  {t("notes.pinnedSection")}
                </div>
                {pinnedNotes.map((n) => renderNoteRow(n, true))}
              </div>
            )}

            <div className="space-y-0.5">
              <div className="flex items-center justify-between px-2.5 pb-1">
                <span className="text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                  {t("notes.directorySection")}
                </span>
                <button
                  type="button"
                  onClick={() => actions.createGroup(null)}
                  className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] text-muted-foreground transition-colors hover:bg-foreground/[0.05] hover:text-foreground"
                >
                  <FolderPlus className="size-3" />
                  {t("notes.groupShort")}
                </button>
              </div>

              {ownGroups.length === 0 && ownRootNotes.length === 0 ? (
                <div className="flex flex-col items-center px-3 py-10 text-center">
                  <MeowEmptyCat variant="writing" size={48} className="mb-2 opacity-85" />
                  <div className="text-xs font-medium text-foreground/80">
                    {t("notes.emptyNotesTitle")}
                  </div>
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    {t("notes.emptyNotesDesc")}
                  </p>
                </div>
              ) : (
                <>
                  {renderGroupBranch(ownGroups)}

                  <div
                    onDragOver={(e) => {
                      if (!draggingNoteId) return;
                      e.preventDefault();
                      e.dataTransfer.dropEffect = "move";
                      if (dropTarget !== "__root__") setDropTarget("__root__");
                    }}
                    onDragLeave={(e) => {
                      if (!draggingNoteId) return;
                      if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                        if (dropTarget === "__root__") setDropTarget(null);
                      }
                    }}
                    onDrop={(e) => {
                      e.preventDefault();
                      const noteId = draggingNoteId || e.dataTransfer.getData("text/plain");
                      setDraggingNoteId(null);
                      setDropTarget(null);
                      if (noteId) {
                        actions.moveNoteToGroup(noteId, null);
                      }
                    }}
                    className={`min-h-10 rounded-xl transition-all ${
                      ownGroups.length > 0 ? "mt-2 border-t border-border/50 pt-2" : ""
                    } ${dropTarget === "__root__" ? "bg-accent ring-1 ring-primary/45" : ""}`}
                  >
                    {draggingNote?.group_id && (
                      <div
                        className={`mb-1.5 rounded-lg border border-dashed px-2.5 py-1.5 text-center text-[11px] transition-colors ${
                          dropTarget === "__root__"
                            ? "border-primary bg-accent font-medium text-accent-foreground"
                            : "border-border text-muted-foreground"
                        }`}
                      >
                        {t("notes.dropToMoveIn")} · {t("common.rootDirectory")}
                      </div>
                    )}
                    <div className="space-y-0.5">{ownRootNotes.map((n) => renderNoteRow(n))}</div>
                  </div>
                </>
              )}
            </div>

            {(sharedGroups.length > 0 || sharedStandaloneNotes.length > 0) && (
              <div className="space-y-0.5 border-t border-border/50 pt-3">
                <div className="flex items-center gap-1.5 px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                  <Users className="size-3 text-primary/80" />
                  <span>{t("collab.sharedWithMeSection")}</span>
                </div>
                {sharedGroups.length > 0 && renderGroupBranch(sharedGroups)}
                {sharedStandaloneNotes.length > 0 && (
                  <div className="space-y-0.5">
                    {sharedStandaloneNotes.map((n) => renderNoteRow(n))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </motion.div>
    </div>
  );

  return (
    <>
      <SidebarPortal>{sidebarTreeContent}</SidebarPortal>

      {/* Mobile List View (shown when no note is open on small screens) */}
      {!selectedNoteId && (
        <div className="flex h-full w-full flex-col bg-transparent p-3 md:hidden">
          {sidebarTreeContent}
        </div>
      )}
    </>
  );
});
