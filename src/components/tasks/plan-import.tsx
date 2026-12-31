import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Sparkles } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { toast } from "@/components/ui/toast";
import {
  ResponsiveModal,
  ResponsiveModalBody,
  ResponsiveModalHeader,
  ResponsiveModalTitle,
} from "@/components/ui/responsive-modal";
import type { TaskBoard, TaskProject } from "@/types/api";

export interface DraftItem {
  title: string;
  done: boolean;
}

export function DraftPicker({
  plan,
  items,
  noteId,
  onAdded,
  existing = [],
}: {
  plan: TaskProject;
  items: DraftItem[];
  noteId?: string;
  onAdded: () => void;
  existing?: string[];
}) {
  const { t } = useTranslation();
  const [selected, setSelected] = useState(() => items.map((item) => !existing.includes(item.title)));
  const [saved, setSaved] = useState<number[]>([]);
  const [saving, setSaving] = useState(false);
  const done = plan.columns.find((c) => c.category === "done");
  const first =
    plan.columns.find((c) => c.category === "todo") ??
    plan.columns.find((c) => c.category !== "done");
  const pending = items.map((_, i) => i).filter((i) => selected[i] && !saved.includes(i));
  const blocked = pending.some((i) => (items[i].done ? !done : !first));
  const tooLong = pending.some((i) => items[i].title.length > 255);
  async function add() {
    if (saving || tooLong || blocked || !pending.length) return;
    setSaving(true);
    try {
      for (const i of pending) {
        const item = items[i];
        await api.post("/tasks", {
          title: item.title,
          project_id: plan.id,
          linked_note_id: noteId,
          column_id: item.done ? done?.id : first?.id,
        });
        setSaved((prev) => [...prev, i]);
      }
      toast.add({ title: t("tasks.imported", { count: pending.length }), type: "success" });
      onAdded();
    } catch (err) {
      toast.add({ title: getApiError(err, t("tasks.createFailed")), type: "error" });
    } finally {
      setSaving(false);
    }
  }
  if (!items.length) return null;
  return (
    <div className="space-y-2 text-sm">
      <p className="text-xs text-muted-foreground">
        {t("tasks.selectItems")} · {plan.name}
      </p>
      {items.map((item, i) => (
        <label key={i} className="flex items-start gap-2 rounded-lg p-1 hover:bg-secondary">
          <input
            type="checkbox"
            className="mt-1"
            disabled={saving || saved.includes(i)}
            checked={selected[i]}
            onChange={() => setSelected((prev) => prev.map((v, j) => (i === j ? !v : v)))}
          />
          <span className={`min-w-0 break-words ${item.done ? "line-through" : ""}`}>
            {item.title}
          </span>
          {(saved.includes(i) || existing.includes(item.title)) && (
            <span className="shrink-0 text-xs text-primary">{t("tasks.noteExisting")}</span>
          )}
        </label>
      ))}
      {tooLong && <p className="text-xs text-destructive">{t("tasks.longTitle")}</p>}
      {blocked && <p className="text-xs text-destructive">{t("tasks.noDone")}</p>}
      <Button disabled={tooLong || blocked || !pending.length || saving} onClick={() => void add()}>
        {saving ? t("common.saving") : t("tasks.subtaskAdd")} · {pending.length}
      </Button>
    </div>
  );
}

export function PlanSuggestions({
  source,
  plan,
  noteId,
  onAdded,
  existing,
}: {
  source: string;
  plan: TaskProject;
  noteId?: string;
  onAdded: () => void;
  existing?: string[];
}) {
  const { t, i18n } = useTranslation();
  const [result, setResult] = useState<{ summary: string; tasks: string[] }>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  async function generate() {
    setLoading(true);
    setError("");
    try {
      const res = await api.post("/task-projects/suggestions", {
        source,
        locale: i18n.language.startsWith("en") ? "en" : "zh-CN",
      });
      setResult(res.data);
    } catch (err) {
      setError(getApiError(err, t("tasks.loadFailed")));
    } finally {
      setLoading(false);
    }
  }
  return (
    <div className="space-y-3 text-sm">
      {result ? (
        <>
          <p className="whitespace-pre-wrap break-words">{result.summary}</p>
          {plan.my_role !== "viewer" && (
            <DraftPicker
              items={result.tasks.map((title) => ({ title, done: false }))}
              plan={plan}
              noteId={noteId}
              existing={existing}
              onAdded={onAdded}
            />
          )}
        </>
      ) : (
        <>
          <p>{t(noteId ? "tasks.sendNote" : "tasks.sendPlan")}</p>
          {source.length > 40000 && <p>{t("tasks.tooLong")}</p>}
          <Button
            disabled={loading || !source.trim() || source.length > 40000}
            onClick={() => void generate()}
          >
            <Sparkles size={15} />
            {loading ? t("common.loading") : t("tasks.generate")}
          </Button>
          {error && (
            <p role="alert" className="text-xs text-destructive">
              {error}
            </p>
          )}
        </>
      )}
    </div>
  );
}

export function PlanReview({ board, refresh }: { board: TaskBoard; refresh: () => void }) {
  const [open, setOpen] = useState(false);
  const { t } = useTranslation();
  const plan = board.project;
  return (
    <>
      <button
        className="flex items-center gap-1 p-1 text-xs text-primary"
        onClick={() => setOpen(true)}
      >
        <Sparkles size={14} />
        {t("tasks.review")}
      </button>
      <ResponsiveModal open={open} onOpenChange={setOpen}>
        <ResponsiveModalHeader>
          <ResponsiveModalTitle>
            {t("tasks.review")} · {plan.name}
          </ResponsiveModalTitle>
        </ResponsiveModalHeader>
        <ResponsiveModalBody>
          {open && (
            <PlanSuggestions
              plan={plan}
              existing={board.lanes.flatMap((l) => l.tasks.map((task) => task.title))}
              source={JSON.stringify({
                name: plan.name,
                description: plan.description,
                stages: board.lanes.map((l) => ({
                  stage: l.column.name,
                  category: l.column.category,
                  tasks: l.tasks.map((task) => ({
                    title: task.title,
                    due: task.due_date,
                    steps: task.subtasks.map((s) => ({ title: s.title, status: s.status })),
                  })),
                })),
              })}
              onAdded={() => {
                setOpen(false);
                refresh();
              }}
            />
          )}
        </ResponsiveModalBody>
      </ResponsiveModal>
    </>
  );
}
