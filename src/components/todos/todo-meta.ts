import type { TodoPriority } from "@/types/api";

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
