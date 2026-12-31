import { useAbortableLoad } from "@/hooks/use-abortable-load";
import { covers } from "@/components/tasks/plan-covers";
import { PlanAgenda, PlanHeader, type PlanView } from "@/components/tasks/plan-views";
import { LinkedNotePicker } from "@/components/memories/linked-note-picker";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type DragEvent,
  type FormEvent,
} from "react";
import { useNavigate, useOutlet, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { AnimatePresence, motion } from "motion/react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Bot,
  Calendar,
  Check,
  ChevronDown,
  ChevronRight,
  FileText,
  ListChecks,
  MoreHorizontal,
  PanelLeft,
  Pencil,
  Plus,
  Search,
  Trash2,
  Users,
  X,
} from "lucide-react";
import i18n from "@/i18n";
import { api, getApiError } from "@/lib/api";
import { SPRING_GENTLE, SPRING_SNAPPY } from "@/lib/motion";
import type {
  FriendItem,
  TaskBoard,
  TaskColumn,
  TaskColumnCategory,
  PlanCover,
  PlanTemplate,
  TaskIssueType,
  TaskItem,
  TaskPriority,
  TaskProject,
  TaskSubtask,
} from "@/types/api";
import { CollaboratorsDialog } from "@/components/collaboration/collaborators-dialog";
import { CatAvatar } from "@/components/ui/cat-avatar";
import { SidebarExpandLogoButton, SidebarPortal } from "@/components/layout/app-shell";
import { TaskEditor } from "@/components/tasks/task-editor";
import { TASK_ISSUE_TYPE_META, TASK_PRIORITY_META } from "@/components/tasks/task-meta";
import { TODO_LIST_COLORS, getListDotClass, getListDotStyle, isCustomHexColor, resolveListHex } from "@/components/todos/todo-meta";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { MeowEmptyCat } from "@/components/ui/meow-logo";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { TruncatedText } from "@/components/ui/truncated-tooltip";
import { toast } from "@/components/ui/toast";
import { useIsMobile } from "@/hooks/use-mobile";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import {
  ResponsiveModal,
  ResponsiveModalBody,
  ResponsiveModalFooter,
  ResponsiveModalHeader,
  ResponsiveModalTitle,
} from "@/components/ui/responsive-modal";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { numberText, optionalText, requiredText } from "@/lib/validation";

const ACTIVE_PROJECT_KEY = "meow_memo_active_task_project";

function readSavedProjectId(): string | null {
  try {
    return localStorage.getItem(ACTIVE_PROJECT_KEY);
  } catch {
    return null;
  }
}

const projectSchema = z.object({
  name: requiredText(120),
  stages: z.string(),
  icon: optionalText(32),
  key: z.string().trim().regex(/^([A-Z][A-Z0-9]{1,9})?$/i, {
    error: () => i18n.t("validation.planKey"),
  }),
});
const splitStages = (text: string) => text.split("\n").map((v) => v.trim()).filter(Boolean);
const customProjectSchema = projectSchema.extend({
  stages: z
    .string()
    .refine((text) => splitStages(text).length >= 2, {
      error: () => i18n.t("validation.stagesCount"),
    })
    .refine((text) => new Set(splitStages(text)).size === splitStages(text).length, {
      error: () => i18n.t("validation.stagesUnique"),
    })
    .refine((text) => splitStages(text).every((name) => name.length <= 80), {
      error: () => i18n.t("validation.stagesLength", { max: 80 }),
    }),
});
const laneSchema = z.object({ name: requiredText(80), wip: numberText(1, 999, { optional: true }) });
const quickSchema = z.object({ title: requiredText(255) });

