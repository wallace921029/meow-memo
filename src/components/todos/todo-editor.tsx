import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { Calendar, Check, ChevronLeft, Plus, Trash2, X } from "lucide-react";
import { LinkedNotePicker } from "@/components/memories/linked-note-picker";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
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
import type { TodoItem, TodoList, TodoPriority, TodoSubtask } from "@/types/api";

export const TODO_LIST_COLORS: Record<string, { dot: string; label: string }> = {
  violet: { dot: "bg-violet-500", label: "Violet" },
  sky: { dot: "bg-sky-500", label: "Sky" },
  emerald: { dot: "bg-emerald-500", label: "Emerald" },
  amber: { dot: "bg-amber-500", label: "Amber" },
  rose: { dot: "bg-rose-500", label: "Rose" },
  slate: { dot: "bg-slate-400", label: "Slate" },
};

export function getListDotClass(color: string | null | undefined): string {
  if (color && color in TODO_LIST_COLORS) {
    return TODO_LIST_COLORS[color].dot;
  }
  return "bg-primary";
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

const PRIORITY_STYLES: Record<TodoPriority, string> = {
  low: "aria-pressed:text-sky-600 dark:aria-pressed:text-sky-400",
  medium: "aria-pressed:text-amber-600 dark:aria-pressed:text-amber-400",
  high: "aria-pressed:text-rose-600 dark:aria-pressed:text-rose-400",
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
  const [subtasks, setSubtasks] = useState<TodoSubtask[]>(todo?.subtasks ?? []);
  const [draftSubtasks, setDraftSubtasks] = useState<string[]>([]);
  const [newSubtaskTitle, setNewSubtaskTitle] = useState("");
  const [subtaskBusy, setSubtaskBusy] = useState(false);
  const [saving, setSaving] = useState(false);

  const todayStr = dayjs().format("YYYY-MM-DD");
  const tomorrowStr = dayjs().add(1, "day").format("YYYY-MM-DD");

  const resolvedListId = listId === "__inbox__" ? null : listId;
  const activeListName =
    resolvedListId === null
      ? t("todos.listInboxOption")
      : lists.find((l) => l.id === resolvedListId)?.name || t("todos.listInboxOption");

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
    if (saving || !title.trim()) return;
    const form = event.currentTarget;
    const parsedTags = tags
      .split(/[,，]/)
      .map((tag) => tag.trim())
      .filter(Boolean);

    setSaving(true);
    try {
      if (todo) {
        await api.patch(`/todos/${todo.id}`, {
          title: title.trim(),
          description: description.trim(),
          is_completed: isCompleted,
          priority,
          due_date: dueDate || null,
          list_id: resolvedListId,
          tags: parsedTags,
          linked_note_id: (todo.linked_note_id ?? "") === linkedNoteId ? undefined : linkedNoteId || null,
        });
        toast.add({ title: t("todos.updatedToast"), type: "success" });
      } else {
        await api.post("/todos", {
          title: title.trim(),
          description: description.trim(),
          priority,
          due_date: dueDate || null,
          list_id: resolvedListId,
          tags: parsedTags,
          linked_note_id: linkedNoteId || null,
          subtasks: draftSubtasks,
        });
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
  const saveButton = (
    <Button type="submit" className="rounded-xl px-4" disabled={saving || !title.trim()}>
      {saving ? t("common.saving") : t("common.save")}
    </Button>
  );

  return (
    <form onSubmit={handleSubmit} className={page ? "flex min-h-0 flex-1 flex-col" : "space-y-4"}>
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

      <div
        className={
          page
            ? "min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pt-5 pb-[calc(2rem+env(safe-area-inset-bottom))]"
            : ""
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
            <fieldset className="min-w-0">
              <legend className="mb-2 text-sm font-medium md:text-xs">
                {t("todos.priorityLabel")}
              </legend>
              <div className="grid grid-cols-3 gap-1 rounded-xl bg-secondary p-1">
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
                    className={`rounded-lg py-2 text-sm font-medium text-muted-foreground transition-colors aria-pressed:bg-card aria-pressed:shadow-xs md:py-1.5 md:text-xs ${PRIORITY_STYLES[item.value]}`}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            </fieldset>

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
                    className="h-10 rounded-xl bg-card pl-8 text-xs md:h-9 md:bg-secondary"
                  />
                </div>
                {dueDate && (
                  <Button
                    type="button"
                    size="icon-sm"
                    variant="ghost"
                    aria-label={t("todos.dueClear")}
                    className="size-9 shrink-0 rounded-xl text-muted-foreground"
                    onClick={() => setDueDate("")}
                  >
                    <X className="size-3.5" />
                  </Button>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                <button
                  type="button"
                  onClick={() => setDueDate(todayStr)}
                  className={`rounded-lg px-2 py-0.5 font-medium transition-colors ${
                    dueDate === todayStr
                      ? "bg-accent text-primary"
                      : "bg-secondary text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {t("todos.dueToday")}
                </button>
                <button
                  type="button"
                  onClick={() => setDueDate(tomorrowStr)}
                  className={`rounded-lg px-2 py-0.5 font-medium transition-colors ${
                    dueDate === tomorrowStr
                      ? "bg-accent text-primary"
                      : "bg-secondary text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {t("todos.dueTomorrow")}
                </button>
              </div>
            </div>
          </div>

          {/* List + Tags */}
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="min-w-0 space-y-2">
              <Label className="md:text-xs">{t("todos.listLabel")}</Label>
              <Select
                value={listId}
                onValueChange={(val) => setListId(val || "__inbox__")}
              >
                <SelectTrigger className="h-10 w-full rounded-xl bg-card md:h-9.5 md:bg-secondary">
                  <SelectValue>{activeListName}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__inbox__">{t("todos.listInboxOption")}</SelectItem>
                  {lists.map((lst) => (
                    <SelectItem key={lst.id} value={lst.id}>
                      <span className="inline-flex items-center gap-2">
                        <span className={`size-2 rounded-full ${getListDotClass(lst.color)}`} />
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
                className="h-10 rounded-xl bg-card md:h-9.5 md:bg-secondary"
              />
            </div>
          </div>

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

          {/* Linked Note Tree Picker */}
          <LinkedNotePicker value={linkedNoteId} onChange={setLinkedNoteId} />
        </div>
      </div>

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
