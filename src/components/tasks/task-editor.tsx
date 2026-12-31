import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import {
  Bookmark,
  Bug,
  Calendar,
  CheckSquare,
  ChevronLeft,
  Flag,
  Flame,
  Plus,
  Trash2,
  UserCheck,
  X,
  Zap,
} from "lucide-react";
import { AttachmentPanel } from "@/components/files/attachment-panel";
import { useAttachments } from "@/components/files/use-attachments";
import { LinkedNotePicker } from "@/components/memories/linked-note-picker";
import { getListDotClass, getListDotStyle } from "@/components/todos/todo-editor";
import { CatAvatar } from "@/components/ui/cat-avatar";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { DialogBody, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import { api, getApiError } from "@/lib/api";
import type {
  ResourceCollaborators,
  TaskColumn,
  TaskIssueType,
  TaskItem,
  TaskPriority,
  TaskSubtask,
  TaskSubtaskStatus,
  UserBrief,
} from "@/types/api";

export const TASK_ISSUE_TYPE_META: Record<
  TaskIssueType,
  { icon: typeof CheckSquare; iconClass: string; badgeClass: string; labelKey: string }
> = {
  story: {
    icon: Bookmark,
    iconClass: "text-emerald-500",
    badgeClass: "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300",
    labelKey: "tasks.typeStory",
  },
  task: {
    icon: CheckSquare,
    iconClass: "text-sky-500",
    badgeClass: "bg-sky-500/12 text-sky-700 dark:text-sky-300",
    labelKey: "tasks.typeTask",
  },
  bug: {
    icon: Bug,
    iconClass: "text-rose-500",
    badgeClass: "bg-rose-500/12 text-rose-700 dark:text-rose-300",
    labelKey: "tasks.typeBug",
  },
  epic: {
    icon: Zap,
    iconClass: "text-violet-500",
    badgeClass: "bg-violet-500/12 text-violet-700 dark:text-violet-300",
    labelKey: "tasks.typeEpic",
  },
};

export const TASK_PRIORITY_META: Record<
  TaskPriority,
  {
    icon: typeof Flag;
    iconClass: string;
    badgeClass: string;
    activeTextClass: string;
    labelKey: string;
  }
> = {
  urgent: {
    icon: Flame,
    iconClass: "fill-red-500/30 text-red-500",
    badgeClass: "bg-red-500/15 text-red-600 dark:text-red-400",
    activeTextClass: "aria-pressed:text-red-600 dark:aria-pressed:text-red-400",
    labelKey: "tasks.priorityUrgent",
  },
  high: {
    icon: Flag,
    iconClass: "fill-rose-500/25 text-rose-500",
    badgeClass: "bg-rose-500/12 text-rose-600 dark:text-rose-400",
    activeTextClass: "aria-pressed:text-rose-600 dark:aria-pressed:text-rose-400",
    labelKey: "tasks.priorityHigh",
  },
  medium: {
    icon: Flag,
    iconClass: "fill-amber-500/25 text-amber-500",
    badgeClass: "bg-amber-500/12 text-amber-700 dark:text-amber-400",
    activeTextClass: "aria-pressed:text-amber-600 dark:aria-pressed:text-amber-400",
    labelKey: "tasks.priorityMedium",
  },
  low: {
    icon: Flag,
    iconClass: "fill-sky-500/20 text-sky-500",
    badgeClass: "bg-sky-500/12 text-sky-600 dark:text-sky-400",
    activeTextClass: "aria-pressed:text-sky-600 dark:aria-pressed:text-sky-400",
    labelKey: "tasks.priorityLow",
  },
};

const SUBTASK_STATUS_STYLE: Record<TaskSubtaskStatus, { badge: string; labelKey: string }> = {
  todo: {
    badge: "bg-muted text-muted-foreground",
    labelKey: "tasks.subtaskStatusTodo",
  },
  in_progress: {
    badge: "bg-sky-500/15 text-sky-600 dark:text-sky-400",
    labelKey: "tasks.subtaskStatusInProgress",
  },
  done: {
    badge: "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400",
    labelKey: "tasks.subtaskStatusDone",
  },
};

interface TaskEditorProps {
  page?: boolean;
  task?: TaskItem;
  projectId: string;
  columns: TaskColumn[];
  defaultColumnId?: string | null;
  onCancel: () => void;
  onSaved: () => void;
}

export function TaskEditor({
  page,
  task,
  projectId,
  columns,
  defaultColumnId = null,
  onCancel,
  onSaved,
}: TaskEditorProps) {
  const { t } = useTranslation();
  const initialColId = task?.column_id ?? defaultColumnId ?? columns[0]?.id ?? "";

  const [title, setTitle] = useState(task?.title ?? "");
  const [description, setDescription] = useState(task?.description ?? "");
  const [columnId, setColumnId] = useState(initialColId);
  const [issueType, setIssueType] = useState<TaskIssueType>(task?.issue_type ?? "task");
  const [priority, setPriority] = useState<TaskPriority>(task?.priority ?? "medium");
  const [dueDate, setDueDate] = useState(task?.due_date ?? "");
  const [tags, setTags] = useState(task?.tags.join(", ") ?? "");
  const [linkedNoteId, setLinkedNoteId] = useState(task?.linked_note_id ?? "");
  const [assigneeUserId, setAssigneeUserId] = useState<string>(task?.assignee_user_id ?? "");
  const [projectMembers, setProjectMembers] = useState<UserBrief[]>([]);
  const [myRole, setMyRole] = useState<"owner" | "editor" | "viewer">(task?.my_role ?? "owner");
  const [subtasks, setSubtasks] = useState<TaskSubtask[]>(task?.subtasks ?? []);
  const [draftSubtasks, setDraftSubtasks] = useState<string[]>([]);
  const [newSubtaskTitle, setNewSubtaskTitle] = useState("");
  const [subtaskBusy, setSubtaskBusy] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    api
      .get<ResourceCollaborators>(`/collaborations/task_project/${projectId}`)
      .then((res) => {
        if (cancelled) return;
        setMyRole(res.data.my_role);
        setProjectMembers([res.data.owner, ...res.data.collaborators.map((c) => c.user)]);
      })
      .catch(() => {
        if (!cancelled) setProjectMembers([]);
      });
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  const isReadOnly = myRole === "viewer" || task?.my_role === "viewer";
  const attachments = useAttachments("task", task?.id, myRole === "editor");
  const selectedAssignee = projectMembers.find((m) => m.id === assigneeUserId) ?? null;

  const todayStr = dayjs().format("YYYY-MM-DD");
  const tomorrowStr = dayjs().add(1, "day").format("YYYY-MM-DD");
  const nextWeekStr = dayjs().add(7, "day").format("YYYY-MM-DD");

  const activeCol = columns.find((c) => c.id === columnId) ?? columns[0];
  const doneCount = task ? subtasks.filter((s) => s.status === "done").length : 0;
  const totalSubCount = task ? subtasks.length : draftSubtasks.length;

  async function handleAddSubtask() {
    const trimmed = newSubtaskTitle.trim();
    if (!trimmed) return;
    if (!task) {
      setDraftSubtasks((prev) => [...prev, trimmed]);
      setNewSubtaskTitle("");
      return;
    }
    setSubtaskBusy(true);
    try {
      const res = await api.post<TaskSubtask>(`/tasks/${task.id}/subtasks`, { title: trimmed });
      setSubtasks((prev) => [...prev, res.data]);
      setNewSubtaskTitle("");
    } catch (err) {
      toast.add({ title: getApiError(err, t("tasks.subtaskOpFailed")), type: "error" });
    } finally {
      setSubtaskBusy(false);
    }
  }

  async function handleUpdateSubtaskStatus(sub: TaskSubtask, nextStatus: TaskSubtaskStatus) {
    if (!task) return;
    setSubtasks((prev) =>
      prev.map((item) =>
        item.id === sub.id
          ? { ...item, status: nextStatus, is_completed: nextStatus === "done" }
          : item,
      ),
    );
    try {
      const res = await api.patch<TaskSubtask>(`/tasks/${task.id}/subtasks/${sub.id}`, {
        status: nextStatus,
      });
      setSubtasks((prev) => prev.map((item) => (item.id === sub.id ? res.data : item)));
    } catch (err) {
      setSubtasks((prev) => prev.map((item) => (item.id === sub.id ? sub : item)));
      toast.add({ title: getApiError(err, t("tasks.subtaskOpFailed")), type: "error" });
    }
  }

  async function handleDeleteSubtask(sub: TaskSubtask) {
    if (!task) return;
    try {
      await api.delete(`/tasks/${task.id}/subtasks/${sub.id}`);
      setSubtasks((prev) => prev.filter((item) => item.id !== sub.id));
    } catch (err) {
      toast.add({ title: getApiError(err, t("tasks.subtaskOpFailed")), type: "error" });
    }
  }

  async function createLinkedNote() {
    if (!title.trim() || isReadOnly || saving) return;
    setSaving(true);
    try {
      const {data} = await api.post<{id:string}>("/notes",{title:title.trim(),content:description});
      setLinkedNoteId(data.id);
      toast.add({title:t("tasks.noteCreated"),type:"success"});
    } catch (err) {
      toast.add({title:getApiError(err,t("tasks.saveFailed")),type:"error"});
    } finally {
      setSaving(false);
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isReadOnly || saving || attachments.progress !== null || !title.trim()) return;
    const form = event.currentTarget;
    const parsedTags = tags
      .split(/[,，]/)
      .map((tag) => tag.trim())
      .filter(Boolean);

    setSaving(true);
    try {
      if (task) {
        await api.patch(`/tasks/${task.id}`, {
          column_id: columnId || undefined,
          issue_type: issueType,
          title: title.trim(),
          description: description.trim(),
          priority,
          due_date: dueDate || null,
          tags: parsedTags,
          assignee_user_id: projectMembers.length > 1 ? assigneeUserId || null : undefined,
          linked_note_id:
            (task.linked_note_id ?? "") === linkedNoteId ? undefined : linkedNoteId || null,
        });
        toast.add({ title: t("tasks.updatedToast"), type: "success" });
      } else {
        const res = await api.post<TaskItem>("/tasks", {
          project_id: projectId,
          column_id: columnId || null,
          issue_type: issueType,
          title: title.trim(),
          description: description.trim(),
          priority,
          due_date: dueDate || null,
          tags: parsedTags,
          assignee_user_id: projectMembers.length > 1 ? assigneeUserId || null : null,
          linked_note_id: linkedNoteId || null,
          subtasks: draftSubtasks,
        });
        await attachments.saveDrafts(res.data.id);
        toast.add({ title: t("tasks.createdToast"), type: "success" });
      }
      if (form.isConnected) onSaved();
    } catch (err) {
      toast.add({ title: getApiError(err, t("tasks.saveFailed")), type: "error" });
    } finally {
      setSaving(false);
    }
  }

  const headerTitle = task
    ? t("tasks.editDialogTitle")
    : t("tasks.createDialogTitle");

  const saveButton = isReadOnly ? null : (
    <Button type="submit" className="rounded-xl px-4" disabled={saving || attachments.progress !== null || !title.trim()}>
      {saving ? t("common.saving") : t("common.save")}
    </Button>
  );

  const Body = page ? "div" : DialogBody;

  return (
    <form onSubmit={handleSubmit} className={page ? "flex min-h-0 flex-1 flex-col" : "flex min-h-0 flex-col gap-4"}>
      {page ? (
        <header className="relative flex h-13 shrink-0 items-center justify-center border-b border-border/60">
          <button
            type="button"
            aria-label={t("tasks.backToBoard")}
            onClick={onCancel}
            disabled={saving}
            className="absolute left-1 grid size-11 place-items-center rounded-xl text-primary active:bg-accent"
          >
            <ChevronLeft className="size-6" />
          </button>
          <h1 className="max-w-[60%] truncate text-base font-semibold">{headerTitle}</h1>
          <div className="absolute right-3">{saveButton}</div>
        </header>
      ) : (
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <span>{t(task ? "tasks.editDialogTitle" : "tasks.createDialogTitle")}</span>
          </DialogTitle>
          <DialogDescription>{t("tasks.editorDesc")}</DialogDescription>
        </DialogHeader>
      )}

      <Body
        className={
          page
            ? "min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pt-5 pb-[calc(2rem+env(safe-area-inset-bottom))]"
            : undefined
        }
      >
        <div className="mx-auto max-w-xl space-y-4">
          {/* Title */}
          <div className="space-y-2">
            <Label htmlFor="task-title" className="md:text-xs">
              {t("tasks.titleLabel")}
            </Label>
            <Input
              id="task-title"
              required
              autoFocus={!page}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder={t("tasks.titlePlaceholder")}
              className="h-11 rounded-xl bg-card md:h-9.5 md:bg-secondary"
            />
          </div>

          {/* Description */}
          <div className="space-y-2">
            <Label htmlFor="task-desc" className="md:text-xs">
              {t("tasks.descLabel")}
            </Label>
            <Textarea
              id="task-desc"
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder={t("tasks.descPlaceholder")}
              className="min-h-20 rounded-xl bg-card leading-relaxed md:bg-secondary"
            />
          </div>

          <div>
            <div className="min-w-0 space-y-2">
              <Label className="md:text-xs">{t("tasks.statusLabel")}</Label>
              <Select value={columnId} onValueChange={(val) => val && setColumnId(val)}>
                <SelectTrigger className="h-11 w-full rounded-xl bg-card px-2.5 md:h-9.5 md:bg-secondary">
                  <SelectValue>
                    {activeCol && (
                      <span className="inline-flex min-w-0 items-center gap-2">
                        <span
                          className={`size-2 shrink-0 rounded-full ${getListDotClass(activeCol.color)}`}
                          style={getListDotStyle(activeCol.color)}
                        />
                        <span className="truncate">{activeCol.name}</span>
                      </span>
                    )}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {columns.map((col) => (
                    <SelectItem key={col.id} value={col.id}>
                      <span className="inline-flex items-center gap-2">
                        <span
                          className={`size-2 rounded-full ${getListDotClass(col.color)}`}
                          style={getListDotStyle(col.color)}
                        />
                        <span>{col.name}</span>
                      </span>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

          </div>

          {/* Priority + Due Date */}
          <div className="grid gap-4 sm:grid-cols-2">
            <div
              role="group"
              aria-labelledby="task-priority-label"
              className="min-w-0 space-y-2"
            >
              <Label id="task-priority-label" className="md:text-xs">
                {t("tasks.priorityLabel")}
              </Label>
              <div className="grid h-11 grid-cols-4 gap-1 rounded-xl bg-secondary p-1 md:h-9.5">
                {(["low", "medium", "high", "urgent"] as const).map((p) => {
                  const meta = TASK_PRIORITY_META[p];
                  const Icon = meta.icon;
                  return (
                    <button
                      key={p}
                      type="button"
                      aria-pressed={priority === p}
                      onClick={() => setPriority(p)}
                      className={`inline-flex h-full items-center justify-center gap-1 rounded-lg px-1 text-xs font-medium text-muted-foreground transition-colors aria-pressed:bg-card aria-pressed:shadow-xs ${meta.activeTextClass}`}
                    >
                      <Icon className={`size-3 shrink-0 ${meta.iconClass}`} />
                      <span className="truncate">{t(meta.labelKey)}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="min-w-0 space-y-2">
              <Label htmlFor="task-due" className="md:text-xs">
                {t("tasks.dueDateLabel")}
              </Label>
              <div className="flex items-center gap-1.5">
                <div className="relative min-w-0 flex-1">
                  <Calendar className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    id="task-due"
                    type="date"
                    value={dueDate}
                    onChange={(e) => setDueDate(e.target.value)}
                    className="h-11 rounded-xl bg-card pl-8 text-sm md:h-9.5 md:bg-secondary md:text-xs"
                  />
                </div>
                {dueDate && (
                  <Button
                    type="button"
                    size="icon-sm"
                    variant="ghost"
                    aria-label={t("tasks.dueClear")}
                    className="size-11 shrink-0 rounded-xl text-muted-foreground md:size-9.5"
                    onClick={() => setDueDate("")}
                  >
                    <X className="size-3.5" />
                  </Button>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                {(
                  [
                    { value: todayStr, label: t("todos.dueToday") },
                    { value: tomorrowStr, label: t("todos.dueTomorrow") },
                    { value: nextWeekStr, label: t("todos.dueNextWeek") },
                  ] as const
                ).map((preset) => (
                  <button
                    key={preset.value}
                    type="button"
                    onClick={() =>
                      setDueDate((prev) => (prev === preset.value ? "" : preset.value))
                    }
                    className={`rounded-lg px-2 py-0.5 font-medium transition-colors ${
                      dueDate === preset.value
                        ? "bg-accent text-primary"
                        : "bg-secondary text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {preset.label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Assignee Picker (shown when project has collaborators) */}
          {projectMembers.length > 1 && (
            <div className="space-y-2">
              <Label className="inline-flex items-center gap-1.5 md:text-xs">
                <UserCheck className="size-3.5 text-primary" />
                {t("collab.assigneeLabel")}
              </Label>
              <Select
                disabled={isReadOnly}
                value={assigneeUserId || "__none__"}
                onValueChange={(val) => setAssigneeUserId(!val || val === "__none__" ? "" : val)}
              >
                <SelectTrigger className="h-11 w-full rounded-xl bg-card px-2.5 md:h-9.5 md:bg-secondary">
                  <SelectValue>
                    {selectedAssignee ? (
                      <span className="inline-flex items-center gap-2">
                        <CatAvatar preset={selectedAssignee.avatar} className="size-4.5" />
                        <span>{selectedAssignee.display_name}</span>
                      </span>
                    ) : (
                      t("collab.unassigned")
                    )}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__none__">{t("collab.unassigned")}</SelectItem>
                  {projectMembers.map((member) => (
                    <SelectItem key={member.id} value={member.id}>
                      <span className="inline-flex items-center gap-2">
                        <CatAvatar preset={member.avatar} className="size-4.5" />
                        <span>{member.display_name}</span>
                      </span>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}

          {/* Tags */}
          <div className="space-y-2">
            <Label htmlFor="task-tags" className="md:text-xs">
              {t("tasks.tagsLabel")}
            </Label>
            <Input
              id="task-tags"
              value={tags}
              onChange={(e) => setTags(e.target.value)}
              placeholder="sprint-1, api, frontend"
              className="h-11 rounded-xl bg-card md:h-9.5 md:bg-secondary"
            />
          </div>


          <div className="space-y-2">
            <Label className="md:text-xs">
              {totalSubCount > 0
                ? t("tasks.subtasksLabel", { done: doneCount, total: totalSubCount })
                : t("tasks.subtasksLabelEmpty")}
            </Label>
            <div className="space-y-2 rounded-2xl border border-border/70 bg-secondary/45 p-3">
              {task ? (
                subtasks.length > 0 && (
                  <div className="space-y-1.5">
                    {subtasks.map((sub) => {
                      const nextCycle: TaskSubtaskStatus =
                        sub.status === "todo"
                          ? "in_progress"
                          : sub.status === "in_progress"
                            ? "done"
                            : "todo";
                      const stMeta = SUBTASK_STATUS_STYLE[sub.status];
                      return (
                        <div
                          key={sub.id}
                          className="group/sub flex items-center gap-2 rounded-xl bg-card/85 px-2.5 py-1.5 text-xs"
                        >
                          <Checkbox
                            checked={sub.status === "done"}
                            onCheckedChange={(checked) =>
                              void handleUpdateSubtaskStatus(sub, checked ? "done" : "todo")
                            }
                          />
                          <span
                            className={`min-w-0 flex-1 break-words ${
                              sub.status === "done"
                                ? "text-muted-foreground line-through"
                                : "text-foreground"
                            }`}
                          >
                            {sub.title}
                          </span>
                          <button
                            type="button"
                            onClick={() => void handleUpdateSubtaskStatus(sub, nextCycle)}
                            className={`shrink-0 rounded-md px-1.5 py-0.5 text-[10.5px] font-medium transition-opacity hover:opacity-80 ${stMeta.badge}`}
                          >
                            {t(stMeta.labelKey)}
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleDeleteSubtask(sub)}
                            className="shrink-0 rounded-md p-1 text-muted-foreground/70 transition-colors hover:bg-destructive/10 hover:text-destructive md:opacity-0 md:group-hover/sub:opacity-100"
                          >
                            <Trash2 className="size-3" />
                          </button>
                        </div>
                      );
                    })}
                  </div>
                )
              ) : (
                draftSubtasks.length > 0 && (
                  <div className="space-y-1.5">
                    {draftSubtasks.map((subTitle, idx) => (
                      <div
                        key={`${idx}-${subTitle}`}
                        className="flex items-center gap-2 rounded-xl bg-card/85 px-2.5 py-1.5 text-xs"
                      >
                        <span className="size-1.5 shrink-0 rounded-full bg-primary/60" />
                        <span className="min-w-0 flex-1 break-words">{subTitle}</span>
                        <button
                          type="button"
                          onClick={() =>
                            setDraftSubtasks((prev) => prev.filter((_, i) => i !== idx))
                          }
                          className="shrink-0 rounded-md p-1 text-muted-foreground hover:text-destructive"
                        >
                          <X className="size-3" />
                        </button>
                      </div>
                    ))}
                  </div>
                )
              )}

              <div className="flex items-center gap-1.5">
                <Input
                  value={newSubtaskTitle}
                  onChange={(e) => setNewSubtaskTitle(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      void handleAddSubtask();
                    }
                  }}
                  placeholder={t("tasks.subtaskPlaceholder")}
                  className="h-8.5 rounded-xl bg-card text-xs"
                />
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={subtaskBusy || !newSubtaskTitle.trim()}
                  className="h-8.5 shrink-0 rounded-xl px-2.5 text-xs"
                  onClick={() => void handleAddSubtask()}
                >
                  <Plus className="size-3.5" />
                  {t("tasks.subtaskAdd")}
                </Button>
              </div>
            </div>
          </div>

          <AttachmentPanel attachments={attachments} readOnly={isReadOnly || saving} />

          {/* Linked Note Tree Picker */}
          <LinkedNotePicker value={linkedNoteId} onChange={setLinkedNoteId} />
          {!linkedNoteId && !isReadOnly && <Button type="button" size="sm" variant="outline" disabled={!title.trim() || saving} onClick={() => void createLinkedNote()}>
            <Plus size={14}/>{t("tasks.toNote")}
          </Button>}
          {linkedNoteId && <a href={`/notes?id=${linkedNoteId}`} target="_blank" rel="noreferrer" className="text-xs text-primary">{t("tasks.openNote")} ↗</a>}
          <details className="space-y-2">
            <summary className="cursor-pointer text-xs text-muted-foreground">{t("tasks.advanced")}</summary>
            {task && <code className="text-xs">{task.issue_key}</code>}
            <div
              role="group"
              aria-labelledby="task-type-label"
              className="min-w-0 space-y-2"
            >
              <Label id="task-type-label" className="md:text-xs">
                {t("tasks.typeLabel")}
              </Label>
              <div className="grid h-11 grid-cols-4 gap-1 rounded-xl bg-secondary p-1 md:h-9.5">
                {(["task", "story", "bug", "epic"] as const).map((tp) => {
                  const meta = TASK_ISSUE_TYPE_META[tp];
                  const Icon = meta.icon;
                  return (
                    <button
                      key={tp}
                      type="button"
                      aria-pressed={issueType === tp}
                      onClick={() => setIssueType(tp)}
                      className="inline-flex h-full items-center justify-center gap-1 rounded-lg px-1 text-xs font-medium text-muted-foreground transition-colors aria-pressed:bg-card aria-pressed:text-foreground aria-pressed:shadow-xs"
                    >
                      <Icon className={`size-3.25 shrink-0 ${meta.iconClass}`} />
                      <span className="truncate">{t(meta.labelKey)}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </details>
        </div>
      </Body>

      {!page && (
        <DialogFooter>
          <Button type="button" variant="outline" className="rounded-xl" onClick={onCancel}>
            {t("common.cancel")}
          </Button>
          {!isReadOnly && saveButton}
        </DialogFooter>
      )}
    </form>
  );
}
