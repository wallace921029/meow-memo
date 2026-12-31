import { Bookmark, Bug, CheckSquare, Flag, Flame, Zap } from "lucide-react";
import type { TaskIssueType, TaskPriority } from "@/types/api";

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
