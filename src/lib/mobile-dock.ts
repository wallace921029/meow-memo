import { useCallback, useSyncExternalStore } from "react";
import {
  Brain,
  CheckSquare,
  FileText,
  Kanban,
  Library,
  Sparkles,
  type LucideIcon,
} from "lucide-react";

export type DockModuleId = "wiki" | "notes" | "knowledge" | "todos" | "tasks" | "memories";

export interface DockModuleMeta {
  id: DockModuleId;
  to: string;
  labelKey:
    | "nav.wiki"
    | "nav.notes"
    | "nav.knowledge"
    | "nav.todos"
    | "nav.tasks"
    | "nav.memories";
  icon: LucideIcon;
}

export const ALL_DOCK_MODULES: readonly DockModuleMeta[] = [
  { id: "wiki", to: "/wiki", labelKey: "nav.wiki", icon: Sparkles },
  { id: "notes", to: "/notes", labelKey: "nav.notes", icon: FileText },
  { id: "knowledge", to: "/knowledge", labelKey: "nav.knowledge", icon: Library },
  { id: "todos", to: "/todos", labelKey: "nav.todos", icon: CheckSquare },
  { id: "tasks", to: "/tasks", labelKey: "nav.tasks", icon: Kanban },
  { id: "memories", to: "/memories", labelKey: "nav.memories", icon: Brain },
] as const;

export const DEFAULT_MOBILE_DOCK_MODULES: readonly DockModuleId[] = [
  "wiki",
  "notes",
  "todos",
] as const;

export const MIN_DOCK_MODULES = 1;
export const MAX_DOCK_MODULES = 5;

const STORAGE_KEY = "meow_mobile_dock_v1";
const CHANGE_EVENT = "meow:mobile-dock-changed";
const VALID_IDS = new Set<string>(ALL_DOCK_MODULES.map((m) => m.id));

let cachedRaw: string | null | undefined = undefined;
let cachedList: DockModuleId[] = [...DEFAULT_MOBILE_DOCK_MODULES];

function readDockModules(): DockModuleId[] {
  if (typeof window === "undefined") return [...DEFAULT_MOBILE_DOCK_MODULES];
  let raw: string | null = null;
  try {
    raw = window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return [...DEFAULT_MOBILE_DOCK_MODULES];
  }
  if (raw === cachedRaw) return cachedList;
  cachedRaw = raw;
  if (!raw) {
    cachedList = [...DEFAULT_MOBILE_DOCK_MODULES];
    return cachedList;
  }
  try {
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) {
      const cleaned = parsed.filter(
        (id, idx): id is DockModuleId =>
          typeof id === "string" && VALID_IDS.has(id) && parsed.indexOf(id) === idx,
      );
      if (cleaned.length >= MIN_DOCK_MODULES && cleaned.length <= MAX_DOCK_MODULES) {
        cachedList = cleaned;
        return cachedList;
      }
    }
  } catch {
    // ignore corrupt localStorage
  }
  cachedList = [...DEFAULT_MOBILE_DOCK_MODULES];
  return cachedList;
}

export function setMobileDockModules(next: DockModuleId[]): void {
  const unique = next.filter(
    (id, idx): id is DockModuleId => VALID_IDS.has(id) && next.indexOf(id) === idx,
  );
  const clamped =
    unique.length < MIN_DOCK_MODULES
      ? [...DEFAULT_MOBILE_DOCK_MODULES]
      : unique.slice(0, MAX_DOCK_MODULES);
  const serialized = JSON.stringify(clamped);
  cachedRaw = serialized;
  cachedList = clamped;
  try {
    window.localStorage.setItem(STORAGE_KEY, serialized);
  } catch {
    // ignore storage errors
  }
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

/** Forgets the choice, so that the device follows the default from now on. */
export function resetMobileDockModules(): void {
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    // ignore storage errors
  }
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

function subscribe(callback: () => void): () => void {
  window.addEventListener(CHANGE_EVENT, callback);
  window.addEventListener("storage", callback);
  return () => {
    window.removeEventListener(CHANGE_EVENT, callback);
    window.removeEventListener("storage", callback);
  };
}

export function useMobileDockModules() {
  const modules = useSyncExternalStore(
    subscribe,
    readDockModules,
    () => [...DEFAULT_MOBILE_DOCK_MODULES],
  );

  const toggleModule = useCallback(
    (id: DockModuleId) => {
      if (modules.includes(id)) {
        if (modules.length <= MIN_DOCK_MODULES) return;
        setMobileDockModules(modules.filter((m) => m !== id));
      } else {
        if (modules.length >= MAX_DOCK_MODULES) return;
        setMobileDockModules([...modules, id]);
      }
    },
    [modules],
  );

  const moveModule = useCallback(
    (id: DockModuleId, delta: -1 | 1) => {
      const idx = modules.indexOf(id);
      if (idx === -1) return;
      const target = idx + delta;
      if (target < 0 || target >= modules.length) return;
      const next = [...modules];
      [next[idx], next[target]] = [next[target], next[idx]];
      setMobileDockModules(next);
    },
    [modules],
  );

  const items = modules
    .map((id) => ALL_DOCK_MODULES.find((m) => m.id === id))
    .filter((m): m is DockModuleMeta => Boolean(m));

  return {
    moduleIds: modules,
    items,
    toggleModule,
    moveModule,
    reset: resetMobileDockModules,
  };
}
