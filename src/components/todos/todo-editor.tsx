import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { Calendar, Check, ChevronLeft, Flag, Plus, Trash2, UserCheck, X } from "lucide-react";
import { AttachmentPanel } from "@/components/files/attachment-panel";
import { useAttachments } from "@/components/files/use-attachments";
import { LinkedNotePicker } from "@/components/memories/linked-note-picker";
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
  TodoItem,
  TodoList,
  TodoPriority,
  TodoSubtask,
  UserBrief,
} from "@/types/api";

export const TODO_LIST_COLORS: Record<string, { dot: string; label: string; hex: string }> = {
  red: { dot: "bg-red-500", label: "Red", hex: "#ef4444" },
  rose: { dot: "bg-rose-500", label: "Rose", hex: "#f43f5e" },
  pink: { dot: "bg-pink-500", label: "Pink", hex: "#ec4899" },
  fuchsia: { dot: "bg-fuchsia-500", label: "Fuchsia", hex: "#d946ef" },
  purple: { dot: "bg-purple-500", label: "Purple", hex: "#a855f7" },
  violet: { dot: "bg-violet-500", label: "Violet", hex: "#8b5cf6" },
  indigo: { dot: "bg-indigo-500", label: "Indigo", hex: "#6366f1" },
  blue: { dot: "bg-blue-500", label: "Blue", hex: "#3b82f6" },
  sky: { dot: "bg-sky-500", label: "Sky", hex: "#0ea5e9" },
  cyan: { dot: "bg-cyan-500", label: "Cyan", hex: "#06b6d4" },
  teal: { dot: "bg-teal-500", label: "Teal", hex: "#14b8a6" },
  emerald: { dot: "bg-emerald-500", label: "Emerald", hex: "#10b981" },
  green: { dot: "bg-green-500", label: "Green", hex: "#22c55e" },
  lime: { dot: "bg-lime-500", label: "Lime", hex: "#84cc16" },
  yellow: { dot: "bg-yellow-500", label: "Yellow", hex: "#eab308" },
  amber: { dot: "bg-amber-500", label: "Amber", hex: "#f59e0b" },
  orange: { dot: "bg-orange-500", label: "Orange", hex: "#f97316" },
  slate: { dot: "bg-slate-400", label: "Slate", hex: "#94a3b8" },
};

const HEX_COLOR_RE = /^#[0-9a-fA-F]{6}$/;

export function isCustomHexColor(color: string | null | undefined): boolean {
  return Boolean(color && HEX_COLOR_RE.test(color));
}

export function resolveListHex(color: string | null | undefined): string {
  if (color && color in TODO_LIST_COLORS) {
    return TODO_LIST_COLORS[color].hex;
  }
  if (isCustomHexColor(color)) {
    return color as string;
  }
  return TODO_LIST_COLORS.violet.hex;
}

export function getListDotClass(color: string | null | undefined): string {
  if (color && color in TODO_LIST_COLORS) {
    return TODO_LIST_COLORS[color].dot;
  }
  if (isCustomHexColor(color)) {
    return "";
  }
  return "bg-primary";
}

export function getListDotStyle(color: string | null | undefined): { backgroundColor: string } | undefined {
  if (isCustomHexColor(color)) {
    return { backgroundColor: color as string };
  }
  return undefined;
}

interface TodoEditorProps {
  page?: boolean;
  todo?: TodoItem;
  lists: TodoList[];
  defaultListId?: string | null;
  defaultDueDate?: string | null;
  onCancel: () => void;
  onSaved: () => void;
}

export const PRIORITY_META: Record<
  TodoPriority,
  { iconClass: string; badgeClass: string; ringClass: string; activeTextClass: string }