export default function TasksPage() {
  const { t, i18n } = useTranslation();
  const locale = i18n.language.startsWith("en") ? "en" : "zh-CN";
  const navigate = useNavigate();
  const isMobile = useIsMobile();
  const editorPage = useOutlet();
  const showingBoard = !editorPage;
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedTaskId = searchParams.get("id");
  const requestedProjectId = searchParams.get("project");

  const [projects, setProjects] = useState<TaskProject[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(() =>
    requestedProjectId || readSavedProjectId(),
  );
  const [loadedBoard, setBoard] = useState<TaskBoard | null>(null);
  const board = loadedBoard?.project.id === selectedProjectId ? loadedBoard : null;
  const [loadingProjects, setLoadingProjects] = useState(true);
  const [loadingBoard, setLoadingBoard] = useState(false);

  // Filters
  const [editingProject, setEditingProject] = useState<TaskProject | null>(null);
  const [view, setView] = useState<PlanView>("board");
  const [templates, setTemplates] = useState<PlanTemplate[]>([]);
  const [template, setTemplate] = useState("general");
  const [customStages, setCustomStages] = useState("");
  const [icon, setIcon] = useState("");
  const [cover, setCover] = useState<PlanCover | null>(null);
  const [noteId, setNoteId] = useState("");
  const [archived, setArchived] = useState(false);
  const [savingProject, setSavingProject] = useState(false);
  const stageNames = splitStages(customStages);
  const [typeFilter, setTypeFilter] = useState<"all" | TaskIssueType>("all");
  const [priorityFilter, setPriorityFilter] = useState<"all" | TaskPriority>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");

  // Mobile states
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const [mobileSearchOpen, setMobileSearchOpen] = useState(false);
  const [mobileActiveLaneId, setMobileActiveLaneId] = useState<string | null>(null);

  // Card UI states
  const [expandedTaskIds, setExpandedTaskIds] = useState<Set<string>>(() => new Set());
  const [quickAddLaneId, setQuickAddLaneId] = useState<string | null>(null);
  const [quickAddTitle, setQuickAddTitle] = useState("");
  const [quickAdding, setQuickAdding] = useState(false);

  // Drag-and-drop state
  const [draggingTaskId, setDraggingTaskId] = useState<string | null>(null);
  const [dragOverLaneId, setDragOverLaneId] = useState<string | null>(null);
  const [dragOverTaskId, setDragOverTaskId] = useState<string | null>(null);

  // Task Editor Dialog (Desktop)
  const [editorDialog, setEditorDialog] = useState<{
    task?: TaskItem;
    defaultColumnId?: string | null;
  } | null>(null);

  // Project Dialog
  const [projectDialogOpen, setProjectDialogOpen] = useState(false);
  const [projName, setProjName] = useState("");
  const [projKey, setProjKey] = useState("");
  const [projDesc, setProjDesc] = useState("");
  const [projColor, setProjColor] = useState("violet");
  const [projFriends, setProjFriends] = useState<FriendItem[]>([]);
  const [selectedProjCollabIds, setSelectedProjCollabIds] = useState<string[]>([]);
  const [collabProjectTarget, setCollabProjectTarget] = useState<TaskProject | null>(null);
  const [deleteProjectTarget, setDeleteProjectTarget] = useState<TaskProject | null>(null);

  // Swimlane Dialog
  const [laneDialogOpen, setLaneDialogOpen] = useState(false);
  const [editingLane, setEditingLane] = useState<TaskColumn | null>(null);
  const [laneName, setLaneName] = useState("");
  const [laneCategory, setLaneCategory] = useState<TaskColumnCategory>("todo");
  const [laneColor, setLaneColor] = useState("sky");
  const [laneWip, setLaneWip] = useState("");
  const projectForm = useValidation(
    !editingProject && template === "custom" ? customProjectSchema : projectSchema,
    { name: projName, stages: customStages, icon, key: projKey },
  );
  const laneForm = useValidation(laneSchema, { name: laneName, wip: laneWip });
  const quickForm = useValidation(quickSchema, { title: quickAddTitle });
  const [deleteLaneTarget, setDeleteLaneTarget] = useState<TaskColumn | null>(null);

  const handledRequestedTaskRef = useRef<string | null>(null);
  const boardSeqRef = useRef(0);

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(searchQuery.trim()), 200);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  const loadProjects = useCallback(async (signal?: AbortSignal) => {
    try {
      const res = await api.get<TaskProject[]>("/task-projects", { signal });
      setProjects(res.data);
      setSelectedProjectId((prev) => {
        if (requestedProjectId && res.data.some((p) => p.id === requestedProjectId)) {
          return requestedProjectId;
        }
        if (prev && res.data.some((p) => p.id === prev)) return prev;
        return res.data.find(p => !p.archived_at)?.id ?? res.data[0]?.id ?? null;
      });
    } catch (err) {
      if (signal?.aborted) return;
      toast.add({ title: getApiError(err, t("tasks.loadFailed")), type: "error" });
    } finally {
      if (!signal?.aborted) setLoadingProjects(false);
    }
  }, [requestedProjectId, t]);

  const loadBoard = useCallback(
    async (projectId: string, silent = false, signal?: AbortSignal) => {
      const seq = ++boardSeqRef.current;
      if (!silent) setLoadingBoard(true);
      try {
        const params: Record<string, string> = {
          today: dayjs().format("YYYY-MM-DD"),
        };

        if (typeFilter !== "all") params.issue_type = typeFilter;
        if (priorityFilter !== "all") params.priority = priorityFilter;
        if (debouncedQuery) params.q = debouncedQuery;
        const res = await api.get<TaskBoard>(`/task-projects/${projectId}/board`, { params, signal });
        if (signal?.aborted || seq !== boardSeqRef.current) return;
        setBoard(res.data);
        setProjects((prev) =>
          prev.map((p) => (p.id === res.data.project.id ? res.data.project : p)),
        );
      } catch (err) {
        if (signal?.aborted || seq !== boardSeqRef.current) return;
        toast.add({ title: getApiError(err, t("tasks.loadFailed")), type: "error" });
      } finally {
        if (seq === boardSeqRef.current) setLoadingBoard(false);
      }
    },
    [debouncedQuery, priorityFilter, typeFilter, t],
  );

  useAbortableLoad(loadProjects, showingBoard);

  const loadSelectedBoard = useCallback(async (signal: AbortSignal) => {
    if (!selectedProjectId) return;
    try {
      localStorage.setItem(ACTIVE_PROJECT_KEY, selectedProjectId);
    } catch {
      // Storage can be unavailable in private browsing.
    }
    await loadBoard(selectedProjectId, false, signal);
  }, [loadBoard, selectedProjectId]);
  useAbortableLoad(loadSelectedBoard, showingBoard);

  // Sync mobile active lane when board changes
  const activeMobileLaneId = useMemo(() => {
    if (!board || board.lanes.length === 0) return null;
    if (mobileActiveLaneId && board.lanes.some((l) => l.column.id === mobileActiveLaneId)) {
      return mobileActiveLaneId;
    }
    return board.lanes[0].column.id;
  }, [board, mobileActiveLaneId]);

  // Deep-link ?id=<taskId> from Global Search
  useEffect(() => {
    if (!requestedTaskId || handledRequestedTaskRef.current === requestedTaskId) return;
    handledRequestedTaskRef.current = requestedTaskId;
    if (isMobile) {
      void navigate(`/tasks/${requestedTaskId}/edit`, { state: { from: "/tasks" } });
      return;
    }
    void api
      .get<TaskItem>(`/tasks/${requestedTaskId}`)
      .then(({ data }) => {
        setSelectedProjectId(data.project_id);
        setEditorDialog({ task: data });
        setSearchParams({}, { replace: true });
      })
      .catch(() => {
        // ignore missing task
      });
  }, [isMobile, navigate, requestedTaskId, setSearchParams]);

  const activeProject = useMemo(
    () => projects.find((p) => p.id === selectedProjectId) ?? null,
    [projects, selectedProjectId],
  );
  const ownProjects = useMemo(
    () => projects.filter((p) => !p.archived_at && !p.is_shared_with_me && (p.collaborator_count ?? 0) === 0),
    [projects],
  );
  const sharedProjects = useMemo(
    () => projects.filter((p) => !p.archived_at && (p.is_shared_with_me || (p.collaborator_count ?? 0) > 0)),
    [projects],
  );
  const isBoardReadOnly = activeProject?.my_role === "viewer";

  const reloadAll = useCallback(async () => {
    await loadProjects();
    if (selectedProjectId) {
      await loadBoard(selectedProjectId, true);
    }
  }, [loadBoard, loadProjects, selectedProjectId]);

  // Silent auto-refresh on focus & short interval for multi-friend board collaboration
  useEffect(() => {
    if (!showingBoard || !selectedProjectId) return;
    const onFocus = () => void reloadAll();
    const timer = window.setInterval(() => void reloadAll(), 20000);
    window.addEventListener("focus", onFocus);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", onFocus);
    };
  }, [reloadAll, selectedProjectId, showingBoard]);

  function openTaskEditor(task?: TaskItem, defaultColumnId?: string | null) {
    if (!activeProject) return;
    if (isMobile) {
      if (task) {
        void navigate(`/tasks/${task.id}/edit`, { state: { from: "/tasks" } });
      } else {
        const q = new URLSearchParams();
        q.set("project_id", activeProject.id);
        const colId = defaultColumnId ?? activeMobileLaneId;
        if (colId) q.set("column_id", colId);
        void navigate(`/tasks/new?${q.toString()}`, { state: { from: "/tasks" } });
      }
    } else {
      setEditorDialog({ task, defaultColumnId });
    }
  }

  function selectPlan(id: string) {
    if (requestedProjectId) setSearchParams({}, {replace:true});
    setSelectedProjectId(id);
    setSearchQuery("");
    setPriorityFilter("all");
    setTypeFilter("all");
    setMobileDrawerOpen(false);
    setQuickAddLaneId(null);
  }

  const advancedFilters = activeProject && (
    <details className="px-2 text-xs" open={typeFilter !== "all"}>
      <summary className="cursor-pointer py-2 text-muted-foreground">{t("tasks.advanced")}</summary>
      <select className="w-full rounded-lg bg-secondary p-2" aria-label={t("tasks.typeLabel")}
        value={typeFilter} onChange={event => setTypeFilter(event.target.value as typeof typeFilter)}>
        <option value="all">{t("tasks.typeAll")}</option>
        {(["task", "story", "bug", "epic"] as const).map(type =>
          <option key={type} value={type}>{t(TASK_ISSUE_TYPE_META[type].labelKey)}</option>)}
      </select>
    </details>
  );
  const archivedPlans = projects.filter(plan => plan.archived_at);
  const archiveSection = archivedPlans.length > 0 && (
    <details className="px-2 py-1 text-xs" open={!!activeProject?.archived_at}>
      <summary className="cursor-pointer py-2 text-muted-foreground">{t("tasks.archived")} · {archivedPlans.length}</summary>
      {archivedPlans.map(plan => (
        <button key={plan.id} onClick={() => selectPlan(plan.id)}
          aria-pressed={selectedProjectId === plan.id}
          className="block w-full truncate rounded-lg px-2 py-2 text-left hover:bg-secondary aria-pressed:bg-accent">
          {plan.icon} {plan.name}
        </button>
      ))}
    </details>
  );

  // Project CRUD
  function openCreateProject() {
    setEditingProject(null);
    setTemplate("general");
    setCustomStages("");
    setCover(null);
    setNoteId("");
    setIcon("📋");
    setArchived(false);
    api.get<PlanTemplate[]>("/task-projects/templates", {params: {locale}})
      .then(res => setTemplates(res.data))
      .catch(err => toast.add({title: getApiError(err, t("tasks.loadFailed")),type:"error"}));
    setProjName("");
    setProjKey("");
    setProjDesc("");
    setProjColor("violet");
    setSelectedProjCollabIds([]);
    projectForm.reset();
    setProjectDialogOpen(true);
    api
      .get<FriendItem[]>("/friends")
      .then((res) => setProjFriends(res.data))
      .catch(() => setProjFriends([]));
  }

  function openEditProject(p: TaskProject) {
    setEditingProject(p);
    setCover(p.cover);
    setIcon(p.icon ?? "");
    setNoteId(p.linked_note_id ?? "");
    setArchived(!!p.archived_at);
    setProjName(p.name);
    setProjKey(p.key);
    setProjDesc(p.description || "");
    setProjColor(p.color || "violet");
    setSelectedProjCollabIds([]);
    projectForm.reset();
    setProjectDialogOpen(true);
  }

  async function handleSaveProject() {
    const name = projName.trim();
    if (savingProject || !projectForm.validate()) return;
    setSavingProject(true);
    try {
      if (editingProject) {
        await api.patch(`/task-projects/${editingProject.id}`, {
          name, icon, cover, archived,
          linked_note_id: noteId === (editingProject.linked_note_id ?? "") ? undefined : noteId || null,
          key: projKey.trim() ? projKey.trim().toUpperCase() : undefined,
          description: projDesc.trim(),
          color: projColor,
        });
        toast.add({ title: t("tasks.projectUpdatedToast", { name }), type: "success" });
        setProjectDialogOpen(false);
        await reloadAll();
      } else {
        const res = await api.post<TaskProject>("/task-projects", {
          name, icon, cover, locale, linked_note_id: noteId || null,
          template: template === "custom" ? "general" : template,
          columns: template === "custom" ? stageNames.map((name,i) => ({
            name, category: i === 0 ? "todo" : i === stageNames.length-1 ? "done" : "in_progress",
          })) : undefined,
          key: projKey.trim() ? projKey.trim().toUpperCase() : null,
          description: projDesc.trim(),
          color: projColor,
          collaborator_ids: selectedProjCollabIds,
        });
        setProjectDialogOpen(false);
        selectPlan(res.data.id);
        toast.add({ title: t("tasks.projectCreatedToast", { name }), type: "success" });
        if (!requestedProjectId) await loadProjects();
      }
    } catch (err) {
      toast.add({ title: getApiError(err, t("tasks.projectOpFailed")), type: "error" });
    } finally {
      setSavingProject(false);
    }
  }

  async function handleDeleteProject(p: TaskProject) {
    try {
      await api.delete(`/task-projects/${p.id}`);
      toast.add({ title: t("tasks.projectDeletedToast", { name: p.name }), type: "info" });
      if (selectedProjectId === p.id) {
        setSelectedProjectId(null);
      }
      await loadProjects();
    } catch (err) {
      toast.add({ title: getApiError(err, t("tasks.projectOpFailed")), type: "error" });
    }
  }

  // Swimlane CRUD
  function openCreateLane() {
    setEditingLane(null);
    setLaneName("");
    setLaneCategory("in_progress");
    setLaneColor("sky");
    setLaneWip("");
    laneForm.reset();
    setLaneDialogOpen(true);
  }

  function openEditLane(col: TaskColumn) {
    setEditingLane(col);
    setLaneName(col.name);
    setLaneCategory(col.category);
    setLaneColor(col.color || "slate");
    setLaneWip(col.wip_limit ? String(col.wip_limit) : "");
    laneForm.reset();
    setLaneDialogOpen(true);
  }

  async function handleSaveLane() {
    if (!activeProject || !laneForm.validate()) return;
    const wipNum = laneWip.trim() ? Number(laneWip.trim()) : null;
    try {
      if (editingLane) {
        await api.patch(`/task-projects/${activeProject.id}/columns/${editingLane.id}`, {
          name: laneName.trim(),
          category: laneCategory,
          color: laneColor,
          wip_limit: wipNum,
        });
        toast.add({ title: t("tasks.laneUpdatedToast", { name: laneName.trim() }), type: "success" });
      } else {
        await api.post(`/task-projects/${activeProject.id}/columns`, {
          name: laneName.trim(),
          category: laneCategory,
          color: laneColor,
          wip_limit: wipNum,
        });
        toast.add({ title: t("tasks.laneCreatedToast", { name: laneName.trim() }), type: "success" });
      }
      setLaneDialogOpen(false);
      await loadBoard(activeProject.id, true);
    } catch (err) {
      toast.add({ title: getApiError(err, t("tasks.laneOpFailed")), type: "error" });
    }
  }

  async function handleShiftLane(col: TaskColumn, direction: -1 | 1) {
    if (!activeProject || !board) return;
    const ids = board.lanes.map((l) => l.column.id);
    const idx = ids.indexOf(col.id);
    const nextIdx = idx + direction;
    if (idx === -1 || nextIdx < 0 || nextIdx >= ids.length) return;
    [ids[idx], ids[nextIdx]] = [ids[nextIdx], ids[idx]];
    try {
      await api.post(`/task-projects/${activeProject.id}/columns/reorder`, { column_ids: ids });
      await loadBoard(activeProject.id, true);
    } catch (err) {
      toast.add({ title: getApiError(err, t("tasks.laneOpFailed")), type: "error" });
    }
  }

  async function handleDeleteLane(col: TaskColumn) {
    if (!activeProject || !board) return;
    const fallback = board.lanes.find((l) => l.column.id !== col.id)?.column;
    try {
      await api.delete(`/task-projects/${activeProject.id}/columns/${col.id}`, {
        params: fallback ? { target_column_id: fallback.id } : undefined,
      });
      toast.add({ title: t("tasks.laneDeletedToast", { name: col.name }), type: "info" });
      await loadBoard(activeProject.id, true);
    } catch (err) {
      toast.add({ title: getApiError(err, t("tasks.laneOpFailed")), type: "error" });
    }
  }

  // Task Actions
  async function handleQuickAddInLane(e: FormEvent, laneId: string) {
    e.preventDefault();
    if (!activeProject || quickAdding || !quickForm.validate()) return;
    setQuickAdding(true);
    try {
      await api.post<TaskItem>("/tasks", {
        project_id: activeProject.id,
        column_id: laneId,
        title: quickAddTitle.trim(),
        issue_type: typeFilter === "all" ? "task" : typeFilter,

        priority: priorityFilter !== "all" ? priorityFilter : "medium",
      });
      setQuickAddTitle("");
      setQuickAddLaneId(null);
      toast.add({ title: t("tasks.createdToast"), type: "success" });
      await loadBoard(activeProject.id, true);
    } catch (err) {
      toast.add({ title: getApiError(err, t("tasks.createFailed")), type: "error" });
    } finally {
      setQuickAdding(false);
    }
  }

  async function handleMoveTask(task: TaskItem, targetColumnId: string, targetIndex?: number) {
    if (!board || !activeProject) return;
    const targetLane = board.lanes.find((l) => l.column.id === targetColumnId);
    if (!targetLane) return;

    // Optimistic board update
    const prevBoard = board;
    const nextLanes = board.lanes.map((lane) => {
      const without = lane.tasks.filter((item) => item.id !== task.id);
      if (lane.column.id !== targetColumnId) {
        return {
          column: { ...lane.column, task_count: without.length },
          tasks: without,
        };
      }
      const movedTask: TaskItem = {
        ...task,
        column_id: targetColumnId,
        column_name: targetLane.column.name,
        column_category: targetLane.column.category,
        is_completed: targetLane.column.category === "done",
      };
      const idx =
        targetIndex === undefined
          ? without.length
          : Math.max(0, Math.min(targetIndex, without.length));
      const updated = [...without];
      updated.splice(idx, 0, movedTask);
      return {
        column: { ...lane.column, task_count: updated.length },
        tasks: updated,
      };
    });
    setBoard({ ...board, lanes: nextLanes });

    try {
      await api.post(`/tasks/${task.id}/move`, {
        target_column_id: targetColumnId,
        target_index: targetIndex,
      });
      if (task.column_id !== targetColumnId) {
        toast.add({ title: t("tasks.movedToast", { lane: targetLane.column.name }), type: "success" });
      }
      await loadBoard(activeProject.id, true);
    } catch (err) {
      setBoard(prevBoard);
      toast.add({ title: getApiError(err, t("tasks.moveFailed")), type: "error" });
    }
  }

  async function handleDeleteTask(task: TaskItem) {
    if (!activeProject) return;
    try {
      await api.delete(`/tasks/${task.id}`);
      toast.add({ title: t("tasks.deletedToast"), type: "info" });
      await loadBoard(activeProject.id, true);
    } catch (err) {
      toast.add({ title: getApiError(err, t("tasks.deleteFailed")), type: "error" });
    }
  }

  async function handleToggleInlineSubtask(task: TaskItem, sub: TaskSubtask) {
    const nextDone = !sub.is_completed;
    const nextStatus = nextDone ? "done" : "todo";
    setBoard((prev) =>
      prev
        ? {
            ...prev,
            lanes: prev.lanes.map((lane) => ({
              ...lane,
              tasks: lane.tasks.map((item) =>
                item.id === task.id
                  ? {
                      ...item,
                      subtasks: item.subtasks.map((s) =>
                        s.id === sub.id ? { ...s, is_completed: nextDone, status: nextStatus } : s,
                      ),
                    }
                  : item,
              ),
            })),
          }
        : prev,
    );
    try {
      await api.patch(`/tasks/${task.id}/subtasks/${sub.id}`, { status: nextStatus });
    } catch (err) {
      toast.add({ title: getApiError(err, t("tasks.subtaskOpFailed")), type: "error" });
      if (activeProject) await loadBoard(activeProject.id, true);
    }
  }

  // HTML5 Drag Handlers
  function onCardDragStart(e: DragEvent<HTMLElement>, task: TaskItem) {
    setDraggingTaskId(task.id);
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", task.id);
  }

  function onCardDragEnd() {
    setDraggingTaskId(null);
    setDragOverLaneId(null);
    setDragOverTaskId(null);
  }

  function onLaneDragOver(e: DragEvent<HTMLElement>, laneId: string) {
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    if (dragOverLaneId !== laneId) setDragOverLaneId(laneId);
  }

  function onCardDragOver(e: DragEvent<HTMLElement>, laneId: string, taskId: string) {
    e.preventDefault();
    e.stopPropagation();
    e.dataTransfer.dropEffect = "move";
    if (dragOverLaneId !== laneId) setDragOverLaneId(laneId);
    if (dragOverTaskId !== taskId) setDragOverTaskId(taskId);
  }

  function onDropIntoLane(e: DragEvent<HTMLElement>, laneId: string, beforeTaskId?: string) {
    e.preventDefault();
    e.stopPropagation();
    const taskId = draggingTaskId || e.dataTransfer.getData("text/plain");
    setDraggingTaskId(null);
    setDragOverLaneId(null);
    setDragOverTaskId(null);
    if (!taskId || !board) return;

    const task = board.lanes.flatMap((l) => l.tasks).find((item) => item.id === taskId);
    if (!task) return;

    const destLane = board.lanes.find((l) => l.column.id === laneId);
    if (!destLane) return;

    let targetIndex: number | undefined;
    if (beforeTaskId && beforeTaskId !== task.id) {
      const filtered = destLane.tasks.filter((item) => item.id !== task.id);
      const idx = filtered.findIndex((item) => item.id === beforeTaskId);
      if (idx !== -1) targetIndex = idx;
    } else if (task.column_id === laneId && !beforeTaskId) {
      return;
    }
    void handleMoveTask(task, laneId, targetIndex);
  }

  if (editorPage) {
    return editorPage;
  }

  const hasActiveFilters =
    typeFilter !== "all" || priorityFilter !== "all" || Boolean(debouncedQuery);

  const deleteLaneFallback =
    deleteLaneTarget && board
      ? board.lanes.find((l) => l.column.id !== deleteLaneTarget.id)?.column
      : null;

  // Render single task card (used on both Desktop swimlane and Mobile lane list)
  const renderTaskCard = (task: TaskItem, laneId: string) => {
    const prioMeta = TASK_PRIORITY_META[task.priority];
    const PrioIcon = prioMeta.icon;
    const subTotal = task.subtasks.length;
    const subDone = task.subtasks.filter((s) => s.status === "done").length;
    const isSubExpanded = expandedTaskIds.has(task.id);
    const isDragging = draggingTaskId === task.id;
    const isDropBefore = dragOverTaskId === task.id && draggingTaskId !== task.id;

    return (
      <article
        key={task.id}
        draggable={!isMobile && !isBoardReadOnly}
        onDragStart={(e) => {
          if (!isBoardReadOnly) onCardDragStart(e, task);
        }}
        onDragEnd={onCardDragEnd}
        onDragOver={(e) => {
          if (!isBoardReadOnly) onCardDragOver(e, laneId, task.id);
        }}
        onDrop={(e) => {
          if (!isBoardReadOnly) onDropIntoLane(e, laneId, task.id);
        }}
        onClick={() => openTaskEditor(task)}
        className={`glass-card group relative cursor-pointer rounded-2xl p-3.5 transition-all hover:border-primary/45 ${
          isDragging ? "scale-[0.98] opacity-40" : ""
        } ${isDropBefore ? "ring-2 ring-primary/65" : ""} ${
          task.is_completed ? "opacity-80" : ""
        }`}
      >

        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-1.5">
            <h3 className={`line-clamp-2 break-words text-sm font-medium ${task.is_completed ? "text-muted-foreground line-through" : ""}`}>
              {task.title}
            </h3>
            {task.source_type === "mcp" && (
              <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-accent/80 px-1.5 py-0.5 text-[10px] font-medium text-accent-foreground">
                <Bot className="size-2.5" />
                {task.source_label || t("common.ai")}
              </span>
            )}
          </div>

          <div onClick={(e) => e.stopPropagation()}>
            <DropdownMenu>
              <DropdownMenuTrigger
                aria-label={t("tasks.cardActions")}
                className="flex size-6 items-center justify-center rounded-lg text-muted-foreground transition-opacity outline-none hover:bg-foreground/[0.06] hover:text-foreground md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100 group-has-[[data-popup-open]]:opacity-100"
              >
                <MoreHorizontal className="size-3.5" />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-40">
                <DropdownMenuItem onClick={() => openTaskEditor(task)}>
                  <Pencil className="size-3.5" />
                  {isBoardReadOnly ? t("notes.viewPreview") : t("common.edit")}
                </DropdownMenuItem>
                {!isBoardReadOnly && board && board.lanes.length > 1 && (
                  <DropdownMenuSub>
                    <DropdownMenuSubTrigger>
                      <ArrowRight className="size-3.5" />
                      {t("tasks.moveToLane")}
                    </DropdownMenuSubTrigger>
                    <DropdownMenuSubContent className="w-40">
                      {board.lanes
                        .filter((l) => l.column.id !== task.column_id)
                        .map((l) => (
                          <DropdownMenuItem
                            key={l.column.id}
                            onClick={() => void handleMoveTask(task, l.column.id)}
                          >
                            <span
                              className={`size-2 rounded-full ${getListDotClass(l.column.color)}`}
                              style={getListDotStyle(l.column.color)}
                            />
                            <span className="truncate">{l.column.name}</span>
                          </DropdownMenuItem>
                        ))}
                    </DropdownMenuSubContent>
                  </DropdownMenuSub>
                )}
                {!isBoardReadOnly && (
                  <>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem
                      variant="destructive"
                      onClick={() => void handleDeleteTask(task)}
                    >
                      <Trash2 className="size-3.5" />
                      {t("common.delete")}
                    </DropdownMenuItem>
                  </>
                )}
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </div>

        {task.description && (
          <p className="mt-1 line-clamp-2 text-[11.5px] leading-relaxed text-muted-foreground">
            {task.description}
          </p>
        )}

        {/* Subtask Progress & Expandable Inline Checklist */}
        {subTotal > 0 && (
          <div className="mt-2.5" onClick={(e) => e.stopPropagation()}>
            <button
              type="button"
              onClick={() =>
                setExpandedTaskIds((prev) => {
                  const next = new Set(prev);
                  if (next.has(task.id)) next.delete(task.id);
                  else next.add(task.id);
                  return next;
                })
              }
              className="flex w-full items-center gap-2 rounded-lg bg-secondary/65 px-2 py-1 text-[11px] text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
            >
              <ListChecks className="size-3 shrink-0 text-primary/80" />
              <span className="tabular-nums font-medium">
                {subDone}/{subTotal}
              </span>
              <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-foreground/[0.08]">
                <div
                  className="h-full rounded-full bg-emerald-500 transition-all"
                  style={{ width: `${Math.round((subDone / subTotal) * 100)}%` }}
                />
              </div>
              {isSubExpanded ? (
                <ChevronDown className="size-3 shrink-0" />
              ) : (
                <ChevronRight className="size-3 shrink-0" />
              )}
            </button>

            <AnimatePresence initial={false}>
              {isSubExpanded && (
                <motion.div
                  initial={{ height: 0, opacity: 0 }}
                  animate={{ height: "auto", opacity: 1 }}
                  exit={{ height: 0, opacity: 0 }}
                  transition={SPRING_GENTLE}
                  className="mt-1.5 space-y-1 overflow-hidden pl-0.5"
                >
                  {task.subtasks.map((sub) => (
                    <label
                      key={sub.id}
                      className="flex cursor-pointer items-center gap-2 rounded-lg px-1.5 py-1 text-[11.5px] transition-colors hover:bg-secondary/60"
                    >
                      <Checkbox
                        disabled={isBoardReadOnly}
                        checked={sub.is_completed}
                        onCheckedChange={() => void handleToggleInlineSubtask(task, sub)}
                      />
                      <span
                        className={`min-w-0 flex-1 truncate ${
                          sub.is_completed ? "text-muted-foreground line-through" : "text-foreground"
                        }`}
                      >
                        {sub.title}
                      </span>
                    </label>
                  ))}
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        )}

        {/* Footer Metadata Row */}
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5 text-[11px]">
          <span
            className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 font-medium ${prioMeta.badgeClass}`}
          >
            <PrioIcon className={`size-2.75 ${prioMeta.iconClass}`} />
            <span>{t(prioMeta.labelKey)}</span>
          </span>

          {task.due_date && (
            <span
              className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 font-medium tabular-nums ${
                task.is_overdue
                  ? "bg-rose-500/12 text-rose-600 dark:text-rose-400"
                  : "bg-secondary/80 text-muted-foreground"
              }`}
            >
              <Calendar className="size-2.75" />
              <span>
                {task.is_overdue
                  ? `${t("tasks.overdueBadge")} · ${dayjs(task.due_date).format("MM-DD")}`
                  : dayjs(task.due_date).format("MM-DD")}
              </span>
            </span>
          )}

          {task.linked_note_id && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                navigate(`/notes?id=${task.linked_note_id}`);
              }}
              className="inline-flex items-center gap-1 rounded-md bg-accent/65 px-1.5 py-0.5 font-medium text-primary hover:bg-accent"
            >
              <FileText className="size-2.75" />
              <span>{t("tasks.linkedNote")}</span>
            </button>
          )}

          {task.assignee && (
            <span className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-1.5 py-0.5 text-[10.5px] font-medium text-foreground">
              <CatAvatar preset={task.assignee.avatar} className="size-3.5" />
              <span className="max-w-20 truncate">{task.assignee.display_name}</span>
            </span>
          )}

          {task.tags.slice(0, 2).map((tg) => (
            <span
              key={tg}
              className="rounded-md bg-muted/80 px-1.5 py-0.5 text-[10.5px] text-muted-foreground"
            >
              #{tg}
            </span>
          ))}
          {task.tags.length > 2 && (
            <span className="text-[10.5px] text-muted-foreground/80">
              +{task.tags.length - 2}
            </span>
          )}
        </div>
      </article>
    );
  };

  return (
    <div className="relative flex h-full flex-col overflow-hidden bg-transparent">
      {/* Desktop Unified Sidebar Controls */}
      <SidebarPortal>
        <motion.div layoutScroll className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto pr-0.5">
          {/* Search + New Task */}
          <div className="flex items-center gap-1.5">
            <div className="glass-pill flex h-8.5 min-w-0 flex-1 items-center gap-2 rounded-[11px] px-2.5 transition-colors focus-within:border-primary/60">
              <Search className="size-3.5 shrink-0 text-muted-foreground/75" />
              <input
                placeholder={t("tasks.filterPlaceholder")}
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="min-w-0 flex-1 bg-transparent text-xs text-foreground outline-none placeholder:text-muted-foreground/70"
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery("")}
                  className="shrink-0 text-muted-foreground hover:text-foreground"
                >
                  <X className="size-3.5" />
                </button>
              )}
            </div>
            <SimpleTooltip content={t("tasks.newTask")} side="bottom">
              <Button
                size="icon-sm"
                disabled={!activeProject || isBoardReadOnly}
                className="size-8.5 shrink-0 rounded-[11px]"
                onClick={() => openTaskEditor()}
              >
                <Plus className="size-4" />
              </Button>
            </SimpleTooltip>
          </div>

          {/* Projects Directory */}
          <div className="space-y-0.5">
            <div className="flex items-center justify-between px-2.5 pb-1">
              <span className="text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                {t("tasks.projectsSection")}
              </span>
              <SimpleTooltip content={t("tasks.newProject")} side="right">
                <button
                  type="button"
                  aria-label={t("tasks.newProject")}
                  onClick={openCreateProject}
                  className="flex size-5 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-foreground/[0.06] hover:text-foreground"
                >
                  <Plus className="size-3.5" />
                </button>
              </SimpleTooltip>
            </div>

            {ownProjects.length === 0 && !loadingProjects ? (
              <div className="px-2.5 py-2 text-[11.5px] text-muted-foreground/75">
                {t("tasks.projectEmptyHint")}
              </div>
            ) : (
              ownProjects.map((proj) => {
                const active = selectedProjectId === proj.id;
                return (
                  <div
                    key={proj.id}
                    className={`group relative flex h-9 items-center rounded-[11px] border border-transparent px-2.5 text-[13px] transition-colors ${
                      active
                        ? "font-semibold text-foreground"
                        : "text-muted-foreground hover:bg-foreground/[0.045] hover:text-foreground"
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="tasks-project-pill"
                        transition={SPRING_SNAPPY}
                        className="glass-active-row pointer-events-none absolute inset-0 rounded-[11px]"
                      />
                    )}
                    <button
                      type="button"
                      onClick={() => selectPlan(proj.id)}
                      className="relative z-10 flex min-w-0 flex-1 items-center gap-2 text-left"
                    >
                      <span
                        className={`size-2 shrink-0 rounded-full ${getListDotClass(proj.color)}`}
                        style={getListDotStyle(proj.color)}
                      />
                      <span className="max-w-10 truncate text-sm">{proj.icon}</span>
                      <TruncatedText text={proj.name} side="right" className="min-w-0 flex-1" />
                    </button>

                    <div className="relative z-10 flex h-6 w-7 shrink-0 items-center justify-end">
                      <span className="text-[11px] text-muted-foreground/75 tabular-nums transition-opacity group-hover:opacity-0 group-focus-within:opacity-0 group-has-[[data-popup-open]]:opacity-0">
                        {proj.open_count}
                      </span>
                      <DropdownMenu>
                        <DropdownMenuTrigger
                          aria-label={t("tasks.cardActions")}
                          className="absolute inset-0 flex items-center justify-end text-muted-foreground opacity-0 outline-none transition-opacity hover:text-foreground group-hover:opacity-100 group-focus-within:opacity-100 group-has-[[data-popup-open]]:opacity-100"
                        >
                          <MoreHorizontal className="size-3.5" />
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end" className="w-40">
                          <DropdownMenuItem onClick={() => openEditProject(proj)}>
                            <Pencil className="size-3.5" />
                            {t("tasks.editProject")}
                          </DropdownMenuItem>
                          <DropdownMenuItem onClick={() => setCollabProjectTarget(proj)}>
                            <Users className="size-3.5" />
                            {t("collab.manageMembersBtn")}
                          </DropdownMenuItem>
                          <DropdownMenuSeparator />
                          <DropdownMenuItem
                            variant="destructive"
                            onClick={() => setDeleteProjectTarget(proj)}
                          >
                            <Trash2 className="size-3.5" />
                            {t("tasks.deleteProject")}
                          </DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </div>
                  </div>
                );
              })
            )}
          </div>

          {/* Shared with Me Projects */}
          {sharedProjects.length > 0 && (
            <div className="space-y-0.5 border-t border-border/50 pt-3">
              <div className="flex items-center gap-1.5 px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                <Users className="size-3 text-primary/80" />
                <span>{t("collab.sharedWithMeSection")}</span>
              </div>
              {sharedProjects.map((proj) => {
                const active = selectedProjectId === proj.id;
                return (
                  <div
                    key={proj.id}
                    className={`group relative flex h-9 items-center rounded-[11px] border border-transparent px-2.5 text-[13px] transition-colors ${
                      active
                        ? "font-semibold text-foreground"
                        : "text-muted-foreground hover:bg-foreground/[0.045] hover:text-foreground"
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="tasks-project-pill"
                        transition={SPRING_SNAPPY}
                        className="glass-active-row pointer-events-none absolute inset-0 rounded-[11px]"
                      />
                    )}
                    <button
                      type="button"
                      onClick={() => selectPlan(proj.id)}
                      className="relative z-10 flex min-w-0 flex-1 items-center gap-2 text-left"
                    >
                      <span
                        className={`size-2 shrink-0 rounded-full ${getListDotClass(proj.color)}`}
                        style={getListDotStyle(proj.color)}
                      />
                      <span className="max-w-10 truncate text-sm">{proj.icon}</span>
                      <TruncatedText
                        text={
                          proj.is_shared_with_me && proj.owner
                            ? `${proj.name} · ${proj.owner.display_name}`
                            : proj.name
                        }
                        side="right"
                        className="min-w-0 flex-1"
                      />
                    </button>

                    <div className="relative z-10 flex h-6 w-7 shrink-0 items-center justify-end">
                      <span className="text-[11px] text-muted-foreground/75 tabular-nums transition-opacity group-hover:opacity-0 group-focus-within:opacity-0 group-has-[[data-popup-open]]:opacity-0">
                        {proj.open_count}
                      </span>
                      <DropdownMenu>
                        <DropdownMenuTrigger
                          aria-label={t("tasks.cardActions")}
                          className="absolute inset-0 flex items-center justify-end text-muted-foreground opacity-0 outline-none transition-opacity hover:text-foreground group-hover:opacity-100 group-focus-within:opacity-100 group-has-[[data-popup-open]]:opacity-100"
                        >
                          <MoreHorizontal className="size-3.5" />
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end" className="w-40">
                          {proj.my_role === "owner" && (
                            <DropdownMenuItem onClick={() => openEditProject(proj)}>
                              <Pencil className="size-3.5" />
                              {t("tasks.editProject")}
                            </DropdownMenuItem>
                          )}
                          <DropdownMenuItem onClick={() => setCollabProjectTarget(proj)}>
                            <Users className="size-3.5" />
                            {t("collab.manageMembersBtn")}
                          </DropdownMenuItem>
                          {proj.my_role === "owner" && (
                            <>
                              <DropdownMenuSeparator />
                              <DropdownMenuItem
                                variant="destructive"
                                onClick={() => setDeleteProjectTarget(proj)}
                              >
                                <Trash2 className="size-3.5" />
                                {t("tasks.deleteProject")}
                              </DropdownMenuItem>
                            </>
                          )}
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {archiveSection}
          {advancedFilters}
        </motion.div>
      </SidebarPortal>

      {/* Main Sheet Single-Row Header */}
      <div className="flex h-12.5 shrink-0 items-center justify-between gap-2 border-b border-border/60 px-3 sm:px-5">
        {/* Mobile: Tappable Project Drawer Trigger */}
        <div className="flex min-w-0 items-center gap-1.5 md:hidden">
          <button
            type="button"
            aria-label={t("tasks.openDrawer")}
            onClick={() => setMobileDrawerOpen(true)}
            className="-ml-1 flex min-w-0 items-center gap-2 rounded-xl px-2 py-1.5 text-left transition-colors active:bg-foreground/[0.06]"
          >
            <PanelLeft className="size-4 shrink-0 text-muted-foreground" />
            {activeProject && (
              <span
                className={`size-2 shrink-0 rounded-full ${getListDotClass(activeProject.color)}`}
                style={getListDotStyle(activeProject.color)}
              />
            )}
            <span className="truncate text-[15px] font-bold tracking-tight">
              {activeProject ? [activeProject.icon,activeProject.name].filter(Boolean).join(" ") : t("tasks.title")}
            </span>
            {board && (
              <span className="shrink-0 rounded-full bg-secondary px-1.5 py-0.5 text-[11px] font-medium text-muted-foreground tabular-nums">
                {board.total_tasks}
              </span>
            )}
          </button>
        </div>

        {/* Desktop plan heading */}
        <div className="hidden min-w-0 items-center gap-2 md:flex">
          <SidebarExpandLogoButton />
          {activeProject && (
            <>
              <span
                className={`size-2.5 shrink-0 rounded-full ${getListDotClass(activeProject.color)}`}
                style={getListDotStyle(activeProject.color)}
              />
              <span className="max-w-10 truncate text-sm">{activeProject.icon}</span>
            </>
          )}
          <h1 className="truncate text-sm font-bold tracking-tight">
            {activeProject ? activeProject.name : t("tasks.title")}
          </h1>
          {board && (
            <span className="shrink-0 rounded-full bg-secondary px-2 py-0.5 text-[11px] text-muted-foreground tabular-nums">
              {t("tasks.countBadge", { count: board.total_tasks })}
            </span>
          )}
        </div>

        {/* Header Right Controls */}
        <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
          {/* Mobile collapsible search toggle */}
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label={t("tasks.toggleSearch")}
            onClick={() => {
              setMobileSearchOpen((prev) => {
                if (prev) setSearchQuery("");
                return !prev;
              });
            }}
            className={`size-8 rounded-xl md:hidden ${
              mobileSearchOpen || searchQuery
                ? "bg-accent text-accent-foreground"
                : "text-muted-foreground"
            }`}
          >
            <Search className="size-4" />
          </Button>

          {/* Desktop Priority Filter Select */}
          {activeProject && (
            <Select
              value={priorityFilter}
              onValueChange={(val) => setPriorityFilter((val || "all") as "all" | TaskPriority)}
            >
              <SelectTrigger className="hidden h-8 w-32 rounded-[10px] bg-secondary/80 text-xs md:inline-flex">
                <SelectValue>
                  {priorityFilter === "all" ? (
                    t("tasks.priorityAll")
                  ) : (
                    <span className="inline-flex items-center gap-1.5">
                      {(() => {
                        const PIcon = TASK_PRIORITY_META[priorityFilter].icon;
                        return (
                          <PIcon
                            className={`size-3 shrink-0 ${TASK_PRIORITY_META[priorityFilter].iconClass}`}
                          />
                        );
                      })()}
                      <span>{t(TASK_PRIORITY_META[priorityFilter].labelKey)}</span>
                    </span>
                  )}
                </SelectValue>
              </SelectTrigger>
              <SelectContent align="end">
                <SelectItem value="all">{t("tasks.priorityAll")}</SelectItem>
                {(["urgent", "high", "medium", "low"] as const).map((p) => {
                  const meta = TASK_PRIORITY_META[p];
                  const Icon = meta.icon;
                  return (
                    <SelectItem key={p} value={p}>
                      <span className="inline-flex items-center gap-2">
                        <Icon className={`size-3.5 ${meta.iconClass}`} />
                        <span>{t(meta.labelKey)}</span>
                      </span>
                    </SelectItem>
                  );
                })}
              </SelectContent>
            </Select>
          )}

          {activeProject && (
            <Button
              size="sm"
              variant="outline"
              className="h-8 rounded-[10px] px-2.5 text-xs"
              onClick={() => setCollabProjectTarget(activeProject)}
            >
              <Users className="size-3.5 text-primary" />
              <span className="hidden sm:inline">{t("collab.membersShort")}</span>
              {(activeProject.collaborator_count ?? 0) > 0 && (
                <span className="rounded-full bg-primary/12 px-1.5 text-[10.5px] font-semibold text-primary tabular-nums">
                  {(activeProject.collaborator_count ?? 0) + 1}
                </span>
              )}
            </Button>
          )}

          {activeProject && !isBoardReadOnly && (
            <Button
              size="sm"
              variant="outline"
              className="hidden h-8 rounded-[10px] px-2.5 text-xs md:inline-flex"
              onClick={openCreateLane}
            >
              <Plus className="size-3.5" />
              <span>{t("tasks.newLane")}</span>
            </Button>
          )}

          {(!activeProject || !isBoardReadOnly) && (
            <Button
              size="sm"
              aria-label={activeProject ? t("tasks.newTask") : t("tasks.newProject")}
              className="size-8 shrink-0 rounded-[10px] p-0 text-xs md:w-auto md:px-3"
              onClick={() => (activeProject ? openTaskEditor() : openCreateProject())}
            >
              <Plus className="size-4 md:size-3.5" />
              <span className="hidden md:inline">
                {activeProject ? t("tasks.newTask") : t("tasks.newProject")}
              </span>
            </Button>
          )}
        </div>
      </div>

      {/* Mobile Collapsible Search Bar */}
      <AnimatePresence initial={false}>
        {(mobileSearchOpen || searchQuery) && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={SPRING_GENTLE}
            className="shrink-0 overflow-hidden border-b border-border/60 bg-secondary/45 md:hidden"
          >
            <div className="relative px-3.5 py-2">
              <Search className="pointer-events-none absolute top-1/2 left-6 size-3.5 -translate-y-1/2 text-muted-foreground" />
              <Input
                autoFocus={mobileSearchOpen}
                placeholder={t("tasks.filterPlaceholder")}
                className="h-9 rounded-xl bg-card pr-8 pl-8.5 text-xs"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery("")}
                  className="absolute top-1/2 right-5.5 -translate-y-1/2 rounded-md p-1 text-muted-foreground hover:text-foreground"
                >
                  <X className="size-3.5" />
                </button>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {activeProject && <PlanHeader board={hasActiveFilters ? null : board} refresh={reloadAll} plan={activeProject} view={view} change={setView} edit={() => openEditProject(activeProject)} />}
      {/* Main Content Area */}
      {loadingProjects ? (
        <div className="flex flex-1 items-center justify-center text-xs text-muted-foreground">
          {t("tasks.loadingBoard")}
        </div>
      ) : !activeProject ? (
        <div className="flex flex-1 items-center justify-center p-6">
          <div className="flex max-w-sm flex-col items-center rounded-3xl border border-dashed border-border bg-secondary/40 px-6 py-14 text-center">
            <MeowEmptyCat variant="writing" size={72} className="mb-3" />
            <div className="text-sm font-semibold">{t("tasks.noProjectTitle")}</div>
            <p className="mt-1.5 text-xs leading-5 text-muted-foreground">
              {t("tasks.noProjectDesc")}
            </p>
            <Button size="sm" className="mt-5 rounded-xl px-4" onClick={openCreateProject}>
              <Plus className="size-3.5" />
              {t("tasks.createFirstProject")}
            </Button>
          </div>
        </div>
      ) : loadingBoard && board?.project.id !== activeProject.id ? (
        <div className="flex flex-1 items-center justify-center text-xs text-muted-foreground">
          {t("tasks.loadingBoard")}
        </div>
      ) : board && board.project.id === activeProject.id && view !== "board" ? (
        <PlanAgenda key={activeProject.id} calendar={view === "calendar"} board={board} open={openTaskEditor} />
      ) : board && board.project.id === activeProject.id ? (
        <>
          {/* Mobile Swimlane Tabs + Single Active Lane Stream */}
          <div className="flex min-h-0 flex-1 flex-col overflow-hidden md:hidden">
            <div className="no-scrollbar flex shrink-0 items-center gap-1.5 overflow-x-auto border-b border-border/60 bg-secondary/35 px-3 py-2">
              {board.lanes.map((lane) => {
                const active = lane.column.id === activeMobileLaneId;
                return (
                  <button
                    key={lane.column.id}
                    type="button"
                    onClick={() => setMobileActiveLaneId(lane.column.id)}
                    className={`inline-flex shrink-0 items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium transition-colors ${
                      active
                        ? "glass-active-row font-semibold text-foreground"
                        : "text-muted-foreground"
                    }`}
                  >
                    <span
                      className={`size-2 rounded-full ${getListDotClass(lane.column.color)}`}
                      style={getListDotStyle(lane.column.color)}
                    />
                    <span>{lane.column.name}</span>
                    <span className="rounded-full bg-secondary/90 px-1.5 py-0.2 text-[10.5px] tabular-nums text-muted-foreground">
                      {lane.tasks.length}
                    </span>
                  </button>
                );
              })}
              <button
                type="button"
                aria-label={t("tasks.newLane")}
                onClick={openCreateLane}
                className="inline-flex size-7.5 shrink-0 items-center justify-center rounded-xl text-muted-foreground active:bg-foreground/[0.06]"
              >
                <Plus className="size-3.5" />
              </button>
            </div>

            <div className="flex-1 space-y-2.5 overflow-y-auto px-3.5 pt-3.5 pb-28">
              {(() => {
                const activeLane =
                  board.lanes.find((l) => l.column.id === activeMobileLaneId) ?? board.lanes[0];
                if (!activeLane) return null;
                if (activeLane.tasks.length === 0) {
                  return (
                    <div className="mt-8 flex flex-col items-center rounded-3xl border border-dashed border-border bg-secondary/35 px-6 py-12 text-center">
                      <p className="text-xs text-muted-foreground">{t("tasks.laneEmptyHint")}</p>
                      <Button
                        size="sm"
                        variant="outline"
                        className="mt-4 rounded-xl"
                        onClick={() => openTaskEditor(undefined, activeLane.column.id)}
                      >
                        <Plus className="size-3.5" />
                        {t("tasks.newTask")}
                      </Button>
                    </div>
                  );
                }
                return activeLane.tasks.map((task) => renderTaskCard(task, activeLane.column.id));
              })()}
            </div>
          </div>

          {/* Desktop Horizontal Kanban Swimlanes Board */}
          <div className="hidden min-h-0 flex-1 overflow-x-auto overflow-y-hidden p-4 sm:p-5 md:flex">
            <div className="flex h-full min-w-full items-start gap-4">
              {board.lanes.map((lane, laneIdx) => {
                const col = lane.column;
                const isDropTarget = dragOverLaneId === col.id;
                const wipExceeded =
                  col.wip_limit !== null && lane.tasks.length > col.wip_limit;

                return (
                  <section
                    key={col.id}
                    onDragOver={(e) => onLaneDragOver(e, col.id)}
                    onDrop={(e) => onDropIntoLane(e, col.id)}
                    style={{width:`clamp(228px, calc((100% + 1rem) / ${Math.max(3,board.lanes.length)} - 1rem), 340px)`}}
                    className={`flex max-h-full shrink-0 flex-col rounded-2xl border transition-colors ${
                      isDropTarget
                        ? "border-primary/65 bg-primary/[0.06] ring-2 ring-primary/25"
                        : "border-border/65 bg-secondary/40"
                    }`}
                  >
                    {/* Swimlane Header */}
                    <div className="flex shrink-0 items-center justify-between gap-2 border-b border-border/50 px-3.5 py-2.5">
                      <div className="flex min-w-0 items-center gap-2">
                        <span
                          className={`size-2.5 shrink-0 rounded-full ${getListDotClass(col.color)}`}
                          style={getListDotStyle(col.color)}
                        />
                        <h2 className="truncate text-[13px] font-semibold text-foreground">
                          {col.name}
                        </h2>
                        <span
                          className={`shrink-0 rounded-full px-1.5 py-0.5 text-[11px] font-medium tabular-nums ${
                            wipExceeded
                              ? "bg-rose-500/15 text-rose-600 dark:text-rose-400"
                              : "bg-card/85 text-muted-foreground"
                          }`}
                        >
                          {col.wip_limit ? `${lane.tasks.length}/${col.wip_limit}` : lane.tasks.length}
                        </span>
                        {wipExceeded && (
                          <SimpleTooltip
                            content={t("tasks.laneWipExceeded", {
                              count: lane.tasks.length,
                              limit: col.wip_limit ?? 0,
                            })}
                          >
                            <AlertTriangle className="size-3.5 shrink-0 text-rose-500" />
                          </SimpleTooltip>
                        )}
                      </div>

                      {!isBoardReadOnly && (
                        <div className="flex shrink-0 items-center gap-0.5">
                          <SimpleTooltip content={t("tasks.newTask")} side="top">
                            <button
                              type="button"
                              onClick={() => openTaskEditor(undefined, col.id)}
                              className="flex size-6.5 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-foreground/[0.06] hover:text-foreground"
                            >
                              <Plus className="size-3.5" />
                            </button>
                          </SimpleTooltip>

                          <DropdownMenu>
                            <DropdownMenuTrigger
                              aria-label={t("tasks.cardActions")}
                              className="flex size-6.5 items-center justify-center rounded-lg text-muted-foreground transition-colors outline-none hover:bg-foreground/[0.06] hover:text-foreground"
                            >
                              <MoreHorizontal className="size-3.5" />
                            </DropdownMenuTrigger>
                            <DropdownMenuContent align="end" className="w-40">
                              <DropdownMenuItem onClick={() => openEditLane(col)}>
                                <Pencil className="size-3.5" />
                                {t("tasks.editLane")}
                              </DropdownMenuItem>
                              {laneIdx > 0 && (
                                <DropdownMenuItem onClick={() => void handleShiftLane(col, -1)}>
                                  <ArrowLeft className="size-3.5" />
                                  {t("tasks.moveLaneLeft")}
                                </DropdownMenuItem>
                              )}
                              {laneIdx < board.lanes.length - 1 && (
                                <DropdownMenuItem onClick={() => void handleShiftLane(col, 1)}>
                                  <ArrowRight className="size-3.5" />
                                  {t("tasks.moveLaneRight")}
                                </DropdownMenuItem>
                              )}
                              {board.lanes.length > 1 && (
                                <>
                                  <DropdownMenuSeparator />
                                  <DropdownMenuItem
                                    variant="destructive"
                                    onClick={() => setDeleteLaneTarget(col)}
                                  >
                                    <Trash2 className="size-3.5" />
                                    {t("tasks.deleteLane")}
                                  </DropdownMenuItem>
                                </>
                              )}
                            </DropdownMenuContent>
                          </DropdownMenu>
                        </div>
                      )}
                    </div>

                    {/* Swimlane Cards Scrollable Body */}
                    <div className="min-h-[84px] flex-1 space-y-2.5 overflow-y-auto p-2.5">
                      {lane.tasks.length === 0 ? (
                        <div className="flex h-20 items-center justify-center rounded-xl border border-dashed border-border/60 px-4 text-center text-[11.5px] text-muted-foreground/75">
                          {hasActiveFilters ? t("tasks.clearFilters") : t("tasks.laneEmptyHint")}
                        </div>
                      ) : (
                        lane.tasks.map((task) => renderTaskCard(task, col.id))
                      )}
                    </div>

                    {/* Swimlane Footer Inline Quick-Add */}
                    {!isBoardReadOnly && (
                      <div className="shrink-0 border-t border-border/45 p-2">
                        {quickAddLaneId === col.id ? (
                          <form
                            noValidate
                            onSubmit={(e) => void handleQuickAddInLane(e, col.id)}
                            className="space-y-2 rounded-xl bg-card p-2 shadow-xs"
                          >
                            <Input
                              autoFocus
                              value={quickAddTitle}
                              onChange={(e) => setQuickAddTitle(e.target.value)}
                              onKeyDown={(e) => {
                                if (e.key === "Escape") {
                                  setQuickAddLaneId(null);
                                  setQuickAddTitle("");
                                }
                              }}
                              placeholder={t("tasks.titlePlaceholder")}
                              className="h-8.5 rounded-lg bg-secondary text-xs"
                              {...quickForm.field("title")}
                            />
                            <FieldError {...quickForm.error("title")} />
                            <div className="flex items-center justify-end gap-1.5">
                              <Button
                                type="button"
                                size="xs"
                                variant="ghost"
                                onClick={() => {
                                  setQuickAddLaneId(null);
                                  setQuickAddTitle("");
                                }}
                              >
                                {t("common.cancel")}
                              </Button>
                              <Button
                                type="submit"
                                size="xs"
                                disabled={quickAdding}
                              >
                                {t("todos.quickAddButton")}
                              </Button>
                            </div>
                          </form>
                        ) : (
                          <button
                            type="button"
                            onClick={() => {
                              quickForm.reset();
                              setQuickAddLaneId(col.id);
                              setQuickAddTitle("");
                            }}
                            className="flex h-8 w-full items-center gap-1.5 rounded-xl px-2.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-card/80 hover:text-foreground"
                          >
                            <Plus className="size-3.5" />
                            <span>{t("tasks.quickAddInLane")}</span>
                          </button>
                        )}
                      </div>
                    )}
                  </section>
                );
              })}

              {/* Add Swimlane Column Card */}
              {!isBoardReadOnly && (
                <button
                  type="button"
                  onClick={openCreateLane}
                  className="flex h-12 w-56 shrink-0 items-center justify-center gap-2 rounded-2xl border border-dashed border-border/75 bg-secondary/25 text-xs font-medium text-muted-foreground transition-colors hover:border-primary/50 hover:bg-secondary/50 hover:text-foreground"
                >
                  <Plus className="size-3.5" />
                  <span>{t("tasks.newLane")}</span>
                </button>
              )}
            </div>
          </div>
        </>
      ) : null}

      {/* Mobile Slide-Out Projects & Filters Drawer */}
      <Sheet open={mobileDrawerOpen} onOpenChange={setMobileDrawerOpen}>
        <SheetContent side="left" className="w-[min(82vw,19rem)] p-0">
          <SheetHeader className="border-b border-border/60 px-4 py-3.5">
            <SheetTitle className="text-sm font-bold">{t("tasks.drawerTitle")}</SheetTitle>
          </SheetHeader>

          <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-3 py-4">
            {/* Projects */}
            <div className="space-y-1">
              <div className="flex items-center justify-between px-2.5 pb-1">
                <span className="text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                  {t("tasks.projectsSection")}
                </span>
                <button
                  type="button"
                  aria-label={t("tasks.newProject")}
                  onClick={() => {
                    setMobileDrawerOpen(false);
                    openCreateProject();
                  }}
                  className="flex size-6 items-center justify-center rounded-md text-muted-foreground active:bg-foreground/[0.06]"
                >
                  <Plus className="size-3.5" />
                </button>
              </div>

              {ownProjects.map((proj) => {
                const active = selectedProjectId === proj.id;
                return (
                  <div
                    key={proj.id}
                    className={`flex h-10 items-center rounded-xl px-2.5 text-[13.5px] transition-colors ${
                      active
                        ? "glass-active-row font-semibold text-foreground"
                        : "text-muted-foreground active:bg-foreground/[0.06]"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => {
                        selectPlan(proj.id);
                        setMobileDrawerOpen(false);
                      }}
                      className="flex min-w-0 flex-1 items-center gap-2 text-left"
                    >
                      <span
                        className={`size-2 shrink-0 rounded-full ${getListDotClass(proj.color)}`}
                        style={getListDotStyle(proj.color)}
                      />
                      <span className="max-w-10 truncate text-sm">{proj.icon}</span>
                      <span className="min-w-0 flex-1 truncate">{proj.name}</span>
                      <span className="shrink-0 text-xs text-muted-foreground/75 tabular-nums">
                        {proj.open_count}
                      </span>
                    </button>

                    <DropdownMenu>
                      <DropdownMenuTrigger
                        aria-label={t("tasks.cardActions")}
                        className="ml-1 flex size-7 shrink-0 items-center justify-center rounded-lg text-muted-foreground outline-none"
                      >
                        <MoreHorizontal className="size-3.5" />
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end" className="w-40">
                        <DropdownMenuItem
                          onClick={() => {
                            setMobileDrawerOpen(false);
                            openEditProject(proj);
                          }}
                        >
                          <Pencil className="size-3.5" />
                          {t("tasks.editProject")}
                        </DropdownMenuItem>
                        <DropdownMenuItem
                          onClick={() => {
                            setMobileDrawerOpen(false);
                            setCollabProjectTarget(proj);
                          }}
                        >
                          <Users className="size-3.5" />
                          {t("collab.manageMembersBtn")}
                        </DropdownMenuItem>
                        <DropdownMenuSeparator />
                        <DropdownMenuItem
                          variant="destructive"
                          onClick={() => {
                            setMobileDrawerOpen(false);
                            setDeleteProjectTarget(proj);
                          }}
                        >
                          <Trash2 className="size-3.5" />
                          {t("tasks.deleteProject")}
                        </DropdownMenuItem>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  </div>
                );
              })}
            </div>

            {sharedProjects.length > 0 && (
              <div className="space-y-1 border-t border-border/60 pt-4">
                <div className="flex items-center gap-1.5 px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                  <Users className="size-3 text-primary/80" />
                  <span>{t("collab.sharedWithMeSection")}</span>
                </div>
                {sharedProjects.map((proj) => {
                  const active = selectedProjectId === proj.id;
                  return (
                    <div
                      key={proj.id}
                      className={`flex h-10 items-center rounded-xl px-2.5 text-[13.5px] transition-colors ${
                        active
                          ? "glass-active-row font-semibold text-foreground"
                          : "text-muted-foreground active:bg-foreground/[0.06]"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          selectPlan(proj.id);
                          setMobileDrawerOpen(false);
                        }}
                        className="flex min-w-0 flex-1 items-center gap-2 text-left"
                      >
                        <span
                          className={`size-2 shrink-0 rounded-full ${getListDotClass(proj.color)}`}
                          style={getListDotStyle(proj.color)}
                        />
                        <span className="max-w-10 truncate text-sm">{proj.icon}</span>
                        <span className="min-w-0 flex-1 truncate">{proj.name}</span>
                        <span className="shrink-0 text-xs text-muted-foreground/75 tabular-nums">
                          {proj.open_count}
                        </span>
                      </button>
                      <DropdownMenu>
                        <DropdownMenuTrigger
                          aria-label={t("tasks.cardActions")}
                          className="ml-1 flex size-7 shrink-0 items-center justify-center rounded-lg text-muted-foreground outline-none"
                        >
                          <MoreHorizontal className="size-3.5" />
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end" className="w-40">
                          {proj.my_role === "owner" && (
                            <DropdownMenuItem
                              onClick={() => {
                                setMobileDrawerOpen(false);
                                openEditProject(proj);
                              }}
                            >
                              <Pencil className="size-3.5" />
                              {t("tasks.editProject")}
                            </DropdownMenuItem>
                          )}
                          <DropdownMenuItem
                            onClick={() => {
                              setMobileDrawerOpen(false);
                              setCollabProjectTarget(proj);
                            }}
                          >
                            <Users className="size-3.5" />
                            {t("collab.manageMembersBtn")}
                          </DropdownMenuItem>
                          {proj.my_role === "owner" && (
                            <>
                              <DropdownMenuSeparator />
                              <DropdownMenuItem
                                variant="destructive"
                                onClick={() => {
                                  setMobileDrawerOpen(false);
                                  setDeleteProjectTarget(proj);
                                }}
                              >
                                <Trash2 className="size-3.5" />
                                {t("tasks.deleteProject")}
                              </DropdownMenuItem>
                            </>
                          )}
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </div>
                  );
                })}
              </div>
            )}

            {archiveSection}
          {advancedFilters}
            <div className="space-y-3 border-t border-border/60 pt-4">
              <div className="space-y-1.5 px-1">
                <div className="px-1.5 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                  {t("tasks.priorityLabel")}
                </div>
                <div className="grid grid-cols-5 gap-1 rounded-xl bg-secondary p-1">
                  {(["all", "urgent", "high", "medium", "low"] as const).map((p) => (
                    <button
                      key={p}
                      type="button"
                      onClick={() => setPriorityFilter(p)}
                      className={`rounded-lg py-1.5 text-[11px] font-medium transition-colors ${
                        priorityFilter === p
                          ? "bg-card text-foreground shadow-2xs"
                          : "text-muted-foreground"
                      }`}
                    >
                      {p === "all" ? t("common.all") : t(TASK_PRIORITY_META[p].labelKey)}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </SheetContent>
      </Sheet>

      {/* Desktop Task Editor Dialog */}
      <Dialog open={Boolean(editorDialog)} onOpenChange={(open) => !open && setEditorDialog(null)}>
        <DialogContent className="rounded-2xl sm:max-w-lg">
          {editorDialog && activeProject && (
            <TaskEditor
              task={editorDialog.task}
              projectId={activeProject.id}
              columns={activeProject.columns}
              defaultColumnId={editorDialog.defaultColumnId}
              onCancel={() => setEditorDialog(null)}
              onSaved={() => {
                setEditorDialog(null);
                void reloadAll();
              }}
            />
          )}
        </DialogContent>
      </Dialog>

      {/* Create / Edit Project Modal (Bottom Sheet on mobile) */}
      <ResponsiveModal
        open={projectDialogOpen}
        onOpenChange={open => { if (!savingProject) setProjectDialogOpen(open); }}
        mobileVariant="sheet"
        desktopClassName="sm:max-w-sm"
      >
        <ResponsiveModalHeader>
          <ResponsiveModalTitle>
            {editingProject ? t("tasks.editProject") : t("tasks.newProject")}
          </ResponsiveModalTitle>
        </ResponsiveModalHeader>
        <ResponsiveModalBody className="space-y-4">
            <Field {...projectForm.group("name")} className="gap-1.5">
              <FieldLabel htmlFor="proj-name" className="text-xs">
                {t("tasks.projectNameLabel")}
              </FieldLabel>
              <Input
                id="proj-name"
                autoFocus
                maxLength={120}
                value={projName}
                onChange={(e) => setProjName(e.target.value)}
                placeholder={t("tasks.projectNamePlaceholder")}
                className="h-9.5 rounded-xl bg-secondary"
                {...projectForm.field("name")}
              />
              <FieldError {...projectForm.error("name")} />
            </Field>

            <div className="space-y-1.5">
              {!editingProject && <>
                <Label className="mb-2 text-xs">{t("tasks.template")}</Label>
                <div className="grid grid-cols-3 gap-1.5">
                  {[...templates, { id:"custom", name:t("tasks.custom"), icon:"✨" }].map(item =>
                    <button type="button" key={item.id} aria-pressed={item.id === template}
                      className="truncate rounded-xl border px-1 py-2 text-xs hover:bg-secondary aria-pressed:border-primary aria-pressed:bg-accent"
                      onClick={() => {projectForm.reset(); setTemplate(item.id); setIcon(item.icon);}}>
                      {item.icon} {item.name}
                    </button>)}
                </div>
                {template === "custom" ?
                  <Field {...projectForm.group("stages")} className="mt-2 gap-1.5">
                    <Textarea
                      aria-label={t("tasks.customHint")}
                      value={customStages}
                      onChange={(e) => setCustomStages(e.target.value)}
                      placeholder={t("tasks.customHint")}
                      {...projectForm.field("stages")}
                    />
                    <FieldError {...projectForm.error("stages")} />
                  </Field> :
                  <p className="mt-2 text-xs text-muted-foreground">{templates.find(item => item.id === template)?.columns.map(c => c.name).join(" → ")}</p>}
              </>}
              <div className="mt-3 flex items-center gap-2">
                <Label htmlFor="plan-icon" className="text-xs">{t("tasks.icon")}</Label>
                <Input id="plan-icon" maxLength={32} value={icon} className="w-14 text-center" onChange={e => setIcon(e.target.value)} />
                <Label className="text-xs">{t("tasks.cover")}</Label>
                {([null, ...Object.keys(covers)] as (PlanCover | null)[]).map(c =>
                  <button key={c ?? "none"} type="button" onClick={() => setCover(c)} title={t(`tasks.${c ?? "none"}`)}
                    aria-label={t(`tasks.${c ?? "none"}`)} aria-pressed={cover === c}
                    className={`grid size-7 place-items-center rounded-lg border aria-pressed:ring-2 aria-pressed:ring-primary ${c ? covers[c] : ""}`}>{!c && <X size={12}/>}</button>)}
              </div>
            </div>
            <details className="space-y-2">
              <summary className="cursor-pointer text-xs text-muted-foreground">{t("tasks.advanced")}</summary>
              <Field {...projectForm.group("key")} className="mt-2 gap-1.5">
                <Label htmlFor="proj-key" className="text-xs">
                  {t("tasks.projectKeyLabel")}
                </Label>
                <Input
                  id="proj-key"
                  value={projKey}
                  onChange={(e) => setProjKey(e.target.value.toUpperCase())}
                  placeholder={t("tasks.projectKeyPlaceholder")}
                  maxLength={10}
                  className="h-9.5 rounded-xl bg-secondary font-mono uppercase"
                  {...projectForm.field("key")}
                />
                <FieldError {...projectForm.error("key")} />
              </Field>
            </details>
            <LinkedNotePicker value={noteId} onChange={setNoteId} label={t("tasks.linkedNote")} />
            {editingProject && <button type="button" aria-pressed={archived} aria-label={t(archived ? "tasks.unarchive" : "tasks.archive")} className="flex w-full items-center justify-between rounded-xl bg-secondary px-3 py-2 text-xs"
              onClick={() => setArchived(!archived)}>
              {t(archived ? "tasks.unarchive" : "tasks.archive")}
              {archived && <span className="text-primary">✓ {t("tasks.archived")}</span>}
            </button>}

            <div className="space-y-1.5">
              <Label htmlFor="proj-desc" className="text-xs">
                {t("tasks.projectDescLabel")}
              </Label>
              <Textarea
                id="proj-desc"
                rows={2}
                value={projDesc}
                onChange={(e) => setProjDesc(e.target.value)}
                placeholder={t("tasks.projectDescPlaceholder")}
                className="rounded-xl bg-secondary"
              />
            </div>

            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <Label className="text-xs">{t("tasks.projectColorLabel")}</Label>
                <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-muted-foreground">
                  <span
                    className={`size-2.5 rounded-full ${getListDotClass(projColor)}`}
                    style={getListDotStyle(projColor)}
                  />
                  {resolveListHex(projColor).toUpperCase()}
                </span>
              </div>
              <div className="grid grid-cols-6 gap-2.5">
                {Object.entries(TODO_LIST_COLORS).map(([key, meta]) => {
                  const selected = projColor === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      aria-label={meta.label}
                      onClick={() => setProjColor(key)}
                      className={`mx-auto flex size-8 items-center justify-center rounded-full transition-transform hover:scale-110 ${
                        selected
                          ? "scale-110 ring-2 ring-primary ring-offset-2 ring-offset-card"
                          : ""
                      }`}
                    >
                      <span
                        className={`flex size-6 items-center justify-center rounded-full ${meta.dot}`}
                      >
                        {selected && <Check className="size-3.5 text-white" strokeWidth={2.8} />}
                      </span>
                    </button>
                  );
                })}
              </div>
              <label className="flex cursor-pointer items-center justify-between rounded-xl border border-border/70 bg-secondary/60 px-3 py-2 text-xs">
                <span className="font-medium text-foreground/85">{t("todos.listCustomColor")}</span>
                <div className="flex items-center gap-2">
                  {isCustomHexColor(projColor) && (
                    <span className="rounded-md bg-accent px-1.5 py-0.5 text-[10px] font-medium text-primary">
                      {t("todos.listCustomActive")}
                    </span>
                  )}
                  <input
                    type="color"
                    value={resolveListHex(projColor)}
                    onChange={(e) => setProjColor(e.target.value)}
                    className="size-6 cursor-pointer rounded-md border-0 bg-transparent p-0"
                  />
                </div>
              </label>
            </div>

            {!editingProject && projFriends.length > 0 && (
              <div className="space-y-2 border-t border-border/60 pt-3">
                <Label className="inline-flex items-center gap-1.5 text-xs">
                  <Users className="size-3.5 text-primary" />
                  {t("collab.shareWithFriendsOptional")}
                </Label>
                <div className="max-h-32 space-y-1 overflow-y-auto rounded-xl border border-border/60 bg-secondary/40 p-2">
                  {projFriends.map((f) => {
                    const checked = selectedProjCollabIds.includes(f.friend.id);
                    return (
                      <label
                        key={f.friend.id}
                        className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1 text-xs hover:bg-background/70"
                      >
                        <Checkbox
                          checked={checked}
                          onCheckedChange={(v) => {
                            setSelectedProjCollabIds((prev) =>
                              v
                                ? [...prev, f.friend.id]
                                : prev.filter((id) => id !== f.friend.id),
                            );
                          }}
                        />
                        <CatAvatar preset={f.friend.avatar} className="size-5 shrink-0" />
                        <span className="truncate font-medium">{f.friend.display_name}</span>
                      </label>
                    );
                  })}
                </div>
              </div>
            )}
        </ResponsiveModalBody>
        <ResponsiveModalFooter>
          <Button
            variant="outline"
            className="rounded-xl"
            onClick={() => setProjectDialogOpen(false)}
          >
            {t("common.cancel")}
          </Button>
          <Button
            className="rounded-xl"
            disabled={savingProject}
            onClick={() => void handleSaveProject()}
          >
            {t("common.save")}
          </Button>
        </ResponsiveModalFooter>
      </ResponsiveModal>

      {/* Create / Edit Swimlane Modal (Bottom Sheet on mobile) */}
      <ResponsiveModal
        open={laneDialogOpen}
        onOpenChange={setLaneDialogOpen}
        mobileVariant="sheet"
        desktopClassName="sm:max-w-sm"
      >
        <ResponsiveModalHeader>
          <ResponsiveModalTitle>
            {editingLane ? t("tasks.editLane") : t("tasks.newLane")}
          </ResponsiveModalTitle>
        </ResponsiveModalHeader>
        <ResponsiveModalBody className="space-y-4">
            <Field {...laneForm.group("name")} className="gap-1.5">
              <FieldLabel htmlFor="lane-name" className="text-xs">
                {t("tasks.laneNameLabel")}
              </FieldLabel>
              <Input
                id="lane-name"
                autoFocus
                value={laneName}
                onChange={(e) => setLaneName(e.target.value)}
                placeholder={t("tasks.laneNamePlaceholder")}
                className="h-9.5 rounded-xl bg-secondary"
                {...laneForm.field("name")}
              />
              <FieldError {...laneForm.error("name")} />
            </Field>

            <div className="space-y-1.5">
              <Label className="text-xs">{t("tasks.laneCategoryLabel")}</Label>
              <div className="grid h-9.5 grid-cols-3 gap-1 rounded-xl bg-secondary p-1">
                {(
                  [
                    { value: "todo", label: t("tasks.laneCategoryTodo") },
                    { value: "in_progress", label: t("tasks.laneCategoryInProgress") },
                    { value: "done", label: t("tasks.laneCategoryDone") },
                  ] as const
                ).map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => setLaneCategory(opt.value)}
                    className={`rounded-lg text-xs font-medium transition-colors ${
                      laneCategory === opt.value
                        ? "bg-card text-foreground shadow-2xs"
                        : "text-muted-foreground"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            <details className="space-y-1.5">
              <summary className="cursor-pointer text-xs text-muted-foreground">{t("tasks.advanced")}</summary>
              <Field {...laneForm.group("wip")} className="mt-2 gap-1.5">
                <Label htmlFor="lane-wip" className="text-xs">
                  {t("tasks.laneWipLabel")}
                </Label>
                <Input
                  inputMode="numeric"
                  id="lane-wip"
                  value={laneWip}
                  onChange={(e) => setLaneWip(e.target.value)}
                  placeholder={t("tasks.laneWipPlaceholder")}
                  className="h-9.5 rounded-xl bg-secondary"
                  {...laneForm.field("wip")}
                />
                <FieldError {...laneForm.error("wip")} />
              </Field>
            </details>

            <div className="space-y-2">
              <Label className="text-xs">{t("tasks.laneColorLabel")}</Label>
              <div className="grid grid-cols-6 gap-2">
                {Object.entries(TODO_LIST_COLORS).map(([key, meta]) => {
                  const selected = laneColor === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      aria-label={meta.label}
                      onClick={() => setLaneColor(key)}
                      className={`mx-auto flex size-7.5 items-center justify-center rounded-full transition-transform hover:scale-110 ${
                        selected
                          ? "scale-110 ring-2 ring-primary ring-offset-2 ring-offset-card"
                          : ""
                      }`}
                    >
                      <span
                        className={`flex size-5.5 items-center justify-center rounded-full ${meta.dot}`}
                      >
                        {selected && <Check className="size-3 text-white" strokeWidth={2.8} />}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
        </ResponsiveModalBody>
        <ResponsiveModalFooter>
          <Button
            variant="outline"
            className="rounded-xl"
            onClick={() => setLaneDialogOpen(false)}
          >
            {t("common.cancel")}
          </Button>
          <Button
            className="rounded-xl"
            onClick={() => void handleSaveLane()}
          >
            {t("common.save")}
          </Button>
        </ResponsiveModalFooter>
      </ResponsiveModal>

      <ConfirmDialog
        open={Boolean(deleteProjectTarget)}
        onOpenChange={(open) => !open && setDeleteProjectTarget(null)}
        title={t("tasks.projectDeleteConfirmTitle")}
        description={t("tasks.projectDeleteConfirmDesc", {
          name: deleteProjectTarget?.name || "",
        })}
        confirmLabel={t("common.delete")}
        destructive
        onConfirm={() => {
          if (deleteProjectTarget) void handleDeleteProject(deleteProjectTarget);
        }}
      />

      <ConfirmDialog
        open={Boolean(deleteLaneTarget)}
        onOpenChange={(open) => !open && setDeleteLaneTarget(null)}
        title={t("tasks.laneDeleteConfirmTitle")}
        description={t("tasks.laneDeleteConfirmDesc", {
          name: deleteLaneTarget?.name || "",
          target: deleteLaneFallback?.name || "",
        })}
        confirmLabel={t("common.delete")}
        destructive
        onConfirm={() => {
          if (deleteLaneTarget) void handleDeleteLane(deleteLaneTarget);
        }}
      />

      <CollaboratorsDialog
        open={Boolean(collabProjectTarget)}
        onOpenChange={(open) => !open && setCollabProjectTarget(null)}
        resourceType="task_project"
        resourceId={collabProjectTarget?.id ?? null}
        resourceTitle={collabProjectTarget?.name ?? ""}
        onChanged={() => void reloadAll()}
        onLeft={() => {
          if (selectedProjectId && collabProjectTarget?.id === selectedProjectId) {
            setSelectedProjectId(null);
          }
          void reloadAll();
        }}
      />
    </div>
  );
}
