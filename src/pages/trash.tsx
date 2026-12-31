import { useAbortableLoad } from "@/hooks/use-abortable-load";
import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { AnimatePresence, motion } from "motion/react";
import {
  BookOpen,
  Library,
  Brain,
  CheckSquare,
  Columns3,
  FileText,
  Folder,
  FolderKanban,
  Kanban,
  Layers,
  ListChecks,
  ListTodo,
  Paperclip,
  RotateCcw,
  Sparkles,
  Ticket,
  Trash2,
} from "lucide-react";
import { useAuth } from "@/context/auth-context";
import { api, getApiError } from "@/lib/api";
import { SPRING_GENTLE, SPRING_SNAPPY } from "@/lib/motion";
import type { TrashItem } from "@/types/api";
import { SidebarExpandLogoButton, SidebarPortal } from "@/components/layout/app-shell";
import { MobileBackButton } from "@/components/layout/mobile-back-button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { MeowEmptyCat } from "@/components/ui/meow-logo";
import { toast } from "@/components/ui/toast";
import { TruncatedText } from "@/components/ui/truncated-tooltip";
import { Button } from "@/components/ui/button";

type TrashType = TrashItem["resource_type"];
type TrashFilter = "all" | Exclude<TrashType, "todo_subtask" | "task_subtask"> | "subtask";

const TYPE_ICONS = {
  note: FileText,
  todo: CheckSquare,
  todo_list: ListTodo,
  todo_subtask: ListChecks,
  task: Kanban,
  task_project: FolderKanban,
  task_column: Columns3,
  task_subtask: ListChecks,
  memory: Brain,
  note_group: Folder,
  knowledge_base: Library,
  knowledge_document: BookOpen,
  file: Paperclip,
  invite_code: Ticket,
  embedding_model: Sparkles,
} satisfies Record<TrashType, unknown>;

function filterOf(type: TrashType): TrashFilter {
  return type === "todo_subtask" || type === "task_subtask" ? "subtask" : type;
}