> = {
  high: {
    iconClass: "fill-rose-500/25 text-rose-500",
    badgeClass: "bg-rose-500/12 text-rose-600 dark:text-rose-400",
    ringClass: "border-rose-500/80 hover:border-rose-500 hover:bg-rose-500/10",
    activeTextClass: "aria-pressed:text-rose-600 dark:aria-pressed:text-rose-400",
  },
  medium: {
    iconClass: "fill-amber-500/25 text-amber-500",
    badgeClass: "bg-amber-500/12 text-amber-700 dark:text-amber-400",
    ringClass: "border-amber-500/75 hover:border-amber-500 hover:bg-amber-500/10",
    activeTextClass: "aria-pressed:text-amber-600 dark:aria-pressed:text-amber-400",
  },
  low: {
    iconClass: "fill-sky-500/20 text-sky-500",
    badgeClass: "bg-sky-500/12 text-sky-600 dark:text-sky-400",
    ringClass: "border-sky-500/65 hover:border-sky-500 hover:bg-sky-500/10",
    activeTextClass: "aria-pressed:text-sky-600 dark:aria-pressed:text-sky-400",
  },
};

export function TodoEditor({
  page,
  todo,
  lists,
  defaultListId = null,
  defaultDueDate = null,
  onCancel,
  onSaved,
}: TodoEditorProps) {
  const { t } = useTranslation();
  const [title, setTitle] = useState(todo?.title ?? "");
  const [description, setDescription] = useState(todo?.description ?? "");
  const [isCompleted, setIsCompleted] = useState(todo?.is_completed ?? false);
  const [priority, setPriority] = useState<TodoPriority>(todo?.priority ?? "medium");
  const [dueDate, setDueDate] = useState<string>(todo?.due_date ?? defaultDueDate ?? "");
  const [listId, setListId] = useState<string>(todo?.list_id ?? defaultListId ?? "__inbox__");
  const [tags, setTags] = useState(todo?.tags.join(", ") ?? "");
  const [linkedNoteId, setLinkedNoteId] = useState(todo?.linked_note_id ?? "");
  const [assigneeUserId, setAssigneeUserId] = useState<string>(todo?.assignee_user_id ?? "");
  const [listMembers, setListMembers] = useState<UserBrief[]>([]);
  const [subtasks, setSubtasks] = useState<TodoSubtask[]>(todo?.subtasks ?? []);
  const [draftSubtasks, setDraftSubtasks] = useState<string[]>([]);
  const [newSubtaskTitle, setNewSubtaskTitle] = useState("");
  const [subtaskBusy, setSubtaskBusy] = useState(false);
  const [saving, setSaving] = useState(false);

  const todayStr = dayjs().format("YYYY-MM-DD");
  const tomorrowStr = dayjs().add(1, "day").format("YYYY-MM-DD");
  const nextWeekStr = dayjs().add(7, "day").format("YYYY-MM-DD");

  const resolvedListId = listId === "__inbox__" ? null : listId;
  const activeList = resolvedListId ? lists.find((l) => l.id === resolvedListId) : undefined;
  const activeListName = activeList?.name || t("todos.listInboxOption");
  const isSharedList = Boolean(
    activeList && (activeList.is_shared_with_me || (activeList.collaborator_count ?? 0) > 0),
  );
  const isReadOnly = todo?.my_role === "viewer" || activeList?.my_role === "viewer";
  const attachments = useAttachments("todo", todo?.id, Boolean(activeList?.is_shared_with_me));
  const editableLists = todo ? lists : lists.filter((l) => l.my_role !== "viewer");

  useEffect(() => {
    if (!resolvedListId || !isSharedList) {
      setListMembers([]);
      if (!isSharedList) setAssigneeUserId("");
      return;
    }
    let cancelled = false;
    api
      .get<ResourceCollaborators>(`/collaborations/todo_list/${resolvedListId}`)
      .then((res) => {
        if (cancelled) return;
        setListMembers([res.data.owner, ...res.data.collaborators.map((c) => c.user)]);
      })
      .catch(() => {
        if (!cancelled) setListMembers([]);
      });
    return () => {
      cancelled = true;
    };
  }, [resolvedListId, isSharedList]);

  const selectedAssignee = listMembers.find((m) => m.id === assigneeUserId) ?? null;

  const doneCount = todo
    ? subtasks.filter((s) => s.is_completed).length
    : 0;
  const totalSubCount = todo ? subtasks.length : draftSubtasks.length;

  async function handleAddSubtask() {
    const trimmed = newSubtaskTitle.trim();
    if (!trimmed) return;
    if (!todo) {
      setDraftSubtasks((prev) => [...prev, trimmed]);
      setNewSubtaskTitle("");
      return;
    }
    setSubtaskBusy(true);
    try {
      const res = await api.post<TodoSubtask>(`/todos/${todo.id}/subtasks`, { title: trimmed });
      setSubtasks((prev) => [...prev, res.data]);
      setNewSubtaskTitle("");
    } catch (err) {
      toast.add({ title: getApiError(err, t("todos.subtaskOpFailed")), type: "error" });
    } finally {
      setSubtaskBusy(false);
    }
  }

  async function handleToggleSubtask(sub: TodoSubtask) {
    if (!todo) return;
    const nextDone = !sub.is_completed;
    setSubtasks((prev) =>
      prev.map((item) => (item.id === sub.id ? { ...item, is_completed: nextDone } : item)),
    );
    try {
      const res = await api.patch<TodoSubtask>(`/todos/${todo.id}/subtasks/${sub.id}`, {
        is_completed: nextDone,
      });
      setSubtasks((prev) => prev.map((item) => (item.id === sub.id ? res.data : item)));
    } catch (err) {
      setSubtasks((prev) =>
        prev.map((item) => (item.id === sub.id ? { ...item, is_completed: sub.is_completed } : item)),
      );
      toast.add({ title: getApiError(err, t("todos.subtaskOpFailed")), type: "error" });
    }
  }

  async function handleDeleteSubtask(sub: TodoSubtask) {
    if (!todo) return;
    try {
      await api.delete(`/todos/${todo.id}/subtasks/${sub.id}`);
      setSubtasks((prev) => prev.filter((item) => item.id !== sub.id));
    } catch (err) {
      toast.add({ title: getApiError(err, t("todos.subtaskOpFailed")), type: "error" });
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
      if (todo) {
        const patchPayload: Record<string, unknown> = {
          title: title.trim(),
          description: description.trim(),
          is_completed: isCompleted,
          priority,
          due_date: dueDate || null,
          tags: parsedTags,
          assignee_user_id: isSharedList ? assigneeUserId || null : null,
          linked_note_id:
            (todo.linked_note_id ?? "") === linkedNoteId ? undefined : linkedNoteId || null,
        };
        if (todo.my_role !== "editor") {
          patchPayload.list_id = resolvedListId;
        }
        await api.patch(`/todos/${todo.id}`, patchPayload);
        toast.add({ title: t("todos.updatedToast"), type: "success" });
      } else {
        const res = await api.post<TodoItem>("/todos", {
          title: title.trim(),
          description: description.trim(),
          priority,
          due_date: dueDate || null,
          list_id: resolvedListId,
          tags: parsedTags,
          assignee_user_id: isSharedList ? assigneeUserId || null : null,
          linked_note_id: linkedNoteId || null,
          subtasks: draftSubtasks,
        });
        await attachments.saveDrafts(res.data.id);
        toast.add({ title: t("todos.createdToast"), type: "success" });
      }
      if (form.isConnected) onSaved();
    } catch (err) {
      toast.add({ title: getApiError(err, t("todos.saveFailed")), type: "error" });
    } finally {
      setSaving(false);
    }
  }

  const headerTitle = t(todo ? "todos.editDialogTitle" : "todos.createDialogTitle");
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
            aria-label={t("todos.backToList")}
            onClick={onCancel}
            disabled={saving}
            className="absolute left-1 grid size-11 place-items-center rounded-xl text-primary active:bg-accent"
          >
            <ChevronLeft className="size-6" />
          </button>
          <h1 className="text-base font-semibold">{headerTitle}</h1>
          <div className="absolute right-3">{saveButton}</div>
        </header>
      ) : (
        <DialogHeader>
          <DialogTitle>{headerTitle}</DialogTitle>
          <DialogDescription>{t("todos.editorDesc")}</DialogDescription>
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
          {/* Title + Optional Completion Toggle */}
          <div className="space-y-2">
            <Label htmlFor="todo-title" className="md:text-xs">
              {t("todos.titleLabel")}
            </Label>
            <div className="flex items-center gap-2.5">
              {todo && (
                <button
                  type="button"
                  aria-label={isCompleted ? t("todos.markIncomplete") : t("todos.markComplete")}
                  onClick={() => setIsCompleted((prev) => !prev)}
                  className={`flex size-6 shrink-0 items-center justify-center rounded-full border-2 transition-colors ${
                    isCompleted
                      ? "border-emerald-500 bg-emerald-500 text-white"
                      : "border-muted-foreground/45 hover:border-primary"
                  }`}
                >
                  {isCompleted && <Check className="size-3.5" strokeWidth={2.5} />}
                </button>
              )}
              <Input
                id="todo-title"
                required
                autoFocus={!page}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder={t("todos.titlePlaceholder")}
                className={`h-11 rounded-xl bg-card md:h-9.5 md:bg-secondary ${
                  isCompleted ? "line-through opacity-65" : ""
                }`}
              />
            </div>
          </div>

          {/* Description */}
          <div className="space-y-2">
            <Label htmlFor="todo-desc" className="md:text-xs">
              {t("todos.descLabel")}
            </Label>
            <Textarea
              id="todo-desc"
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder={t("todos.descPlaceholder")}
              className="min-h-20 rounded-xl bg-card leading-relaxed md:bg-secondary"
            />
          </div>

          {/* Priority + Due Date */}
          <div className="grid gap-4 sm:grid-cols-2">
            <div
              role="group"
              aria-labelledby="todo-priority-label"
              className="min-w-0 space-y-2"
            >
              <Label id="todo-priority-label" className="md:text-xs">
                {t("todos.priorityLabel")}
              </Label>
              <div className="grid h-11 grid-cols-3 gap-1 rounded-xl bg-secondary p-1 md:h-9.5">
                {(
                  [
                    { value: "low", label: t("todos.priorityShortLow") },
                    { value: "medium", label: t("todos.priorityShortMedium") },
                    { value: "high", label: t("todos.priorityShortHigh") },
                  ] as const
                ).map((item) => (
                  <button
                    key={item.value}
                    type="button"
                    aria-pressed={priority === item.value}
                    onClick={() => setPriority(item.value)}
                    className={`inline-flex h-full items-center justify-center gap-1.5 rounded-lg text-sm font-medium text-muted-foreground transition-colors aria-pressed:bg-card aria-pressed:shadow-xs md:text-xs ${PRIORITY_META[item.value].activeTextClass}`}
                  >
                    <Flag className={`size-3.5 ${PRIORITY_META[item.value].iconClass}`} />
                    <span>{item.label}</span>
                  </button>
                ))}
              </div>
            </div>

            <div className="min-w-0 space-y-2">
              <Label htmlFor="todo-due" className="md:text-xs">
                {t("todos.dueDateLabel")}
              </Label>
              <div className="flex items-center gap-1.5">
                <div className="relative min-w-0 flex-1">
                  <Calendar className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    id="todo-due"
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
                    aria-label={t("todos.dueClear")}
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

          {/* List + Tags */}
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="min-w-0 space-y-2">
              <Label className="md:text-xs">{t("todos.listLabel")}</Label>
              <Select
                disabled={isReadOnly || Boolean(todo && todo.my_role && todo.my_role !== "owner")}
                value={listId}
                onValueChange={(val) => setListId(val || "__inbox__")}
              >
                <SelectTrigger className="h-11 w-full rounded-xl bg-card px-2.5 md:h-9.5 md:bg-secondary">
                  <SelectValue>
                    {activeList ? (
                      <span className="inline-flex min-w-0 items-center gap-2">
                        <span
                          className={`size-2 shrink-0 rounded-full ${getListDotClass(activeList.color)}`}
                          style={getListDotStyle(activeList.color)}
                        />
                        <span className="truncate">{activeListName}</span>
                      </span>
                    ) : (
                      activeListName
                    )}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__inbox__">{t("todos.listInboxOption")}</SelectItem>
                  {editableLists.map((lst) => (
                    <SelectItem key={lst.id} value={lst.id}>
                      <span className="inline-flex items-center gap-2">
                        <span
                          className={`size-2 rounded-full ${getListDotClass(lst.color)}`}
                          style={getListDotStyle(lst.color)}
                        />
                        <span>{lst.name}</span>
                      </span>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="min-w-0 space-y-2">
              <Label htmlFor="todo-tags" className="md:text-xs">
                {t("todos.tagsLabel")}
              </Label>
              <Input
                id="todo-tags"
                value={tags}
                onChange={(e) => setTags(e.target.value)}
                placeholder="sprint, backend"
                className="h-11 rounded-xl bg-card md:h-9.5 md:bg-secondary"
              />
            </div>
          </div>

          {/* Assignee Picker (shown for shared lists) */}
          {isSharedList && listMembers.length > 0 && (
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
                  {listMembers.map((member) => (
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

          {/* Interactive Subtasks Checklist */}
          <div className="space-y-2">
            <Label className="md:text-xs">
              {totalSubCount > 0
                ? t("todos.subtasksLabel", { done: doneCount, total: totalSubCount })
                : t("todos.subtasksLabelEmpty")}
            </Label>
            <div className="space-y-2 rounded-2xl border border-border/70 bg-secondary/45 p-3">
              {todo ? (
                subtasks.length > 0 && (
                  <div className="space-y-1.5">
                    {subtasks.map((sub) => (
                      <div
                        key={sub.id}
                        className="group/sub flex items-center gap-2 rounded-xl bg-card/85 px-2.5 py-1.5 text-xs"
                      >
                        <Checkbox
                          checked={sub.is_completed}
                          onCheckedChange={() => void handleToggleSubtask(sub)}
                        />
                        <span
                          className={`min-w-0 flex-1 break-words ${
                            sub.is_completed
                              ? "text-muted-foreground line-through"
                              : "text-foreground"
                          }`}
                        >
                          {sub.title}
                        </span>
                        <button
                          type="button"
                          onClick={() => void handleDeleteSubtask(sub)}
                          className="shrink-0 rounded-md p-1 text-muted-foreground/70 transition-colors hover:bg-destructive/10 hover:text-destructive md:opacity-0 md:group-hover/sub:opacity-100"
                        >
                          <Trash2 className="size-3" />
                        </button>
                      </div>
                    ))}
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
                  placeholder={t("todos.subtaskPlaceholder")}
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
                  {t("todos.subtaskAdd")}
                </Button>
              </div>
            </div>
          </div>

          <AttachmentPanel attachments={attachments} readOnly={isReadOnly || saving} />

          {/* Linked Note Tree Picker */}
          <LinkedNotePicker value={linkedNoteId} onChange={setLinkedNoteId} />
        </div>
      </Body>

      {!page && (
        <DialogFooter>
          <Button type="button" variant="outline" className="rounded-xl" onClick={onCancel}>
            {t("common.cancel")}
          </Button>
          {saveButton}
        </DialogFooter>
      )}
    </form>
  );
}
