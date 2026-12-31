import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { useTranslation } from "react-i18next";
import { ChevronDown, ListChecks, Plus } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { DraftPicker, PlanSuggestions, type DraftItem } from "@/components/tasks/plan-import";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { toast } from "@/components/ui/toast";
import {
  ResponsiveModal,
  ResponsiveModalBody,
  ResponsiveModalHeader,
  ResponsiveModalTitle,
} from "@/components/ui/responsive-modal";
import type { TaskProject, TaskItem, TodoItem } from "@/types/api";
import { Field, FieldError } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { requiredText } from "@/lib/validation";

function checklist(text: string) {
  const items: DraftItem[] = [];
  let fence = "";
  for (const line of text.split("\n")) {
    const marker = line.match(/^\s*(`{3,}|~{3,})/)?.[1];
    if (marker) {
      if (!fence) fence = marker;
      else if (marker.startsWith(fence)) fence = "";
      continue;
    }
    if (fence) continue;
    const match = line.match(/^\s*(?:>\s*)*(?:[-*+]|\d+[.)])\s+\[([ xX])\]\s+(.+?)\s*$/);
    if (match) items.push({ title: match[2], done: match[1] !== " " });
  }
  return items;
}

async function linkedItems<T>(path: string, noteId: string, signal: AbortSignal) {
  const items: T[] = [];
  while (!signal.aborted) {
    const { data } = await api.get<{ items: T[]; has_more: boolean }>(path, {
      params: {
        linked_note_id: noteId,
        include_completed: path === "/todos" || undefined,
        limit: 200,
        offset: items.length,
      },
      signal,
    });
    items.push(...data.items);
    if (!data.has_more || !data.items.length) break;
  }
  return items;
}

type Action = "newTodo" | "newItem" | "newPlan" | "import" | "ai";

export function NotePlans({
  noteId,
  title,
  body,
  input,
  preview,
}: {
  noteId: string;
  title: string;
  body: string;
  input: RefObject<HTMLTextAreaElement | null>;
  preview: RefObject<HTMLDivElement | null>;
}) {
  const { t, i18n } = useTranslation();
  const [plans, setPlans] = useState<TaskProject[]>([]);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [todos, setTodos] = useState<TodoItem[]>([]);
  const [expanded, setExpanded] = useState(false);
  const [action, setAction] = useState<Action | null>(null);
  const [text, setText] = useState("");
  const [excerpt, setExcerpt] = useState("");
  const [planId, setPlanId] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const lastSelection = useRef("");
  const request = useRef<AbortController | null>(null);

  const refresh = useCallback(async () => {
    request.current?.abort();
    const ctrl = new AbortController();
    request.current = ctrl;
    try {
      const [all, linkedTasks, linkedTodos] = await Promise.all([
        api.get<TaskProject[]>("/task-projects", { signal: ctrl.signal }),
        linkedItems<TaskItem>("/tasks", noteId, ctrl.signal),
        linkedItems<TodoItem>("/todos", noteId, ctrl.signal),
      ]);
      if (ctrl.signal.aborted) return;
      setPlans(all.data);
      setTasks(linkedTasks);
      setTodos(linkedTodos);
      setError("");
    } catch (err) {
      if (!ctrl.signal.aborted) setError(getApiError(err, t("tasks.loadFailed")));
    }
  }, [noteId, t]);
  useEffect(() => {
    const initial = window.setTimeout(refresh, 0);
    const timer = window.setInterval(() => {
      if (expanded && !document.hidden) void refresh();
    }, 20000);
    window.addEventListener("focus", refresh);
    return () => {
      request.current?.abort();
      window.removeEventListener("focus", refresh);
      window.clearTimeout(initial);
      window.clearInterval(timer);
    };
  }, [refresh, expanded]);

  const capture = useCallback(() => {
    const area = input.current;
    const selection = document.getSelection();
    lastSelection.current =
      selection?.anchorNode && preview.current?.contains(selection.anchorNode)
        ? selection.toString().trim()
        : (area?.value.slice(area.selectionStart, area.selectionEnd).trim() ?? "");
  }, [input, preview]);

  useEffect(() => {
    function selectedMenu(event: MouseEvent) {
      if (event.target !== input.current && !preview.current?.contains(event.target as Node)) return;
      capture();
      if (!lastSelection.current) return;
      event.preventDefault();
      setPlanId("");
      setExcerpt(lastSelection.current);
      setText(lastSelection.current);
      setAction("newTodo");
    }
    document.addEventListener("contextmenu", selectedMenu);
    return () => document.removeEventListener("contextmenu", selectedMenu);
  }, [capture, input, preview]);

  const related = plans.filter((p) => p.linked_note_id === noteId);
  const editable = plans.filter((p) => !p.archived_at && p.my_role !== "viewer");
  const target = planId
    ? editable.find((p) => p.id === planId)
    : (editable.find((p) => p.linked_note_id === noteId) ?? editable[0]);
  const linked = [...tasks, ...todos];
  const items = action ? checklist(excerpt || body) : [];
  const existing = tasks.filter((item) => item.project_id === target?.id).map((item) => item.title);
  const needsPlan = action === "newItem" || action === "import" || action === "ai";

  const form = useValidation(z.object({ text: requiredText(action === "newPlan" ? 120 : 255) }), { text });

  function close() {
    setAction(null);
    if (expanded) void refresh();
    setExpanded(true);
  }
  async function save() {
    if (saving || (action === "newItem" && !target) || !form.validate()) return;
    setSaving(true);
    try {
      if (action === "newPlan") {
        const { data } = await api.post<TaskProject>("/task-projects", {
          name: text.trim(),
          linked_note_id: noteId,
          locale: i18n.language.startsWith("en") ? "en" : "zh-CN",
        });
        setPlans((prev) => [...prev, data]);
        setPlanId(data.id);
        toast.add({ title: t("tasks.projectCreatedToast", { name: data.name }), type: "success" });
        setExpanded(true);
        setText(excerpt);
        setAction(items.length ? "import" : "newItem");
        return;
      }
      await api.post(action === "newTodo" ? "/todos" : "/tasks", {
        title: text.trim(),
        linked_note_id: noteId,
        project_id: action === "newItem" ? target?.id : undefined,
      });
      toast.add({ title: t("tasks.imported", { count: 1 }), type: "success" });
      close();
    } catch (err) {
      toast.add({ title: getApiError(err, t("tasks.createFailed")), type: "error" });
    } finally {
      setSaving(false);
    }
  }
  return (
    <section className="shrink-0 border-b border-border/50 px-3 py-1 text-xs sm:px-5">
      <div className="flex items-center justify-between gap-2">
        <button
          className="flex min-w-0 items-center gap-1 py-1.5 text-muted-foreground hover:text-primary"
          aria-expanded={expanded}
          onClick={() => setExpanded((v) => !v)}
        >
          <ChevronDown size={13} className={expanded ? "" : "-rotate-90"} />
          <span className="truncate">{t("tasks.related")}</span>
          {linked.length > 0 && (
            <span>
              {linked.filter((item) => item.is_completed).length}/{linked.length}
            </span>
          )}
          {related.length > 0 && <span>· {related.length}</span>}
        </button>
        <button
          className="flex shrink-0 items-center gap-1 rounded-lg px-2 py-1.5 text-primary hover:bg-accent"
          onPointerDown={capture}
          onClick={() => {
            form.reset();
            setPlanId("");
            setExcerpt(lastSelection.current);
            setText(lastSelection.current);
            setAction("newTodo");
          }}
        >
          <Plus size={13} />
          {t("tasks.fromNote")}
        </button>
      </div>
      {expanded && (
        <div className="max-h-[25vh] overflow-y-auto pb-1">
          {error ||
            (!related.length && !linked.length && (
              <span className="text-muted-foreground">{t("tasks.emptyNote")}</span>
            ))}
          {related.map((p) => (
            <a
              key={p.id}
              href={`/tasks?project=${p.id}`}
              target="_blank"
              rel="noreferrer"
              className="flex items-center gap-2 rounded-lg p-1.5 hover:bg-secondary"
            >
              {p.icon}
              <strong className="truncate">{p.name}</strong>
              <span>
                {t("tasks.progress", { done: p.total_count - p.open_count, total: p.total_count })}
              </span>
              {p.archived_at && t("tasks.archived")} ↗
            </a>
          ))}
          {linked.map((item) => (
            <a
              key={item.id}
              target="_blank"
              rel="noreferrer"
              href={`/${"project_id" in item ? "tasks" : "todos"}?id=${item.id}`}
              className="flex items-center gap-2 rounded-lg p-1.5 hover:bg-secondary"
            >
              <span>{item.is_completed ? "✓" : "○"}</span>
              <span className={`min-w-0 flex-1 truncate ${item.is_completed ? "line-through" : ""}`}>
                {item.title}
              </span>
              <span className="max-w-[45%] truncate text-muted-foreground">
                {"project_id" in item ? item.project_name + " · " + item.column_name : t("nav.todos")}
              </span>{" "}
              ↗
            </a>
          ))}
        </div>
      )}
      <ResponsiveModal
        open={!!action}
        onOpenChange={(v) => {
          if (!v && !saving) setAction(null);
        }}
      >
        <ResponsiveModalHeader>
          <ResponsiveModalTitle>
            <ListChecks className="mr-2 inline" size={16} />
            {t("tasks.fromNote")}
          </ResponsiveModalTitle>
        </ResponsiveModalHeader>
        <ResponsiveModalBody className="space-y-4 text-sm">
          <div className="flex flex-wrap gap-1">
            {(["newTodo", "newItem", "newPlan", "import", "ai"] as const).map((key) => (
              <button
                key={key}
                aria-pressed={action === key}
                disabled={saving || (key === "import" && !items.length)}
                className="rounded-lg px-2 py-2 text-xs hover:bg-secondary disabled:opacity-40 aria-pressed:bg-accent aria-pressed:text-primary"
                onClick={() => {
                  form.reset();
                  setAction(key);
                  setText(key === "newPlan" ? title.slice(0, 120) : excerpt);
                }}
              >
                {t(`tasks.${key}`)}
              </button>
            ))}
          </div>
          {needsPlan &&
            (target ? (
              <>
                <select
                  aria-label={t("tasks.choose")}
                  value={target.id}
                  onChange={(e) => setPlanId(e.target.value)}
                  className="w-full rounded-xl bg-secondary p-2"
                >
                  {editable.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.icon} {p.name}
                    </option>
                  ))}
                </select>
                {(target.is_shared_with_me || !!target.collaborator_count) && (
                  <p className="text-xs text-amber-600">{t("tasks.sharedWarning")}</p>
                )}
              </>
            ) : (
              <p>{error || t("tasks.noPlan")}</p>
            ))}
          {action === "import" && target && (
            <>
              <p className="text-xs text-muted-foreground">{t("tasks.source")}</p>
              <DraftPicker
                key={target.id}
                plan={target}
                items={items}
                existing={existing}
                noteId={noteId}
                onAdded={close}
              />
            </>
          )}
          {action === "ai" && target && (
            <PlanSuggestions
              key={target.id}
              plan={target}
              noteId={noteId}
              source={excerpt || body}
              existing={existing}
              onAdded={close}
            />
          )}
          {(action === "newTodo" || action === "newPlan" || (action === "newItem" && target)) && (
            <>
              <Field {...form.group("text")}>
                <Input
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  aria-label={t(action === "newPlan" ? "tasks.planName" : "tasks.itemName")}
                  placeholder={t("tasks.selectText")}
                  {...form.field("text")}
                />
                <FieldError {...form.error("text")} />
              </Field>
              <Button
                disabled={saving}
                onClick={() => void save()}
              >
                {action === "newPlan" ? t("tasks.newProject") : t("common.save")}
              </Button>
            </>
          )}
        </ResponsiveModalBody>
      </ResponsiveModal>
    </section>
  );
}
