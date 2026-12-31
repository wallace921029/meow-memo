import { createContext, useContext, useEffect, useId } from "react";

export interface ShellSidebarContextValue {
  sidebarOpen: boolean;
  setSidebarOpen: (open: boolean) => void;
  toggleSidebar: () => void;
  sidebarSlotEl: HTMLDivElement | null;
  setMobileDockHiddenById: (id: string, hidden: boolean) => void;
}

export const ShellSidebarContext = createContext<ShellSidebarContextValue | null>(null);

export function useShellSidebar() {
  const ctx = useContext(ShellSidebarContext);
  if (!ctx) {
    throw new Error("useShellSidebar must be used within AppShell");
  }
  return ctx;
}

export function useHideMobileDock(hidden: boolean) {
  const { setMobileDockHiddenById } = useShellSidebar();
  const id = useId();

  useEffect(() => {
    setMobileDockHiddenById(id, hidden);
    return () => {
      setMobileDockHiddenById(id, false);
    };
  }, [id, hidden, setMobileDockHiddenById]);
}
