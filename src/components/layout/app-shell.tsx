import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { matchPath, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import { AnimatePresence, motion } from "motion/react";
import {
  ArchiveRestore,
  Brain,
  Check,
  CheckSquare,
  ChevronsUpDown,
  CircleUserRound,
  FileText,
  Globe,
  Kanban,
  Library,
  LogOut,
  Monitor,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings,
  Sparkles,
  Sun,
  Users,
} from "lucide-react";
import { useAuth } from "@/context/auth-context";
import { useLanguage } from "@/context/language-context";
import { useTheme, type ThemePreference } from "@/context/theme-context";
import type { LanguagePreference } from "@/i18n";
import { api, getApiError } from "@/lib/api";
import type { FriendSummary, SearchHit, SearchResponse } from "@/types/api";
import { LiquidAurora, type AuroraTheme } from "@/components/ui/liquid-aurora";
import { AccountMenuSummary } from "@/components/settings/account-summary";
import { CatAvatar } from "@/components/ui/cat-avatar";
import { MeowEmptyCat, MeowLogo } from "@/components/ui/meow-logo";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { TruncatedText } from "@/components/ui/truncated-tooltip";
import { SPRING_BOUNCY, SPRING_GENTLE, SPRING_SNAPPY } from "@/lib/motion";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

const MOBILE_NAV_ITEMS = [
  { to: "/notes", labelKey: "nav.notes", icon: FileText },
  { to: "/todos", labelKey: "nav.todos", icon: CheckSquare },
  { to: "/tasks", labelKey: "nav.tasks", icon: Kanban },
  { to: "/knowledge", labelKey: "nav.knowledge", icon: Library },
  { to: "/memories", labelKey: "nav.memories", icon: Brain },
  { to: "/me", labelKey: "nav.me", icon: CircleUserRound },
] as const;

interface ShellSidebarContextValue {
  sidebarOpen: boolean;
  setSidebarOpen: (open: boolean) => void;
  toggleSidebar: () => void;
  sidebarSlotEl: HTMLDivElement | null;
  setMobileDockHiddenById: (id: string, hidden: boolean) => void;
}

const ShellSidebarContext = createContext<ShellSidebarContextValue | null>(null);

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

export function SidebarPortal({ children }: { children: ReactNode }) {
  const { sidebarSlotEl } = useShellSidebar();
  if (!sidebarSlotEl) return null;
  return createPortal(children, sidebarSlotEl);
}

export function SidebarExpandLogoButton({ className = "" }: { className?: string }) {
  const { t } = useTranslation();
  const { sidebarOpen, setSidebarOpen } = useShellSidebar();
  if (sidebarOpen) return null;
  return (
    <SimpleTooltip content={t("shell.expandSidebar")} side="right">
      <motion.button
        type="button"
        initial={{ opacity: 0, scale: 0.85 }}
        animate={{ opacity: 1, scale: 1 }}
        whileTap={{ scale: 0.92 }}
        transition={SPRING_BOUNCY}
        onClick={() => setSidebarOpen(true)}
        className={`group/expand relative hidden size-8 shrink-0 items-center justify-center rounded-xl text-muted-foreground transition-colors hover:bg-foreground/[0.06] hover:text-foreground md:inline-flex ${className}`}
      >
        <MeowLogo
          size={22}
          className="transition-all duration-150 group-hover/expand:scale-90 group-hover/expand:opacity-0"
        />
        <PanelLeftOpen className="absolute size-4 scale-90 opacity-0 transition-all duration-150 group-hover/expand:scale-100 group-hover/expand:opacity-100" />
      </motion.button>
    </SimpleTooltip>
  );
}

const THEME_OPTIONS: Array<{ value: ThemePreference; labelKey: string; icon: typeof Monitor }> = [
  { value: "system", labelKey: "theme.system", icon: Monitor },
  { value: "light", labelKey: "theme.light", icon: Sun },
  { value: "dark", labelKey: "theme.dark", icon: Moon },
];

const LANGUAGE_OPTIONS: Array<{ value: LanguagePreference; labelKey: string }> = [
  { value: "system", labelKey: "language.system" },
  { value: "zh-CN", labelKey: "language.zhCN" },
  { value: "en", labelKey: "language.en" },
];

const SIDEBAR_WIDTH_KEY = "meow_memo_sidebar_width";
const DEFAULT_SIDEBAR_WIDTH = 264;
const MIN_SIDEBAR_WIDTH = 200;
const MAX_SIDEBAR_WIDTH = 440;
const COMPACT_BRAND_WIDTH = 244;

function readInitialSidebarWidth(): number {
  if (typeof window === "undefined") return DEFAULT_SIDEBAR_WIDTH;
  try {
    const raw = Number(localStorage.getItem(SIDEBAR_WIDTH_KEY));
    if (Number.isFinite(raw) && raw >= MIN_SIDEBAR_WIDTH && raw <= MAX_SIDEBAR_WIDTH) {
      return raw;
    }
  } catch {
    // ignore storage errors
  }
  return DEFAULT_SIDEBAR_WIDTH;
}

type SearchScope = "all" | "notes" | "todos" | "tasks" | "knowledge" | "memories";

const AURORA_THEMES: AuroraTheme[] = ["todos", "tasks", "knowledge", "memories"];

export function AppShell() {
  const { t } = useTranslation();
  const { user, logout } = useAuth();
  const displayName = user?.nickname || user?.username || "";
  const { theme, setTheme } = useTheme();
  const { language, setLanguage } = useLanguage();
  const navigate = useNavigate();
  const location = useLocation();

  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [sidebarWidth, setSidebarWidth] = useState<number>(readInitialSidebarWidth);
  const [isResizing, setIsResizing] = useState(false);
  const widthRef = useRef(sidebarWidth);
  const [sidebarSlotEl, setSidebarSlotEl] = useState<HTMLDivElement | null>(null);
  const [hiddenDockIds, setHiddenDockIds] = useState<Set<string>>(() => new Set());

  const setMobileDockHiddenById = useCallback((id: string, hidden: boolean) => {
    setHiddenDockIds((prev) => {
      const has = prev.has(id);
      if (hidden === has) return prev;
      const next = new Set(prev);
      if (hidden) next.add(id);
      else next.delete(id);
      return next;
    });
  }, []);

  const mobileDockHidden = hiddenDockIds.size > 0;

  useEffect(() => {
    widthRef.current = sidebarWidth;
  }, [sidebarWidth]);

  const startResize = useCallback((e: ReactMouseEvent<HTMLDivElement>) => {
    e.preventDefault();
    const startX = e.clientX;
    const startWidth = widthRef.current;
    setIsResizing(true);
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";

    const onMouseMove = (moveEvent: MouseEvent) => {
      const next = Math.min(
        MAX_SIDEBAR_WIDTH,
        Math.max(MIN_SIDEBAR_WIDTH, startWidth + (moveEvent.clientX - startX)),
      );
      setSidebarWidth(next);
    };

    const onMouseUp = () => {
      setIsResizing(false);
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      try {
        localStorage.setItem(SIDEBAR_WIDTH_KEY, String(Math.round(widthRef.current)));
      } catch {
        // ignore storage errors
      }
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("mouseup", onMouseUp);
    };

    window.addEventListener("mousemove", onMouseMove);
    window.addEventListener("mouseup", onMouseUp);
  }, []);

  const resetSidebarWidth = useCallback(() => {
    setSidebarWidth(DEFAULT_SIDEBAR_WIDTH);
    try {
      localStorage.setItem(SIDEBAR_WIDTH_KEY, String(DEFAULT_SIDEBAR_WIDTH));
    } catch {
      // ignore storage errors
    }
  }, []);

  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [scope, setScope] = useState<SearchScope>("all");
  const [searching, setSearching] = useState(false);
  const [searchResult, setSearchResult] = useState<SearchResponse | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [pendingFriendsCount, setPendingFriendsCount] = useState(0);

  const loadFriendSummary = useCallback(async () => {
    try {
      const res = await api.get<FriendSummary>("/friends/summary");
      setPendingFriendsCount(res.data.pending_incoming_count);
    } catch {
      // ignore background poll errors
    }
  }, []);

  useEffect(() => {
    void loadFriendSummary();
    const onFocus = () => void loadFriendSummary();
    const onUpdated = () => void loadFriendSummary();
    const timer = window.setInterval(() => void loadFriendSummary(), 30000);
    window.addEventListener("focus", onFocus);
    window.addEventListener("meow:friends-updated", onUpdated);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", onFocus);
      window.removeEventListener("meow:friends-updated", onUpdated);
    };
  }, [loadFriendSummary]);

  const toggleSidebar = useCallback(() => {
    setSidebarOpen((prev) => !prev);
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const runSearch = useCallback(async (q: string, sc: SearchScope) => {
    const trimmed = q.trim();
    if (!trimmed) {
      setSearchResult(null);
      setSearchError(null);
      return;
    }
    setSearching(true);
    setSearchError(null);
    try {
      const res = await api.post<SearchResponse>("/search", {
        query: trimmed,
        scope: sc,
        limit: 25,
      });
      setSearchResult(res.data);
    } catch (err) {
      setSearchError(getApiError(err, t("shell.searchFailed")));
    } finally {
      setSearching(false);
    }
  }, [t]);

  useEffect(() => {
    if (!searchOpen) return;
    const timer = setTimeout(() => {
      void runSearch(query, scope);
    }, 260);
    return () => clearTimeout(timer);
  }, [query, scope, searchOpen, runSearch]);

  const handleSelectHit = (hit: SearchHit) => {
    setSearchOpen(false);
    if (hit.resource_type === "note") {
      navigate(`/notes?id=${hit.id}`);
    } else if (hit.resource_type === "todo") {
      navigate(`/todos?id=${hit.id}`);
    } else if (hit.resource_type === "task") {
      const projParam = hit.project_id ? `&project=${hit.project_id}` : "";
      navigate(`/tasks?id=${hit.id}${projParam}`);
    } else if (hit.resource_type === "knowledge") {
      navigate(`/knowledge/${hit.id}?passage=${hit.passage_index ?? 0}`);
    } else {
      const tierParam = hit.tier ? `&tier=${hit.tier}` : "";
      navigate(`/memories?highlight=${hit.id}${tierParam}`);
    }
  };

  const auroraTheme = AURORA_THEMES.find((theme) => matchPath(`/${theme}/*`, location.pathname));
  const isMobileRoot = MOBILE_NAV_ITEMS.some(({ to }) => matchPath(to, location.pathname));
  const isFriendsActive = location.pathname.startsWith("/friends");
  const isTrashActive = location.pathname.startsWith("/trash");
  const ThemeTriggerIcon = theme === "system" ? Monitor : theme === "dark" ? Moon : Sun;

  return (
    <ShellSidebarContext.Provider
      value={{
        sidebarOpen,
        setSidebarOpen,
        toggleSidebar,
        sidebarSlotEl,
        setMobileDockHiddenById,
      }}
    >
      <LiquidAurora theme={auroraTheme} />
      <div className="relative z-10 flex h-[100dvh] w-full flex-col overflow-hidden bg-transparent text-foreground md:flex-row md:p-2.5">
        {/* Mobile Compact Top Header (hidden on Desktop where Unified Left Sidebar takes over) */}
        <header className={`${isMobileRoot ? "flex" : "hidden"} h-12 shrink-0 items-center justify-between border-b border-border/70 bg-card/75 px-3.5 backdrop-blur-xl md:hidden`}>
          <button
            type="button"
            onClick={() => navigate("/notes")}
            className="flex items-center gap-2 text-left"
          >
            <MeowLogo size={26} />
            <span className="text-sm font-bold tracking-tight">Meow Memo</span>
          </button>

          <div className="flex items-center gap-1">
            <SimpleTooltip content={t("shell.globalSearch")}>
              <Button
                variant="ghost"
                size="icon-sm"
                className="rounded-xl text-muted-foreground"
                onClick={() => setSearchOpen(true)}
              >
                <Search className="size-4" />
              </Button>
            </SimpleTooltip>
            <DropdownMenu>
              <SimpleTooltip content={t("language.switchTooltip")}>
                <DropdownMenuTrigger className="flex size-8 items-center justify-center rounded-xl text-muted-foreground outline-none transition-colors hover:bg-foreground/[0.055] hover:text-foreground">
                  <Globe className="size-4" />
                </DropdownMenuTrigger>
              </SimpleTooltip>
              <DropdownMenuContent align="end" className="w-36">
                {LANGUAGE_OPTIONS.map(({ value, labelKey }) => (
                  <DropdownMenuItem key={value} onClick={() => setLanguage(value)}>
                    <span className="flex-1">{t(labelKey)}</span>
                    {language === value && <Check className="size-3.5 text-primary" />}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
            <DropdownMenu>
              <SimpleTooltip content={t("theme.switchTooltip")}>
                <DropdownMenuTrigger className="flex size-8 items-center justify-center rounded-xl text-muted-foreground outline-none transition-colors hover:bg-foreground/[0.055] hover:text-foreground">
                  <ThemeTriggerIcon className="size-4" />
                </DropdownMenuTrigger>
              </SimpleTooltip>
              <DropdownMenuContent align="end" className="w-36">
                {THEME_OPTIONS.map(({ value, labelKey, icon: Icon }) => (
                  <DropdownMenuItem key={value} onClick={() => setTheme(value)}>
                    <Icon className="size-3.5" />
                    <span className="flex-1">{t(labelKey)}</span>
                    {theme === value && <Check className="size-3.5 text-primary" />}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </header>

        {/* Desktop Unified Floating Left Sidebar (Arc / Amie Style — NO Top Navbar!) */}
        <motion.aside
          initial={false}
          animate={{
            width: sidebarOpen ? sidebarWidth : 0,
            x: sidebarOpen ? 0 : -18,
            opacity: sidebarOpen ? 1 : 0,
          }}
          transition={isResizing ? { duration: 0 } : SPRING_GENTLE}
          className={`hidden shrink-0 flex-col md:flex ${
            sidebarOpen ? "gap-3 px-1 pt-1 pb-0.5" : "pointer-events-none overflow-hidden"
          }`}
        >
          {/* Brand + Global Search + Language & Theme Switch */}
          <div className="flex items-center justify-between gap-1 px-1 py-0.5">
            <div className="flex min-w-0 items-center gap-1.5">
              <SimpleTooltip content={t("shell.collapseSidebar")} side="right">
                <button
                  type="button"
                  onClick={toggleSidebar}
                  className="group/logo relative flex size-7.5 shrink-0 items-center justify-center rounded-xl text-muted-foreground transition-colors hover:bg-foreground/[0.06] hover:text-foreground"
                >
                  <MeowLogo
                    size={25}
                    className="transition-all duration-150 group-hover/logo:scale-90 group-hover/logo:opacity-0"
                  />
                  <PanelLeftClose className="absolute size-4 scale-90 opacity-0 transition-all duration-150 group-hover/logo:scale-100 group-hover/logo:opacity-100" />
                </button>
              </SimpleTooltip>
              {sidebarWidth >= COMPACT_BRAND_WIDTH && (
                <button
                  type="button"
                  onClick={() => navigate("/notes")}
                  className="truncate whitespace-nowrap text-left text-[14.5px] font-bold tracking-tight transition-opacity hover:opacity-80"
                >
                  Meow Memo
                </button>
              )}
            </div>

            <div className="flex shrink-0 items-center gap-0.5">
              <SimpleTooltip content={t("shell.globalSearchShortcut")} side="bottom">
                <motion.button
                  type="button"
                  whileHover={{ scale: 1.08 }}
                  whileTap={{ scale: 0.9 }}
                  transition={SPRING_BOUNCY}
                  onClick={() => setSearchOpen(true)}
                  className="flex size-7.5 items-center justify-center rounded-xl text-muted-foreground transition-colors hover:bg-foreground/[0.055] hover:text-foreground"
                >
                  <Search className="size-3.75" />
                </motion.button>
              </SimpleTooltip>
              <DropdownMenu>
                <SimpleTooltip content={t("language.switchTooltip")} side="bottom">
                  <DropdownMenuTrigger className="flex size-7.5 items-center justify-center rounded-xl text-muted-foreground outline-none transition-colors hover:bg-foreground/[0.055] hover:text-foreground">
                    <Globe className="size-3.75" />
                  </DropdownMenuTrigger>
                </SimpleTooltip>
                <DropdownMenuContent align="end" className="w-36">
                  {LANGUAGE_OPTIONS.map(({ value, labelKey }) => (
                    <DropdownMenuItem key={value} onClick={() => setLanguage(value)}>
                      <span className="flex-1">{t(labelKey)}</span>
                      {language === value && <Check className="size-3.5 text-primary" />}
                    </DropdownMenuItem>
                  ))}
                </DropdownMenuContent>
              </DropdownMenu>
              <DropdownMenu>
                <SimpleTooltip content={t("theme.switchTooltip")} side="bottom">
                  <DropdownMenuTrigger className="flex size-7.5 items-center justify-center rounded-xl text-muted-foreground outline-none transition-colors hover:bg-foreground/[0.055] hover:text-foreground">
                    <AnimatePresence mode="wait" initial={false}>
                      <motion.span
                        key={theme}
                        initial={{ rotate: -60, opacity: 0, scale: 0.6 }}
                        animate={{ rotate: 0, opacity: 1, scale: 1 }}
                        exit={{ rotate: 60, opacity: 0, scale: 0.6 }}
                        transition={SPRING_SNAPPY}
                        className="flex items-center justify-center"
                      >
                        <ThemeTriggerIcon className="size-3.75" />
                      </motion.span>
                    </AnimatePresence>
                  </DropdownMenuTrigger>
                </SimpleTooltip>
                <DropdownMenuContent align="end" className="w-36">
                  {THEME_OPTIONS.map(({ value, labelKey, icon: Icon }) => (
                    <DropdownMenuItem key={value} onClick={() => setTheme(value)}>
                      <Icon className="size-3.5" />
                      <span className="flex-1">{t(labelKey)}</span>
                      {theme === value && <Check className="size-3.5 text-primary" />}
                    </DropdownMenuItem>
                  ))}
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
          </div>

          {/* Dynamic Contextual Middle Slot (Portaled by current page: Tree / Filters / Settings Nav) */}
          <div ref={setSidebarSlotEl} className="flex min-h-0 flex-1 flex-col overflow-hidden" />

          {/* Clean Sidebar Footer: User Dropdown (with Settings) + ArchiveRestore Trash Icon */}
          <div className="flex items-center justify-between gap-1 border-t border-border/60 px-1 pt-2 pb-0.5">
            <DropdownMenu>
              <DropdownMenuTrigger className="flex min-w-0 flex-1 items-center gap-2 rounded-xl px-1.5 py-1 text-left transition-colors outline-none hover:bg-foreground/[0.05]">
                <CatAvatar preset={user?.avatar} className="size-7" />
                <TruncatedText
                  text={displayName}
                  side="top"
                  className="min-w-0 flex-1 text-[13px] font-medium text-foreground"
                />
                <ChevronsUpDown className="size-3.5 shrink-0 text-muted-foreground/75" />
              </DropdownMenuTrigger>
              <DropdownMenuContent
                align="start"
                side="top"
                sideOffset={8}
                className="w-70 rounded-2xl bg-popover! p-1.5"
              >
                <div className="rounded-xl bg-linear-to-br from-primary/10 to-accent/40 p-3">
                  {user && <AccountMenuSummary user={user} />}
                </div>
                <DropdownMenuSeparator className="mx-2 my-1.5" />
                <DropdownMenuItem
                  className="h-9 cursor-pointer gap-2.5 rounded-lg px-3 text-[13px]"
                  onClick={() => navigate("/settings")}
                >
                  <Settings className="size-4 text-muted-foreground" />
                  {t("nav.settings")}
                </DropdownMenuItem>
                <DropdownMenuItem
                  variant="destructive"
                  className="h-9 cursor-pointer gap-2.5 rounded-lg px-3 text-[13px]"
                  onClick={() => {
                    logout();
                    navigate("/auth");
                  }}
                >
                  <LogOut className="size-4" />
                  {t("shell.logout")}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>

            <div className="flex shrink-0 items-center gap-0.5">
              <SimpleTooltip content={t("nav.friends")} side="top">
                <motion.button
                  type="button"
                  aria-label={t("nav.friends")}
                  whileHover={{ scale: 1.08 }}
                  whileTap={{ scale: 0.9 }}
                  transition={SPRING_BOUNCY}
                  onClick={() => navigate("/friends")}
                  className={`relative flex size-8 shrink-0 items-center justify-center rounded-xl transition-colors ${
                    isFriendsActive
                      ? "bg-accent text-accent-foreground"
                      : "text-muted-foreground hover:bg-foreground/[0.055] hover:text-foreground"
                  }`}
                >
                  <Users className="size-4" strokeWidth={1.9} />
                  {pendingFriendsCount > 0 && (
                    <span className="absolute top-1 right-1 flex min-w-3.5 items-center justify-center rounded-full bg-destructive px-1 text-[9px] leading-3.5 font-semibold text-white">
                      {pendingFriendsCount > 9 ? "9+" : pendingFriendsCount}
                    </span>
                  )}
                </motion.button>
              </SimpleTooltip>

              <SimpleTooltip content={t("nav.trash")} side="top">
                <motion.button
                  type="button"
                  aria-label={t("nav.trash")}
                  whileHover={{ scale: 1.08 }}
                  whileTap={{ scale: 0.9 }}
                  transition={SPRING_BOUNCY}
                  onClick={() => navigate("/trash")}
                  className={`flex size-8 shrink-0 items-center justify-center rounded-xl transition-colors ${
                    isTrashActive
                      ? "bg-accent text-accent-foreground"
                      : "text-muted-foreground hover:bg-foreground/[0.055] hover:text-foreground"
                  }`}
                >
                  <ArchiveRestore className="size-4" strokeWidth={1.9} />
                </motion.button>
              </SimpleTooltip>
            </div>
          </div>
        </motion.aside>

        {/* Desktop Drag-to-Resize Handle */}
        {sidebarOpen && (
          <SimpleTooltip content={t("shell.resizeSidebarTooltip")} side="right">
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label={t("shell.resizeSidebarTooltip")}
              onMouseDown={startResize}
              onDoubleClick={resetSidebarWidth}
              className="group/resizer hidden w-2.5 shrink-0 cursor-col-resize items-center justify-center select-none md:flex"
            >
              <div
                className={`w-[3px] rounded-full transition-all duration-150 ${
                  isResizing
                    ? "h-24 bg-primary"
                    : "h-10 bg-transparent group-hover/resizer:h-16 group-hover/resizer:bg-primary/45"
                }`}
              />
            </div>
          </SimpleTooltip>
        )}

        {/* Right Workspace Column: Desktop Floating Module Switcher + Main Liquid Glass Sheet */}
        <div className="flex min-h-0 min-w-0 flex-1 flex-col md:gap-2">
          {/* Desktop Top Primary Module Switcher (Notes / Todos / Tasks / Memories) */}
          <div className="hidden h-9 shrink-0 items-center justify-center md:flex">
            <nav
              aria-label={t("nav.bottomNavLabel")}
              className="glass-pill inline-flex items-center gap-1 rounded-[14px] p-1"
            >
              {(
                [
                  { to: "/notes", label: t("nav.notes"), icon: FileText },
                  { to: "/todos", label: t("nav.todos"), icon: CheckSquare },
                  { to: "/tasks", label: t("nav.tasks"), icon: Kanban },
                  { to: "/knowledge", label: t("nav.knowledge"), icon: Library },
                  { to: "/memories", label: t("nav.memories"), icon: Brain },
                ] as const
              ).map(({ to, label, icon: Icon }) => (
                <NavLink
                  key={to}
                  to={to}
                  className={({ isActive }) =>
                    `relative inline-flex h-7.5 items-center justify-center gap-1.5 rounded-[10px] px-3.5 text-xs font-medium whitespace-nowrap transition-colors ${
                      isActive
                        ? "font-semibold text-foreground"
                        : "text-muted-foreground hover:text-foreground"
                    }`
                  }
                >
                  {({ isActive }) => (
                    <>
                      {isActive && (
                        <motion.span
                          layoutId="desktop-nav-pill"
                          transition={SPRING_SNAPPY}
                          className="glass-active-row absolute inset-0 rounded-[10px]"
                        />
                      )}
                      <Icon className="relative z-10 size-3.5 shrink-0" />
                      <span className="relative z-10">{label}</span>
                    </>
                  )}
                </NavLink>
              ))}
            </nav>
          </div>

          {/* Main Floating Liquid Glass Workspace Sheet */}
          <main className="glass-sheet flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden md:rounded-[22px]">
            <motion.div
              // Keep list filters mounted while navigating to memory/todo/task sub-editors.
              key={
                matchPath("/memories/*", location.pathname)
                  ? "/memories"
                  : matchPath("/knowledge/*", location.pathname)
                    ? "/knowledge"
                  : matchPath("/todos/*", location.pathname)
                    ? "/todos"
                    : matchPath("/tasks/*", location.pathname)
                      ? "/tasks"
                      : location.pathname
              }
              initial={{ opacity: 0, y: 16, scale: 0.988 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              transition={SPRING_GENTLE}
              className="flex min-h-0 flex-1 flex-col overflow-hidden"
            >
              <Outlet />
            </motion.div>
          </main>
        </div>

        {/* Mobile Floating Liquid Glass Bottom Dock (shown only on top-level views) */}
        <AnimatePresence>
          {isMobileRoot && !mobileDockHidden && (
            <motion.div
              key="mobile-floating-dock"
              initial={{ y: 28, opacity: 0, scale: 0.94 }}
              animate={{ y: 0, opacity: 1, scale: 1 }}
              exit={{ y: 28, opacity: 0, scale: 0.94 }}
              transition={SPRING_SNAPPY}
              className="pointer-events-none fixed inset-x-0 bottom-0 z-40 flex justify-center px-4 pb-[calc(env(safe-area-inset-bottom)+12px)] md:hidden"
            >
              <nav
                aria-label={t("nav.bottomNavLabel")}
                className="glass-dock pointer-events-auto relative grid w-full max-w-[404px] grid-cols-6 items-center gap-0.5 rounded-[28px] p-1.5"
              >
                {/* Subtle top liquid specular sheen */}
                <span
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-x-5 top-0 h-px bg-gradient-to-r from-transparent via-white/80 to-transparent dark:via-white/30"
                />
                {MOBILE_NAV_ITEMS.map(({ to, labelKey, icon: Icon }) => (
                  <NavLink
                    key={to}
                    to={to}
                    className={({ isActive }) =>
                      `relative flex h-12.5 flex-col items-center justify-center rounded-[22px] text-[10.5px] font-medium transition-colors ${
                        isActive
                          ? "font-semibold text-primary"
                          : "text-foreground/65 hover:text-foreground"
                      }`
                    }
                  >
                    {({ isActive }) => (
                      <>
                        {isActive && (
                          <motion.span
                            layoutId="mobile-floating-dock-pill"
                            transition={SPRING_BOUNCY}
                            className="glass-dock-pill pointer-events-none absolute inset-0 rounded-[22px]"
                          />
                        )}
                        <motion.span
                          whileTap={{ scale: 0.88 }}
                          animate={{ scale: isActive ? 1.04 : 1, y: isActive ? -0.5 : 0 }}
                          transition={SPRING_SNAPPY}
                          className="relative z-10 flex flex-col items-center justify-center gap-0.5"
                        >
                          <span className="relative grid size-6 place-items-center">
                            {to === "/me" && user?.avatar ? (
                              <CatAvatar preset={user.avatar} className="size-6" />
                            ) : (
                              <Icon className="size-5" strokeWidth={isActive ? 2.2 : 1.9} />
                            )}
                            {to === "/me" && pendingFriendsCount > 0 && (
                              <span className="absolute -top-0.5 -right-0.5 size-2 rounded-full bg-destructive ring-2 ring-background" />
                            )}
                          </span>
                          <span className="leading-none">{t(labelKey)}</span>
                        </motion.span>
                      </>
                    )}
                  </NavLink>
                ))}
              </nav>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Global Spotlight Search Modal (⌘K) */}
        <Dialog open={searchOpen} onOpenChange={setSearchOpen}>
          <DialogContent className="gap-0 rounded-2xl p-0 sm:max-w-2xl">
            <div className="shrink-0 border-b border-border/70 p-4 pb-3">
              <DialogHeader>
                <DialogTitle className="flex items-center gap-2 text-base">
                  <Search className="size-4 text-primary" />
                  {t("shell.globalSearch")}
                  {searchResult && (
                    <Badge
                      variant={searchResult.search_mode === "hybrid" ? "default" : "secondary"}
                      className="mr-6 ml-auto rounded-full font-normal"
                    >
                      {searchResult.search_mode === "hybrid" ? (
                        <span className="flex items-center gap-1">
                          <Sparkles className="size-3" /> {t("shell.searchHybrid")}
                        </span>
                      ) : (
                        t("shell.searchKeyword")
                      )}
                    </Badge>
                  )}
                </DialogTitle>
                <DialogDescription className="text-xs">{t("shell.searchDesc")}</DialogDescription>
              </DialogHeader>

              <div className="mt-3 flex flex-col gap-2 sm:flex-row">
                <Input
                  autoFocus
                  placeholder={t("shell.searchPlaceholder")}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  className="h-9 rounded-xl bg-secondary"
                />
                <div className="flex shrink-0 rounded-xl bg-muted/70 p-0.5">
                  {(
                    [
                      { id: "all", label: t("common.all") },
                      { id: "notes", label: t("nav.notes") },
                      { id: "todos", label: t("nav.todos") },
                      { id: "tasks", label: t("nav.tasks") },
                      { id: "knowledge", label: t("nav.knowledge") },
                      { id: "memories", label: t("nav.memories") },
                    ] as const
                  ).map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setScope(item.id)}
                      className={`flex-auto rounded-lg px-0.5 py-1 text-xs font-medium transition-all sm:flex-none sm:px-2.5 ${
                        scope === item.id
                          ? "bg-card text-foreground shadow-2xs"
                          : "text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            <div className="max-h-[60dvh] min-h-0 flex-auto overflow-y-auto overscroll-contain p-2">
              {searching && (
                <div className="p-10 text-center text-xs text-muted-foreground">
                  {t("shell.searching")}
                </div>
              )}
              {!searching && searchError && (
                <div className="p-10 text-center text-xs text-destructive">{searchError}</div>
              )}
              {!searching && !searchError && !query.trim() && (
                <div className="flex flex-col items-center py-10 text-center">
                  <MeowEmptyCat variant="search" size={56} className="mb-2 opacity-90" />
                  <p className="text-xs text-muted-foreground">{t("shell.searchEmptyPrompt")}</p>
                </div>
              )}
              {!searching && !searchError && searchResult && searchResult.hits.length === 0 && (
                <div className="flex flex-col items-center py-10 text-center">
                  <MeowEmptyCat variant="sleeping" size={56} className="mb-2 opacity-90" />
                  <p className="text-xs text-muted-foreground">
                    {t("shell.searchNoResults", { query: searchResult.query })}
                  </p>
                </div>
              )}
              {!searching && searchResult && searchResult.hits.length > 0 && (
                <div className="space-y-1">
                  {searchResult.hits.map((hit, idx) => (
                    <motion.button
                      key={`${hit.resource_type}-${hit.id}`}
                      type="button"
                      initial={{ opacity: 0, y: 4 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ duration: 0.16, delay: Math.min(idx * 0.025, 0.2) }}
                      onClick={() => handleSelectHit(hit)}
                      className="flex w-full flex-col gap-1.5 rounded-xl p-3 text-left transition-colors hover:bg-secondary"
                    >
                      <div className="flex items-center gap-2">
                        <span
                          className={`shrink-0 rounded-full px-2 py-0.5 text-[10.5px] font-semibold ${
                            hit.resource_type === "note"
                              ? "bg-accent text-accent-foreground"
                              : hit.resource_type === "todo"
                                ? "bg-indigo-500/12 text-indigo-700 dark:text-indigo-300"
                                : hit.resource_type === "task"
                                  ? "bg-teal-500/12 text-teal-700 dark:text-teal-300"
                                  : hit.resource_type === "knowledge"
                                  ? "bg-rose-500/12 text-rose-700 dark:text-rose-300"
                                  : hit.tier === "long"
                                    ? "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300"
                                    : hit.tier === "mid"
                                      ? "bg-sky-500/12 text-sky-700 dark:text-sky-300"
                                      : "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                          }`}
                        >
                          {hit.resource_type === "note"
                            ? t("shell.hitNote")
                            : hit.resource_type === "todo"
                              ? t("shell.hitTodo")
                              : hit.resource_type === "task"
                                ? hit.issue_key
                                  ? `${t("shell.hitTask")} · ${hit.issue_key}`
                                  : t("shell.hitTask")
                                : hit.resource_type === "knowledge"
                                ? `${t("shell.hitKnowledge")} · ${hit.base_name}`
                                : hit.tier === "long"
                                  ? t("shell.hitMemoryLong")
                                  : hit.tier === "mid"
                                    ? t("shell.hitMemoryMid")
                                    : t("shell.hitMemoryShort")}
                        </span>
                        <span className="truncate text-sm font-medium">{hit.title}</span>
                        {hit.is_shared_with_me && (
                          <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-primary/10 px-2 py-0.5 text-[10px] font-medium text-primary">
                            <Users className="size-2.5" />
                            {hit.owner_name
                              ? t("collab.sharedByShort", { name: hit.owner_name })
                              : t("collab.sharedBadge")}
                          </span>
                        )}
                        <span className="ml-auto shrink-0 font-mono text-[11px] text-muted-foreground">
                          {Math.round(hit.score * 100)}%
                        </span>
                      </div>
                      {hit.snippet && (
                        <p className="line-clamp-2 text-xs text-muted-foreground">{hit.snippet}</p>
                      )}
                      {hit.tags.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {hit.tags.map((t) => (
                            <span
                              key={t}
                              className="rounded-md bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground"
                            >
                              #{t}
                            </span>
                          ))}
                        </div>
                      )}
                    </motion.button>
                  ))}
                </div>
              )}
            </div>
          </DialogContent>
        </Dialog>
      </div>
    </ShellSidebarContext.Provider>
  );
}
