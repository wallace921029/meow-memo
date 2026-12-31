import { PlanReview } from "./plan-import";
import { useState } from "react";
import { Link } from "react-router";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import {
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Columns3,
  FileText,
  List,
  Pencil,
} from "lucide-react";
import type { TaskBoard, TaskItem, TaskProject } from "@/types/api";

import { covers } from "./plan-covers";

const views = { board: Columns3, list: List, calendar: CalendarDays };
export type PlanView = keyof typeof views;

export function PlanHeader({
  plan,
  view,
  change,
  edit,
  board,
  refresh,
}: {
  plan: TaskProject;
  view: PlanView;
  change: (view: PlanView) => void;
  edit: () => void;
  board: TaskBoard | null;
  refresh: () => void;
}) {
  const { t } = useTranslation();
  const done = plan.total_count - plan.open_count;
  return (
    <section
      className={`shrink-0 border-b border-border/50 px-3 py-2.5 sm:px-5 ${plan.cover ? covers[plan.cover] : ""}`}
    >
      {plan.description && (
        <p className="mb-2 line-clamp-2 text-xs text-muted-foreground" title={plan.description}>
          {plan.description}
        </p>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs">
          {plan.archived_at && (
            <span className="rounded bg-muted px-2 py-1">{t("tasks.archived")}</span>
          )}
          <div className="h-1.5 w-16 overflow-hidden rounded-full bg-foreground/10 sm:w-28">
            <div
              className="h-full rounded-full bg-primary transition-all"
              style={{ width: (done / (plan.total_count || 1)) * 100 + "%" }}
            />
          </div>
          <span className="tabular-nums">
            {t("tasks.progress", { done, total: plan.total_count })}
          </span>
          {plan.linked_note_id && (
            <Link
              className="p-1 text-primary"
              aria-label={t("tasks.openNote")}
              title={t("tasks.openNote")}
              to={`/notes?id=${plan.linked_note_id}`}
            >
              <FileText size={15} />
            </Link>
          )}
          {plan.my_role === "owner" && (
            <button
              className="p-1 text-muted-foreground hover:text-primary"
              aria-label={t("tasks.editProject")}
              title={t("tasks.editProject")}
              onClick={edit}
            >
              <Pencil size={14} />
            </button>
          )}
          {board && board.project.id === plan.id && (
            <PlanReview key={plan.id} board={board} refresh={refresh} />
          )}
        </div>
        <div className="flex gap-0.5 rounded-xl bg-secondary/80 p-1">
          {(Object.keys(views) as PlanView[]).map((id) => {
            const Icon = views[id];
            return (
              <button
                key={id}
                onClick={() => change(id)}
                aria-pressed={view === id}
                className="flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs text-muted-foreground aria-pressed:bg-card aria-pressed:text-primary aria-pressed:shadow-xs"
              >
                <Icon size={14} />
                {t(`tasks.${id}`)}
              </button>
            );
          })}
        </div>
      </div>
    </section>
  );
}

export function PlanAgenda({
  board,
  calendar,
  open,
}: {
  board: TaskBoard;
  calendar: boolean;
  open: (task: TaskItem) => void;
}) {
  const { t, i18n } = useTranslation();
  const [month, setMonth] = useState(() => dayjs().startOf("month"));
  const start = month.subtract((month.day() + 6) % 7, "day");
  const weeks = Math.ceil((month.daysInMonth() + month.diff(start, "day")) / 7);
  const byDay = new Map<string, TaskItem[]>();
  for (const task of board.lanes.flatMap((lane) => lane.tasks)) {
    const date = task.due_date ?? "";
    if (!byDay.has(date)) byDay.set(date, []);
    byDay.get(date)!.push(task);
  }
  const row = (task: TaskItem) => (
    <button
      key={task.id}
      onClick={() => open(task)}
      className="flex w-full items-center gap-3 border-b border-border/50 px-3 py-3 text-left text-sm hover:bg-accent/50"
    >
      <span className={task.is_completed ? "text-emerald-600" : "text-muted-foreground"}>
        {task.is_completed ? "✓" : "○"}
      </span>
      <span
        className={`min-w-0 flex-1 truncate ${task.is_completed ? "line-through opacity-60" : ""}`}
      >
        {task.title}
      </span>
      {task.assignee && (
        <span className="hidden text-xs sm:inline">{task.assignee.display_name}</span>
      )}
      <span className="max-w-28 truncate text-xs text-muted-foreground">{task.column_name}</span>
      {task.due_date && (
        <span className={`text-xs tabular-nums ${task.is_overdue ? "text-rose-500" : ""}`}>
          {task.due_date}
        </span>
      )}
    </button>
  );
  return (
    <div className="min-h-0 flex-1 overflow-auto p-3 pb-28 sm:p-5 sm:pb-28 md:pb-5">
      {!calendar ? (
        board.lanes.map((lane) => (
          <section key={lane.column.id} className="mb-5">
            <h3 className="rounded-xl bg-secondary/60 px-3 py-2 text-xs font-medium">
              {lane.column.name} · {lane.tasks.length}
            </h3>
            {lane.tasks.map(row)}
          </section>
        ))
      ) : (
        <>
          <div className="mb-3 flex items-center justify-center gap-4 text-sm font-medium">
            <button
              className="p-2"
              aria-label={t("tasks.prev")}
              onClick={() => setMonth(month.subtract(1, "month"))}
            >
              <ChevronLeft size={16} />
            </button>
            <button onClick={() => setMonth(dayjs().startOf("month"))}>
              {month.toDate().toLocaleDateString(i18n.language, { year: "numeric", month: "long" })}
            </button>
            <button
              className="p-2"
              aria-label={t("tasks.next")}
              onClick={() => setMonth(month.add(1, "month"))}
            >
              <ChevronRight size={16} />
            </button>
          </div>
          <div className="grid grid-cols-7 gap-px overflow-hidden rounded-xl border bg-border/60">
            {[...t("tasks.week")].map((name, i) => (
              <div key={i} className="bg-card p-2 text-center text-xs">
                {name}
              </div>
            ))}
            {Array.from({ length: weeks * 7 }, (_, i) => {
              const date = start.add(i, "day");
              return (
                <div
                  key={i}
                  className={`min-h-20 bg-card p-0.5 sm:min-h-24 sm:p-1 ${date.isSame(month, "month") ? "" : "text-muted-foreground"}`}
                >
                  <span
                    className={`inline-grid size-6 place-items-center rounded-full text-xs ${date.isSame(dayjs(), "day") ? "bg-primary text-primary-foreground" : ""}`}
                  >
                    {date.date()}
                  </span>
                  {byDay.get(date.format("YYYY-MM-DD"))?.map((task) => (
                    <button
                      key={task.id}
                      onClick={() => open(task)}
                      title={task.title}
                      className={`mt-1 block w-full truncate rounded px-1 py-1 text-left text-[11px] hover:ring-1 ${task.is_completed ? "bg-secondary line-through" : task.is_overdue ? "bg-rose-500/10 text-rose-500" : "bg-primary/10 text-primary"}`}
                    >
                      {task.title}
                    </button>
                  ))}
                </div>
              );
            })}
          </div>
          {byDay.has("") && (
            <section className="mt-4">
              <h3 className="text-xs font-semibold">{t("tasks.noDate")}</h3>
              {byDay.get("")?.map(row)}
            </section>
          )}
        </>
      )}
    </div>
  );
}