export default function TrashPage() {
  const { t } = useTranslation();
  const { user, refreshMe } = useAuth();
  const [items, setItems] = useState<TrashItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState<TrashFilter>("all");
  const [purgeTarget, setPurgeTarget] = useState<TrashItem | null>(null);
  const [emptyConfirmOpen, setEmptyConfirmOpen] = useState(false);

  const loadTrash = useCallback(async (signal?: AbortSignal) => {
    if (!signal) setLoading(true);
    try {
      const res = await api.get<TrashItem[]>("/trash", { signal });
      setItems(res.data);
    } catch (err) {
      if (signal?.aborted) return;
      toast.add({ title: getApiError(err, t("trash.loadFailed")), type: "error" });
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [t]);

  useAbortableLoad(loadTrash);

  const handleRestore = async (item: TrashItem) => {
    try {
      await api.post(`/trash/${item.resource_type}/${item.id}/restore`);
      toast.add({ title: t("trash.restoredToast", { title: item.title }), type: "success" });
      await loadTrash();
    } catch (err) {
      toast.add({ title: getApiError(err, t("trash.restoreFailed")), type: "error" });
    }
  };

  const handlePurge = async (item: TrashItem) => {
    try {
      await api.delete(`/trash/${item.resource_type}/${item.id}`);
      toast.add({ title: t("trash.purgedToast", { title: item.title }), type: "info" });
      await loadTrash();
      void refreshMe();
    } catch (err) {
      toast.add({ title: getApiError(err, t("trash.deleteFailed")), type: "error" });
    }
  };

  const handleEmpty = async () => {
    try {
      const res = await api.delete<{ purged: number }>("/trash/empty");
      toast.add({
        title: t("trash.emptiedToast", { count: res.data.purged }),
        type: "info",
      });
      await loadTrash();
      void refreshMe();
    } catch (err) {
      toast.add({ title: getApiError(err, t("trash.emptyFailed")), type: "error" });
    }
  };

  const countOf = (id: TrashFilter) =>
    id === "all" ? items.length : items.filter((i) => filterOf(i.resource_type) === id).length;
  const filtered =
    filter === "all" ? items : items.filter((i) => filterOf(i.resource_type) === filter);

  const filterTabs = (
    [
      { id: "all", label: t("trash.filterAll"), icon: Layers },
      { id: "note", label: t("trash.filterNotes"), icon: FileText },
      { id: "todo", label: t("trash.filterTodos"), icon: CheckSquare },
      { id: "todo_list", label: t("trash.filterTodoLists"), icon: ListTodo },
      { id: "task", label: t("trash.filterTasks"), icon: Kanban },
      { id: "task_project", label: t("trash.filterTaskProjects"), icon: FolderKanban },
      { id: "task_column", label: t("trash.filterTaskColumns"), icon: Columns3 },
      { id: "subtask", label: t("trash.filterSubtasks"), icon: ListChecks },
      { id: "memory", label: t("trash.filterMemories"), icon: Brain },
      { id: "knowledge_base", label: t("trash.typeKnowledgeBase"), icon: Library },
      { id: "knowledge_document", label: t("trash.typeKnowledgeDocument"), icon: BookOpen },
      { id: "note_group", label: t("trash.filterGroups"), icon: Folder },
      { id: "file", label: t("trash.filterFiles"), icon: Paperclip },
      { id: "embedding_model", label: t("trash.typeEmbeddingModel"), icon: Sparkles },
      ...(user?.is_superadmin
        ? ([{ id: "invite_code", label: t("trash.typeInviteCode"), icon: Ticket }] as const)
        : []),
    ] as const
  ).map((tab) => ({ ...tab, count: countOf(tab.id) }));

  const typeLabels: Record<Exclude<TrashType, "memory">, string> = {
    note: t("trash.typeNote"),
    todo: t("trash.typeTodo"),
    todo_list: t("trash.typeTodoList"),
    todo_subtask: t("trash.typeSubtask"),
    task: t("trash.typeTask"),
    task_project: t("trash.typeTaskProject"),
    task_column: t("trash.typeTaskColumn"),
    task_subtask: t("trash.typeSubtask"),
    note_group: t("trash.typeGroup"),
    knowledge_base: t("trash.typeKnowledgeBase"),
    knowledge_document: t("trash.typeKnowledgeDocument"),
    file: t("trash.typeFile"),
    invite_code: t("trash.typeInviteCode"),
    embedding_model: t("trash.typeEmbeddingModel"),
  };

  return (
    <div className="flex h-full flex-col overflow-hidden bg-transparent">
      {/* Desktop Unified Sidebar Filters */}
      <SidebarPortal>
        <motion.div layoutScroll className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto pr-0.5">
          <div className="space-y-0.5">
            <div className="px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
              {t("trash.sidebarTitle")}
            </div>
            {filterTabs.map(({ id, label, count, icon: Icon }) => {
              const active = filter === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => setFilter(id)}
                  className={`relative flex h-8.5 w-full items-center gap-2.5 rounded-[11px] border border-transparent px-2.5 text-[13px] transition-colors ${
                    active
                      ? "font-semibold text-foreground"
                      : "text-muted-foreground hover:bg-foreground/[0.045] hover:text-foreground"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="trash-filter-pill"
                      transition={SPRING_SNAPPY}
                      className="glass-active-row pointer-events-none absolute inset-0 rounded-[11px]"
                    />
                  )}
                  <Icon className={`relative z-10 size-3.5 ${active ? "text-primary" : ""}`} />
                  <span className="relative z-10 flex-1 text-left">{label}</span>
                  <span className="relative z-10 text-[11px] text-muted-foreground tabular-nums">
                    {count}
                  </span>
                </button>
              );
            })}
          </div>
        </motion.div>
      </SidebarPortal>

      {/* Main Sheet Header */}
      <div className="relative flex h-12.5 shrink-0 items-center justify-center gap-2 border-b border-border/60 px-4 md:justify-between md:px-5">
        <MobileBackButton />
        <div className="flex items-center gap-2">
          <SidebarExpandLogoButton />
          <h1 className="text-base font-semibold tracking-tight md:text-sm md:font-bold">{t("trash.title")}</h1>
          <span className="hidden rounded-full md:inline-block bg-secondary px-2 py-0.5 text-[11px] text-muted-foreground tabular-nums">
            {t("trash.countBadge", { count: items.length })}
          </span>
        </div>

        <Button
          variant="destructive"
          size="sm"
          aria-label={t("trash.emptyButton")}
          className="absolute right-2 size-10 rounded-[10px] text-xs md:static md:h-8 md:w-auto md:px-3"
          disabled={items.length === 0}
          onClick={() => setEmptyConfirmOpen(true)}
        >
          <Trash2 className="size-3.5" />
          <span className="hidden md:inline">{t("trash.emptyButton")}</span>
        </Button>
      </div>

      {/* Mobile Horizontal Filters */}
      <div className="no-scrollbar flex shrink-0 items-center gap-1.5 overflow-x-auto border-b border-border/60 bg-secondary/50 px-3.5 py-2 md:hidden">
        {filterTabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setFilter(tab.id)}
            className={`shrink-0 rounded-full px-3 py-1 text-xs font-medium whitespace-nowrap transition-colors ${
              filter === tab.id
                ? "bg-primary text-primary-foreground"
                : "bg-card text-muted-foreground"
            }`}
          >
            {tab.label} ({tab.count})
          </button>
        ))}
      </div>

      <div className="flex-1 overflow-y-auto px-4 pt-5 pb-[calc(1.5rem+env(safe-area-inset-bottom))] sm:px-7 sm:pt-6 md:pb-6">
        {loading ? (
          <div className="py-16 text-center text-xs text-muted-foreground">
            {t("common.loading")}
          </div>
        ) : filtered.length === 0 ? (
          <div className="mx-auto mt-10 flex max-w-sm flex-col items-center rounded-3xl border border-dashed border-border bg-secondary/40 px-6 py-14 text-center">
            <MeowEmptyCat variant="sleeping" size={68} className="mb-3" />
            <div className="text-sm font-semibold">{t("trash.emptyTitle")}</div>
            <p className="mt-1.5 text-xs leading-5 text-muted-foreground">
              {t("trash.emptyDesc")}
            </p>
          </div>
        ) : (
          <div className="mx-auto max-w-4xl space-y-2.5">
            <AnimatePresence mode="popLayout">
            {filtered.map((item, idx) => {
              const TypeIcon = TYPE_ICONS[item.resource_type];
              return (
              <motion.div
                key={`${item.resource_type}-${item.id}`}
                layout
                initial={{ opacity: 0, y: 16, scale: 0.98 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, x: -36, scale: 0.96 }}
                whileHover={{ y: -2 }}
                transition={{ ...SPRING_GENTLE, delay: Math.min(idx * 0.045, 0.25) }}
                className="glass-card flex flex-col justify-between gap-3 rounded-[16px] p-4 transition-colors hover:border-primary/40 sm:flex-row sm:items-center"
              >
                <div className="min-w-0 flex-1 space-y-1.5">
                  <div className="flex items-center gap-2">
                    <span className="flex size-7 shrink-0 items-center justify-center rounded-xl bg-accent text-accent-foreground">
                      <TypeIcon className="size-3.5" />
                    </span>
                    <TruncatedText text={item.title} side="top" className="text-sm font-semibold" />
                    <span className="shrink-0 rounded-full bg-muted px-2 py-0.5 text-[10.5px] font-medium text-muted-foreground">
                      {item.resource_type === "memory"
                        ? t("trash.typeMemory", { tier: String(item.extra.tier || "") })
                        : typeLabels[item.resource_type]}
                    </span>
                  </div>
                  {item.preview && (
                    <p className="line-clamp-1 pl-9 text-xs text-muted-foreground">{item.preview}</p>
                  )}
                  <div className="pl-9 text-[11px] text-muted-foreground">
                    {t("trash.deletedAt", {
                      time: dayjs(item.deleted_at).format("YYYY-MM-DD HH:mm"),
                    })}
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-2 pl-9 sm:pl-0">
                  <Button
                    variant="outline"
                    size="sm"
                    className="flex-1 rounded-xl sm:flex-none"
                    onClick={() => void handleRestore(item)}
                  >
                    <RotateCcw className="size-3.5" />
                    {t("trash.restoreButton")}
                  </Button>
                  <Button
                    variant="destructive"
                    size="sm"
                    className="flex-1 rounded-xl sm:flex-none"
                    onClick={() => setPurgeTarget(item)}
                  >
                    {t("trash.purgeButton")}
                  </Button>
                </div>
              </motion.div>
              );
            })}
            </AnimatePresence>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={Boolean(purgeTarget)}
        onOpenChange={(open) => !open && setPurgeTarget(null)}
        title={t("trash.purgeConfirmTitle")}
        description={t("trash.purgeConfirmDesc", { title: purgeTarget?.title || "" })}
        confirmLabel={t("trash.purgeButton")}
        destructive
        onConfirm={() => {
          if (purgeTarget) void handlePurge(purgeTarget);
        }}
      />

      <ConfirmDialog
        open={emptyConfirmOpen}
        onOpenChange={setEmptyConfirmOpen}
        title={t("trash.emptyConfirmTitle")}
        description={t("trash.emptyConfirmDesc")}
        confirmLabel={t("trash.confirmEmpty")}
        destructive
        onConfirm={handleEmpty}
      />
    </div>
  );
}
