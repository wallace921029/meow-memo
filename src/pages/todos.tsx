import { useDebouncedSearch } from "@/hooks/use-debounced-search";
import { useAbortableLoad } from "@/hooks/use-abortable-load";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useNavigate, useOutlet, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { AnimatePresence, motion } from "motion/react";
import {
  Bot,
  Calendar,
  CalendarClock,
  CalendarRange,
  Check,
  CheckCircle2,
  ChevronDown,
  FileText,
  Flag,
  Inbox,
  ListChecks,
  ListTodo,
  MoreHorizontal,
  PanelLeft,
  Pencil,
  Plus,
  Search,
  Trash2,
  Users,
  X,
} from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { SPRING_GENTLE, SPRING_SNAPPY } from "@/lib/motion";
import type {
  FriendItem,
  TodoItem,
  TodoList,
  TodoPage,
  TaskPage,
  TodoPriority,
  TodoSmartView,
  TodoSubtask,
  TodoViewCounts,
} from "@/types/api";
import { CollaboratorsDialog } from "@/components/collaboration/collaborators-dialog";
import { CatAvatar } from "@/components/ui/cat-avatar";
import { SidebarExpandLogoButton, SidebarPortal } from "@/components/layout/app-shell";
import { TodoEditor } from "@/components/todos/todo-editor";
import { getListDotClass, getListDotStyle, isCustomHexColor, PRIORITY_META, resolveListHex, TODO_LIST_COLORS } from "@/components/todos/todo-meta";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { MeowEmptyCat } from "@/components/ui/meow-logo";
import {
  Pagination,
  PaginationContent,
  PaginationEllipsis,
  PaginationItem,
  PaginationLink,
  PaginationNext,
  PaginationPrevious,
} from "@/components/ui/pagination";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { Spinner } from "@/components/ui/spinner";
import { Switch } from "@/components/ui/switch";
import { toast } from "@/components/ui/toast";
import { TruncatedText } from "@/components/ui/truncated-tooltip";
import { useIsMobile } from "@/hooks/use-mobile";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import {
  ResponsiveModal,
  ResponsiveModalBody,
  ResponsiveModalFooter,
  ResponsiveModalHeader,
  ResponsiveModalTitle,
} from "@/components/ui/responsive-modal";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { requiredText } from "@/lib/validation";

const PAGE_SIZE = 20;

function getPaginationPages(current: number, totalPages: number): Array<number | "ellipsis"> {
  if (totalPages <= 7) {
    return Array.from({ length: totalPages }, (_, i) => i + 1);
  }
  const pages: Array<number | "ellipsis"> = [1];
  const start = Math.max(2, current - 1);
  const end = Math.min(totalPages - 1, current + 1);
  if (start > 2) pages.push("ellipsis");
  for (let p = start; p <= end; p++) pages.push(p);
  if (end < totalPages - 1) pages.push("ellipsis");
  pages.push(totalPages);
  return pages;
}

const listSchema = z.object({ name: requiredText(120) });
const quickSchema = z.object({ title: requiredText(255) });

export default function TodosPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedTodoId = searchParams.get("id");

  const isMobile = useIsMobile();
  const editorPage = useOutlet();
  const showingList = !editorPage;

  // Navigation filters
  const [activeView, setActiveView] = useState<TodoSmartView>("all");
  const [selectedListId, setSelectedListId] = useState<string | null>(null);
  const [priorityFilter, setPriorityFilter] = useState<"all" | TodoPriority>("all");
  const [showCompletedInList, setShowCompletedInList] = useState(false);
  const [searchQuery, setSearchQuery, debouncedQuery] = useDebouncedSearch();

  // Data
  const [lists, setLists] = useState<TodoList[]>([]);
  const [todos, setTodos] = useState<TodoItem[]>([]);
  const [counts, setCounts] = useState<TodoViewCounts>({
    inbox: 0,
    today: 0,
    upcoming: 0,
    all: 0,
    completed: 0,
  });
  const [planPage, setPlanPage] = useState<TaskPage | null>(null);
  const [planTotal, setPlanTotal] = useState(0);
  const [planCursor, setPlanCursor] = useState({filter:"",offset:0});
  const isToday = !selectedListId && activeView === "today";
  const [total, setTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadMoreError, setLoadMoreError] = useState(false);
  const [expandedTodoIds, setExpandedTodoIds] = useState<Set<string>>(() => new Set());

  // Quick-add state
  const [quickTitle, setQuickTitle] = useState("");
  const [quickPriority, setQuickPriority] = useState<TodoPriority>("medium");
  const [quickDue, setQuickDue] = useState<string>("");
  const [quickAdding, setQuickAdding] = useState(false);

  // Mobile directory drawer & inline search toggle
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const [mobileSearchOpen, setMobileSearchOpen] = useState(false);

  // Desktop Todo Editor Dialog
  const [editorDialog, setEditorDialog] = useState<{ todo?: TodoItem } | null>(null);

  // List Create/Edit & Delete Dialogs
  const [listDialogOpen, setListDialogOpen] = useState(false);
  const [editingList, setEditingList] = useState<TodoList | null>(null);
  const [listNameInput, setListNameInput] = useState("");
  const listForm = useValidation(listSchema, { name: listNameInput });
  const quickForm = useValidation(quickSchema, { title: quickTitle });
  const [listColorInput, setListColorInput] = useState<string>("violet");
  const [listFriends, setListFriends] = useState<FriendItem[]>([]);
  const [selectedCollabFriendIds, setSelectedCollabFriendIds] = useState<string[]>([]);
  const [collabListTarget, setCollabListTarget] = useState<TodoList | null>(null);
  const [deleteListTarget, setDeleteListTarget] = useState<TodoList | null>(null);

  const filterKey = `${activeView}|${selectedListId || ""}|${priorityFilter}|${showCompletedInList}|${debouncedQuery}|${isMobile ? "m" : "d"}`;
  const [pageState, setPageState] = useState({ key: filterKey, page: 1 });
  const page = pageState.key === filterKey ? pageState.page : 1;
  const setPage = useCallback(
    (nextPage: number) => setPageState({ key: filterKey, page: nextPage }),
    [filterKey],
  );

  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const sentinelRef = useRef<HTMLDivElement | null>(null);
  const requestSeqRef = useRef(0);
  const nextOffsetRef = useRef(0);
  const loadedCountRef = useRef(0);
  const handledRequestedIdRef = useRef<string | null>(null);

  const planOffset = planCursor.filter === filterKey ? planCursor.offset : 0;
  const todayStr = dayjs().format("YYYY-MM-DD");
  const tomorrowStr = dayjs().add(1, "day").format("YYYY-MM-DD");

  useEffect(() => {
    loadedCountRef.current = todos.length;
  }, [todos.length]);

  const loadLists = useCallback(async (signal?: AbortSignal) => {
    try {
      const res = await api.get<TodoList[]>("/todo-lists", { signal });
      setLists(res.data);
    } catch {
      // ignore background list count failure
    }
  }, []);

  const buildQueryParams = useCallback(
    (offset: number, limit: number) => {
      const params: Record<string, string | number | boolean> = {
        limit,
        offset,
        today: dayjs().format("YYYY-MM-DD"),
      };
      if (selectedListId) {
        params.list_id = selectedListId;
        if (showCompletedInList) params.include_completed = true;
      } else {
        params.view = activeView;
      }
      if (priorityFilter !== "all") params.priority = priorityFilter;
      if (debouncedQuery) params.q = debouncedQuery;
      return params;
    },
    [activeView, debouncedQuery, priorityFilter, selectedListId, showCompletedInList],
  );

  useEffect(() => {
    if (!showingList) return;
    const controller = new AbortController();
    const refresh = async () => {
      const params = {today_only: true, today: dayjs().format("YYYY-MM-DD")};
      const filter = isToday && (debouncedQuery || priorityFilter !== "all");
      try {
        const result = await api.get<TaskPage>("/tasks", {
          signal: controller.signal,
          params: {...params, limit: isToday ? 10 : 1, offset: planOffset, q: isToday ? debouncedQuery : undefined,
            priority: isToday && priorityFilter !== "all" ? priorityFilter : undefined},
        });
        if (planOffset && result.data.total <= planOffset) {
          setPlanCursor({filter:filterKey,offset:0});
          return;
        }
        if (!filter) setPlanTotal(result.data.total);
        setPlanPage(isToday ? result.data : null);
      } catch (err) {
        if (!controller.signal.aborted && isToday) {
          toast.add({title: getApiError(err, t("tasks.loadFailed")), type: "error"});
        }
      }
    };
    void refresh();
    const timer = window.setInterval(refresh, 20000);
    window.addEventListener("focus", refresh);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      window.removeEventListener("focus", refresh);
    };
  }, [showingList, isToday, debouncedQuery, priorityFilter, planOffset, filterKey, t]);

  const fetchTodosPage = useCallback(
    async ({
      offset,
      limit = PAGE_SIZE,
      append = false,
      signal,
    }: {
      offset: number;
      limit?: number;
      append?: boolean;
      signal?: AbortSignal;
    }) => {
      const seq = ++requestSeqRef.current;
      if (append) {
        setLoadingMore(true);
        setLoadMoreError(false);
      } else {
        // Reloading what is shown already happens in the background.
        if (signal) setLoading(true);
        setLoadMoreError(false);
      }
      try {
        const res = await api.get<TodoPage>("/todos", {
          signal,
          params: buildQueryParams(offset, limit),
        });
        if (signal?.aborted || seq !== requestSeqRef.current) return;
        const data = res.data;
        setTotal(data.total);
        setHasMore(data.has_more);
        setCounts(data.counts);
        nextOffsetRef.current = data.offset + data.items.length;

        if (append) {
          setTodos((prev) => {
            const seen = new Set(prev.map((item) => item.id));
            return [...prev, ...data.items.filter((item) => !seen.has(item.id))];
          });
        } else {
          setTodos(data.items);
          if (!isMobile && offset > 0 && data.items.length === 0 && data.total > 0) {
            setPage(Math.max(1, Math.ceil(data.total / PAGE_SIZE)));
          }
        }
      } catch (err) {
        if (signal?.aborted || seq !== requestSeqRef.current) return;
        if (append) setLoadMoreError(true);
        toast.add({ title: getApiError(err, t("todos.loadFailed")), type: "error" });
      } finally {
        if (!signal?.aborted && seq === requestSeqRef.current) {
          if (append) setLoadingMore(false);
          else setLoading(false);
        }
      }
    },
    [buildQueryParams, isMobile, setPage, t],
  );

  const reloadCurrentView = useCallback(async () => {
    const req = isMobile
      ? fetchTodosPage({
          offset: 0,
          limit: Math.min(100, Math.max(PAGE_SIZE, loadedCountRef.current)),
          append: false,
        })
      : fetchTodosPage({ offset: (page - 1) * PAGE_SIZE, limit: PAGE_SIZE, append: false });
    await Promise.all([req, loadLists()]);
  }, [fetchTodosPage, isMobile, loadLists, page]);

  useAbortableLoad(loadLists, showingList);
  const loadPage = useCallback((signal: AbortSignal) => {
    return fetchTodosPage({ offset: isMobile ? 0 : (page - 1) * PAGE_SIZE, signal });
  }, [fetchTodosPage, isMobile, page]);
  useAbortableLoad(loadPage, showingList);

  useEffect(() => {
    if (!showingList) return;
    const onFocus = () => void reloadCurrentView();
    const timer = window.setInterval(() => void reloadCurrentView(), 20000);
    window.addEventListener("focus", onFocus);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", onFocus);
    };
  }, [reloadCurrentView, showingList]);

  // Open specific todo when navigated from Global Search (/todos?id=...)
  useEffect(() => {
    if (!requestedTodoId || handledRequestedIdRef.current === requestedTodoId) return;
    handledRequestedIdRef.current = requestedTodoId;
    if (isMobile) {
      void navigate(`/todos/${requestedTodoId}/edit`, { state: { from: "/todos" } });
      return;
    }
    void api
      .get<TodoItem>(`/todos/${requestedTodoId}`)
      .then(({ data }) => {
        setEditorDialog({ todo: data });
        setSearchParams({}, { replace: true });
      })
      .catch(() => {
        // ignore missing todo
      });
  }, [isMobile, navigate, requestedTodoId, setSearchParams]);

  const loadMore = useCallback(() => {
    if (!isMobile || !hasMore || loading || loadingMore) return;
    void fetchTodosPage({ offset: nextOffsetRef.current, limit: PAGE_SIZE, append: true });
  }, [fetchTodosPage, hasMore, isMobile, loading, loadingMore]);

  useEffect(() => {
    if (!isMobile || !showingList || !hasMore || loading || loadingMore || loadMoreError) return;
    const root = scrollContainerRef.current;
    const sentinel = sentinelRef.current;
    if (!sentinel) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) loadMore();
      },
      { root, rootMargin: "240px" },
    );
    observer.observe(sentinel);
    return () => observer.disconnect();
  }, [hasMore, isMobile, loadMore, loadMoreError, loading, loadingMore, showingList]);

  const listMap = useMemo(() => new Map(lists.map((l) => [l.id, l])), [lists]);
  const ownLists = useMemo(
    () => lists.filter((l) => !l.is_shared_with_me && (l.collaborator_count ?? 0) === 0),
    [lists],
  );
  const sharedLists = useMemo(
    () => lists.filter((l) => l.is_shared_with_me || (l.collaborator_count ?? 0) > 0),
    [lists],
  );

  function openTodoEditor(todo?: TodoItem) {
    if (isMobile) {
      if (todo) {
        void navigate(`/todos/${todo.id}/edit`, { state: { from: "/todos" } });
      } else {
        const q = new URLSearchParams();
        if (selectedListId) q.set("list_id", selectedListId);
        const suffix = q.toString() ? `?${q.toString()}` : "";
        void navigate(`/todos/new${suffix}`, { state: { from: "/todos" } });
      }
    } else {
      setEditorDialog({ todo });
    }
  }

  async function handleQuickAdd(e: FormEvent) {
    e.preventDefault();
    const trimmed = quickTitle.trim();
    if (quickAdding || !quickForm.validate()) return;
    setQuickAdding(true);
    try {
      const effectiveDue = quickDue || (!selectedListId && activeView === "today" ? todayStr : null);
      await api.post("/todos", {
        title: trimmed,
        priority: quickPriority,
        due_date: effectiveDue || null,
        list_id: selectedListId,
      });
      setQuickTitle("");
      setQuickDue("");
      setQuickPriority("medium");
      toast.add({ title: t("todos.createdToast"), type: "success" });
      await reloadCurrentView();
    } catch (err) {
      toast.add({ title: getApiError(err, t("todos.createFailed")), type: "error" });
    } finally {
      setQuickAdding(false);
    }
  }

  async function handleToggleComplete(item: TodoItem) {
    const nextDone = !item.is_completed;
    try {
      await api.patch(`/todos/${item.id}`, { is_completed: nextDone });
      toast.add({
        title: nextDone
          ? t("todos.completedToast", { title: item.title })
          : t("todos.reopenedToast", { title: item.title }),
        type: nextDone ? "success" : "info",
      });
      await reloadCurrentView();
    } catch (err) {
      toast.add({ title: getApiError(err, t("todos.saveFailed")), type: "error" });
    }
  }

  async function handleToggleInlineSubtask(item: TodoItem, sub: TodoSubtask) {
    const nextDone = !sub.is_completed;
    setTodos((prev) =>
      prev.map((todo) =>
        todo.id === item.id
          ? {
              ...todo,
              subtasks: todo.subtasks.map((s) =>
                s.id === sub.id ? { ...s, is_completed: nextDone } : s,
              ),
            }
          : todo,
      ),
    );
    try {
      await api.patch(`/todos/${item.id}/subtasks/${sub.id}`, { is_completed: nextDone });
    } catch (err) {
      await reloadCurrentView();
      toast.add({ title: getApiError(err, t("todos.subtaskOpFailed")), type: "error" });
    }
  }

  async function handleDeleteTodo(item: TodoItem) {
    try {
      await api.delete(`/todos/${item.id}`);
      toast.add({ title: t("todos.deletedToast"), type: "info" });
      await reloadCurrentView();
    } catch (err) {
      toast.add({ title: getApiError(err, t("todos.deleteFailed")), type: "error" });
    }
  }

  function openCreateList() {
    setEditingList(null);
    setListNameInput("");
    setListColorInput("violet");
    setSelectedCollabFriendIds([]);
    listForm.reset();
    setListDialogOpen(true);
    api
      .get<FriendItem[]>("/friends")
      .then((res) => setListFriends(res.data))
      .catch(() => setListFriends([]));
  }

  function openEditList(lst: TodoList) {
    setEditingList(lst);
    setListNameInput(lst.name);
    setListColorInput(lst.color || "violet");
    setSelectedCollabFriendIds([]);
    listForm.reset();
    setListDialogOpen(true);
  }

  async function handleSaveList() {
    if (!listForm.validate()) return;
    const name = listNameInput.trim();
    try {
      if (editingList) {
        await api.patch(`/todo-lists/${editingList.id}`, { name, color: listColorInput });
        toast.add({ title: t("todos.listUpdatedToast", { name }), type: "success" });
      } else {
        const res = await api.post<TodoList>("/todo-lists", {
          name,
          color: listColorInput,
          collaborator_ids: selectedCollabFriendIds,
        });
        setSelectedListId(res.data.id);
        toast.add({ title: t("todos.listCreatedToast", { name }), type: "success" });
      }
      setListDialogOpen(false);
      await loadLists();
    } catch (err) {
      toast.add({ title: getApiError(err, t("todos.listOpFailed")), type: "error" });
    }
  }

  async function handleDeleteList(lst: TodoList) {
    try {
      await api.delete(`/todo-lists/${lst.id}`);
      if (selectedListId === lst.id) {
        setSelectedListId(null);
        setActiveView("all");
      }
      toast.add({ title: t("todos.listDeletedToast", { name: lst.name }), type: "info" });
      await reloadCurrentView();
    } catch (err) {
      toast.add({ title: getApiError(err, t("todos.listOpFailed")), type: "error" });
    }
  }

  const toggleSubtasksExpanded = (todoId: string) => {
    setExpandedTodoIds((prev) => {
      const next = new Set(prev);
      if (next.has(todoId)) next.delete(todoId);
      else next.add(todoId);
      return next;
    });
  };

  if (editorPage) return editorPage;

  const smartViews = [
    {
      id: "today" as const,
      label: t("todos.viewToday"),
      icon: CalendarClock,
      iconClass: "text-amber-500",
      count: counts.today + planTotal,
    },
    {
      id: "upcoming" as const,
      label: t("todos.viewUpcoming"),
      icon: CalendarRange,
      iconClass: "text-sky-500",
      count: counts.upcoming,
    },
    {
      id: "inbox" as const,
      label: t("todos.viewInbox"),
      icon: Inbox,
      iconClass: "text-violet-500",
      count: counts.inbox,
    },
    {
      id: "all" as const,
      label: t("todos.viewAll"),
      icon: ListTodo,
      iconClass: "text-primary",
      count: counts.all,
    },
    {
      id: "completed" as const,
      label: t("todos.viewCompleted"),
      icon: CheckCircle2,
      iconClass: "text-emerald-500",
      count: counts.completed,
    },
  ] as const;

  const activeListObj = selectedListId ? listMap.get(selectedListId) || null : null;
  const activeSmartViewObj = smartViews.find((v) => v.id === activeView) || smartViews[3];
  const activeHeaderTitle = activeListObj ? activeListObj.name : activeSmartViewObj.label;

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const paginationPages = getPaginationPages(page, totalPages);

  const goToPage = (nextPage: number) => {
    const clamped = Math.min(totalPages, Math.max(1, nextPage));
    if (clamped === page) return;
    setPage(clamped);
    scrollContainerRef.current?.scrollTo({ top: 0, behavior: "smooth" });
  };

  const formatDueLabel = (item: TodoItem) => {
    if (!item.due_date) return null;
    if (item.is_overdue) return `${t("todos.dueOverdue")} · ${dayjs(item.due_date).format("MM-DD")}`;
    if (item.due_date === todayStr) return t("todos.dueToday");
    if (item.due_date === tomorrowStr) return t("todos.dueTomorrow");
    return dayjs(item.due_date).format("MM-DD");
  };

  const priorityShortLabel = (p: TodoPriority) =>
    p === "high"
      ? t("todos.priorityShortHigh")
      : p === "low"
        ? t("todos.priorityShortLow")
        : t("todos.priorityShortMedium");

  const priorityFilterLabel =
    priorityFilter === "all"
      ? t("todos.priorityAll")
      : priorityFilter === "high"
        ? t("todos.priorityHigh")
        : priorityFilter === "medium"
          ? t("todos.priorityMedium")
          : t("todos.priorityLow");

  return (
    <div className="relative flex h-full flex-col overflow-hidden bg-transparent">
      {/* Desktop Unified Sidebar Controls */}
      <SidebarPortal>
        <motion.div layoutScroll className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto pr-0.5">
          {/* Search + New Todo */}
          <div className="flex items-center gap-1.5">
            <div className="glass-pill flex h-8.5 min-w-0 flex-1 items-center gap-2 rounded-[11px] px-2.5 transition-colors focus-within:border-primary/60">
              <Search className="size-3.5 shrink-0 text-muted-foreground/75" />
              <input
                placeholder={t("todos.filterPlaceholder")}
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="min-w-0 flex-1 bg-transparent text-xs text-foreground outline-none placeholder:text-muted-foreground/70"
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery("")}
                  className="shrink-0 text-muted-foreground hover:text-foreground"
                >
                  <X className="size-3.5" />
                </button>
              )}
            </div>
            <SimpleTooltip content={t("todos.newTodo")} side="bottom">
              <Button
                size="icon-sm"
                className="size-8.5 shrink-0 rounded-[11px]"
                onClick={() => openTodoEditor()}
              >
                <Plus className="size-4" />
              </Button>
            </SimpleTooltip>
          </div>

          {/* Smart Views */}
          <div className="space-y-0.5">
            <div className="px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
              {t("todos.smartSection")}
            </div>
            {smartViews.map((item) => {
              const active = !selectedListId && activeView === item.id;
              const Icon = item.icon;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    setSelectedListId(null);
                    setActiveView(item.id);
                  }}
                  className={`relative flex h-8.5 w-full items-center gap-2.5 rounded-[11px] border border-transparent px-2.5 text-[13px] transition-colors ${
                    active
                      ? "font-semibold text-foreground"
                      : "text-muted-foreground hover:bg-foreground/[0.045] hover:text-foreground"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="todos-nav-pill"
                      transition={SPRING_SNAPPY}
                      className="glass-active-row pointer-events-none absolute inset-0 rounded-[11px]"
                    />
                  )}
                  <span className="relative z-10 flex size-4 shrink-0 items-center justify-center">
                    <Icon
                      className={`size-3.5 ${item.iconClass} ${active ? "opacity-100" : "opacity-80"}`}
                    />
                  </span>
                  <span className="relative z-10 min-w-0 flex-1 truncate text-left">
                    {item.label}
                  </span>
                  {item.count > 0 && (
                    <span className="relative z-10 shrink-0 text-[11px] text-muted-foreground tabular-nums">
                      {item.count}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          {/* Custom Lists */}
          <div className="space-y-0.5">
            <div className="flex items-center justify-between px-2.5 pb-1">
              <span className="text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                {t("todos.listsSection")}
              </span>
              <SimpleTooltip content={t("todos.newList")} side="right">
                <button
                  type="button"
                  onClick={openCreateList}
                  className="flex size-5 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-foreground/[0.06] hover:text-foreground"
                >
                  <Plus className="size-3.5" />
                </button>
              </SimpleTooltip>
            </div>

            {ownLists.length === 0 ? (
              <div className="px-2.5 py-2 text-[11.5px] text-muted-foreground/70">
                {t("todos.listEmptyHint")}
              </div>
            ) : (
              ownLists.map((lst) => {
                const active = selectedListId === lst.id;
                return (
                  <div
                    key={lst.id}
                    className={`group relative flex h-8.5 w-full items-center gap-2 rounded-[11px] border border-transparent px-2.5 text-[13px] transition-colors ${
                      active
                        ? "font-semibold text-foreground"
                        : "text-muted-foreground hover:bg-foreground/[0.045] hover:text-foreground"
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="todos-nav-pill"
                        transition={SPRING_SNAPPY}
                        className="glass-active-row pointer-events-none absolute inset-0 rounded-[11px]"
                      />
                    )}
                    <button
                      type="button"
                      onClick={() => setSelectedListId(lst.id)}
                      className="relative z-10 flex min-w-0 flex-1 items-center gap-2.5 text-left"
                    >
                      <span className="flex size-4 shrink-0 items-center justify-center">
                        <span
                          className={`size-2 rounded-full ${getListDotClass(lst.color)}`}
                          style={getListDotStyle(lst.color)}
                        />
                      </span>
                      <TruncatedText text={lst.name} side="right" className="min-w-0 flex-1" />
                    </button>

                    <div className="relative z-10 flex h-6 w-8 shrink-0 items-center justify-end">
                      <span className="text-[11px] text-muted-foreground/75 tabular-nums transition-opacity group-hover:opacity-0 group-focus-within:opacity-0 group-has-[[data-popup-open]]:opacity-0">
                        {lst.pending_count}
                      </span>
                      <DropdownMenu>
                        <DropdownMenuTrigger
                          aria-label={t("todos.cardActions")}
                          className="absolute inset-0 flex items-center justify-end text-muted-foreground opacity-0 outline-none transition-opacity hover:text-foreground group-hover:opacity-100 group-focus-within:opacity-100 group-has-[[data-popup-open]]:opacity-100"
                        >
                          <MoreHorizontal className="size-3.5" />
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end" className="w-40">
                          <DropdownMenuItem onClick={() => openEditList(lst)}>
                            <Pencil className="size-3.5" />
                            {t("todos.editList")}
                          </DropdownMenuItem>
                          <DropdownMenuItem onClick={() => setCollabListTarget(lst)}>
                            <Users className="size-3.5" />
                            {t("collab.manageMembersBtn")}
                          </DropdownMenuItem>
                          <DropdownMenuSeparator />
                          <DropdownMenuItem
                            variant="destructive"
                            onClick={() => setDeleteListTarget(lst)}
                          >
                            <Trash2 className="size-3.5" />
                            {t("todos.deleteList")}
                          </DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </div>
                  </div>
                );
              })
            )}
          </div>

          {/* Shared with Me Lists */}
          {sharedLists.length > 0 && (
            <div className="space-y-0.5 border-t border-border/50 pt-3">
              <div className="flex items-center gap-1.5 px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                <Users className="size-3 text-primary/80" />
                <span>{t("collab.sharedWithMeSection")}</span>
              </div>
              {sharedLists.map((lst) => {
                const active = selectedListId === lst.id;
                return (
                  <div
                    key={lst.id}
                    className={`group relative flex h-8.5 w-full items-center gap-2 rounded-[11px] border border-transparent px-2.5 text-[13px] transition-colors ${
                      active
                        ? "font-semibold text-foreground"
                        : "text-muted-foreground hover:bg-foreground/[0.045] hover:text-foreground"
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="todos-nav-pill"
                        transition={SPRING_SNAPPY}
                        className="glass-active-row pointer-events-none absolute inset-0 rounded-[11px]"
                      />
                    )}
                    <button
                      type="button"
                      onClick={() => setSelectedListId(lst.id)}
                      className="relative z-10 flex min-w-0 flex-1 items-center gap-2.5 text-left"
                    >
                      <span className="flex size-4 shrink-0 items-center justify-center">
                        <span
                          className={`size-2 rounded-full ${getListDotClass(lst.color)}`}
                          style={getListDotStyle(lst.color)}
                        />
                      </span>
                      <TruncatedText
                        text={
                          lst.is_shared_with_me && lst.owner
                            ? `${lst.name} · ${lst.owner.display_name}`
                            : lst.name
                        }
                        side="right"
                        className="min-w-0 flex-1"
                      />
                    </button>

                    <div className="relative z-10 flex h-6 w-8 shrink-0 items-center justify-end">
                      <span className="text-[11px] text-muted-foreground/75 tabular-nums transition-opacity group-hover:opacity-0 group-focus-within:opacity-0 group-has-[[data-popup-open]]:opacity-0">
                        {lst.pending_count}
                      </span>
                      <DropdownMenu>
                        <DropdownMenuTrigger
                          aria-label={t("todos.cardActions")}
                          className="absolute inset-0 flex items-center justify-end text-muted-foreground opacity-0 outline-none transition-opacity hover:text-foreground group-hover:opacity-100 group-focus-within:opacity-100 group-has-[[data-popup-open]]:opacity-100"
                        >
                          <MoreHorizontal className="size-3.5" />
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end" className="w-40">
                          {lst.my_role === "owner" && (
                            <DropdownMenuItem onClick={() => openEditList(lst)}>
                              <Pencil className="size-3.5" />
                              {t("todos.editList")}
                            </DropdownMenuItem>
                          )}
                          <DropdownMenuItem onClick={() => setCollabListTarget(lst)}>
                            <Users className="size-3.5" />
                            {t("collab.manageMembersBtn")}
                          </DropdownMenuItem>
                          {lst.my_role === "owner" && (
                            <>
                              <DropdownMenuSeparator />
                              <DropdownMenuItem
                                variant="destructive"
                                onClick={() => setDeleteListTarget(lst)}
                              >
                                <Trash2 className="size-3.5" />
                                {t("todos.deleteList")}
                              </DropdownMenuItem>
                            </>
                          )}
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </motion.div>
      </SidebarPortal>

      {/* Main Sheet Header */}
      <div className="flex h-12.5 shrink-0 items-center justify-between gap-2 border-b border-border/60 px-3 sm:px-5">
        {/* Mobile: Tappable Drawer Trigger + Active View/List Title */}
        <div className="flex min-w-0 items-center gap-1.5 md:hidden">
          <button
            type="button"
            aria-label={t("todos.openDrawer")}
            onClick={() => setMobileDrawerOpen(true)}
            className="-ml-1 flex min-w-0 items-center gap-2 rounded-xl px-2 py-1.5 text-left transition-colors active:bg-foreground/[0.06]"
          >
            <PanelLeft className="size-4 shrink-0 text-muted-foreground" />
            {activeListObj && (
              <span
                className={`size-2 shrink-0 rounded-full ${getListDotClass(activeListObj.color)}`}
                style={getListDotStyle(activeListObj.color)}
              />
            )}
            <span className="truncate text-[15px] font-bold tracking-tight">
              {activeHeaderTitle}
            </span>
            <span className="shrink-0 rounded-full bg-secondary px-1.5 py-0.5 text-[11px] font-medium text-muted-foreground tabular-nums">
              {total + (isToday ? planPage?.total ?? 0 : 0)}
            </span>
          </button>

          {priorityFilter !== "all" && (
            <button
              type="button"
              onClick={() => setPriorityFilter("all")}
              className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[10.5px] font-semibold ${PRIORITY_META[priorityFilter].badgeClass}`}
            >
              <Flag className={`size-2.5 ${PRIORITY_META[priorityFilter].iconClass}`} />
              <span>{priorityShortLabel(priorityFilter)}</span>
              <X className="size-2.5 opacity-75" />
            </button>
          )}
        </div>

        {/* Desktop: Expand Sidebar Logo + Active View/List Title */}
        <div className="hidden min-w-0 items-center gap-2 md:flex">
          <SidebarExpandLogoButton />
          {activeListObj && (
            <span
              className={`size-2.5 shrink-0 rounded-full ${getListDotClass(activeListObj.color)}`}
              style={getListDotStyle(activeListObj.color)}
            />
          )}
          <h1 className="truncate text-sm font-bold tracking-tight">{activeHeaderTitle}</h1>
          <span className="shrink-0 rounded-full bg-secondary px-2 py-0.5 text-[11px] text-muted-foreground tabular-nums">
            {t("todos.countBadge", { count: total + (isToday ? planPage?.total ?? 0 : 0) })}
          </span>
        </div>

        <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
          {/* Mobile collapsible search toggle */}
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label={t("todos.toggleSearch")}
            onClick={() => {
              setMobileSearchOpen((prev) => {
                if (prev) setSearchQuery("");
                return !prev;
              });
            }}
            className={`size-8 rounded-xl md:hidden ${
              mobileSearchOpen || searchQuery
                ? "bg-accent text-accent-foreground"
                : "text-muted-foreground"
            }`}
          >
            <Search className="size-4" />
          </Button>

          {selectedListId && (
            <label className="hidden cursor-pointer items-center gap-1.5 text-xs text-muted-foreground md:inline-flex">
              <Switch checked={showCompletedInList} onCheckedChange={setShowCompletedInList} />
              <span>{t("todos.showCompletedInList")}</span>
            </label>
          )}

          <Select
            value={priorityFilter}
            onValueChange={(val) => setPriorityFilter((val || "all") as "all" | TodoPriority)}
          >
            <SelectTrigger className="hidden h-8 w-36 rounded-[10px] bg-secondary/80 text-xs md:inline-flex">
              <SelectValue>
                <span className="inline-flex items-center gap-1.5">
                  <Flag
                    className={`size-3 shrink-0 ${
                      priorityFilter === "all"
                        ? "text-muted-foreground"
                        : PRIORITY_META[priorityFilter].iconClass
                    }`}
                  />
                  <span>{priorityFilterLabel}</span>
                </span>
              </SelectValue>
            </SelectTrigger>
            <SelectContent align="end">
              <SelectItem value="all">
                <span className="inline-flex items-center gap-2">
                  <Flag className="size-3.5 text-muted-foreground" />
                  <span>{t("todos.priorityAll")}</span>
                </span>
              </SelectItem>
              <SelectItem value="high">
                <span className="inline-flex items-center gap-2">
                  <Flag className={`size-3.5 ${PRIORITY_META.high.iconClass}`} />
                  <span>{t("todos.priorityHigh")}</span>
                </span>
              </SelectItem>
              <SelectItem value="medium">
                <span className="inline-flex items-center gap-2">
                  <Flag className={`size-3.5 ${PRIORITY_META.medium.iconClass}`} />
                  <span>{t("todos.priorityMedium")}</span>
                </span>
              </SelectItem>
              <SelectItem value="low">
                <span className="inline-flex items-center gap-2">
                  <Flag className={`size-3.5 ${PRIORITY_META.low.iconClass}`} />
                  <span>{t("todos.priorityLow")}</span>
                </span>
              </SelectItem>
            </SelectContent>
          </Select>

          {activeListObj && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-8 shrink-0 rounded-[10px] px-2.5 text-xs"
              onClick={() => setCollabListTarget(activeListObj)}
            >
              <Users className="size-3.5 text-primary" />
              <span className="hidden sm:inline">{t("collab.membersShort")}</span>
              {(activeListObj.collaborator_count ?? 0) > 0 && (
                <span className="rounded-full bg-primary/12 px-1.5 text-[10.5px] font-semibold text-primary tabular-nums">
                  {(activeListObj.collaborator_count ?? 0) + 1}
                </span>
              )}
            </Button>
          )}

          {activeListObj?.my_role !== "viewer" && (
            <Button
              size="sm"
              aria-label={t("todos.newTodo")}
              className="size-8 shrink-0 rounded-[10px] p-0 text-xs md:w-auto md:px-3"
              onClick={() => openTodoEditor()}
            >
              <Plus className="size-4 md:size-3.5" />
              <span className="hidden md:inline">{t("todos.newTodo")}</span>
            </Button>
          )}
        </div>
      </div>

      {/* Mobile Collapsible Search Bar (hidden by default to maximize task list space) */}
      <AnimatePresence initial={false}>
        {(mobileSearchOpen || searchQuery) && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={SPRING_GENTLE}
            className="shrink-0 overflow-hidden border-b border-border/60 bg-secondary/45 md:hidden"
          >
            <div className="relative px-3.5 py-2">
              <Search className="pointer-events-none absolute top-4.5 left-6.5 size-3.5 text-muted-foreground" />
              <Input
                autoFocus
                placeholder={t("todos.filterPlaceholder")}
                className="h-8.5 rounded-xl bg-card pr-8 pl-8.5 text-xs"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery("")}
                  className="absolute top-4 right-5.5 rounded-md p-0.5 text-muted-foreground hover:text-foreground"
                >
                  <X className="size-3.5" />
                </button>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Main Scroll Canvas */}
      <div
        ref={scrollContainerRef}
        className="flex-1 overflow-y-auto px-3.5 py-3.5 pb-24 sm:px-7 sm:py-6 md:pb-8"
      >
        <div className="mx-auto max-w-4xl space-y-3 md:space-y-4">
          {/* Quick-Add Bar (shown in all active editable views) */}
          {(selectedListId || activeView !== "completed") && activeListObj?.my_role !== "viewer" && (
            <form
              noValidate
              onSubmit={handleQuickAdd}
              className="glass-card flex flex-wrap items-center gap-2 rounded-2xl p-2 pl-3.5 transition-colors focus-within:border-primary/50 has-aria-invalid:border-destructive"
            >
              <Plus className="size-4 shrink-0 text-primary/80" />
              <input
                value={quickTitle}
                onChange={(e) => setQuickTitle(e.target.value)}
                placeholder={t("todos.quickAddPlaceholder")}
                className="min-w-0 flex-1 bg-transparent py-1.5 text-sm text-foreground outline-none placeholder:text-muted-foreground/70"
                {...quickForm.field("title")}
              />
              <div className="flex shrink-0 items-center gap-1">
                <SimpleTooltip content={t("todos.dueToday")}>
                  <button
                    type="button"
                    onClick={() => setQuickDue((prev) => (prev === todayStr ? "" : todayStr))}
                    className={`inline-flex h-7 items-center gap-1 rounded-lg px-2 text-[11px] font-medium transition-colors ${
                      quickDue === todayStr
                        ? "bg-accent text-primary"
                        : "text-muted-foreground hover:bg-foreground/[0.05] hover:text-foreground"
                    }`}
                  >
                    <Calendar className="size-3" />
                    <span className="hidden sm:inline">{t("todos.dueToday")}</span>
                  </button>
                </SimpleTooltip>

                <SimpleTooltip content={t("todos.priorityLabel")}>
                  <button
                    type="button"
                    onClick={() =>
                      setQuickPriority((prev) =>
                        prev === "medium" ? "high" : prev === "high" ? "low" : "medium",
                      )
                    }
                    className={`inline-flex h-7 items-center gap-1 rounded-lg px-2 text-[11px] font-semibold transition-colors ${PRIORITY_META[quickPriority].badgeClass}`}
                  >
                    <Flag className={`size-3 ${PRIORITY_META[quickPriority].iconClass}`} />
                    <span>{priorityShortLabel(quickPriority)}</span>
                  </button>
                </SimpleTooltip>

                <Button
                  type="submit"
                  size="xs"
                  disabled={quickAdding}
                  className="h-7 rounded-lg px-2.5 text-xs"
                >
                  {t("todos.quickAddButton")}
                </Button>
              </div>
              <FieldError {...quickForm.error("title")} className="w-full pb-1 text-xs" />
            </form>
          )}

          {isToday && planPage && planPage.total > 0 && (
            <section className="mb-4 space-y-1 rounded-2xl border border-border/60 bg-card/50 p-3">
              <h3 className="px-2 py-1 text-xs font-medium text-muted-foreground">{t("tasks.todayTasks")} · {planPage.total}</h3>
              {planPage.items.map(task => (
                <button key={task.id} onClick={() => navigate(`/tasks?id=${task.id}`)}
                  className="flex w-full items-center gap-2 rounded-xl px-2 py-2 text-left hover:bg-secondary">
                  <ListChecks className="size-4 shrink-0 text-primary" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm">{task.title}</span>
                    <span className="block truncate text-xs text-muted-foreground">{task.project_name} · {task.column_name}</span>
                  </span>
                  <span className={task.is_overdue ? "text-xs text-rose-500" : "text-xs text-muted-foreground"}>{task.due_date}</span>
                </button>
              ))}
              {planOffset > 0 && <button className="px-2 py-1 text-xs text-primary" onClick={() => setPlanCursor({filter:filterKey,offset:planOffset-10})}>{t("tasks.previous")}</button>}
              {planPage.has_more && <button className="px-2 py-1 text-xs text-primary" onClick={() => setPlanCursor({filter:filterKey,offset:planOffset+10})}>{t("tasks.nextPage")}</button>}
            </section>
          )}
          {/* List Body */}
          {loading ? (
            <div className="py-20 text-center text-xs text-muted-foreground">
              {t("todos.loadingList")}
            </div>
          ) : todos.length === 0 && isToday && (!planPage || planPage.total > 0) ? null : todos.length === 0 ? (
            <div className="mx-auto mt-8 flex max-w-sm flex-col items-center rounded-3xl border border-dashed border-border bg-secondary/40 px-6 py-14 text-center">
              <MeowEmptyCat variant="writing" size={68} className="mb-3" />
              <div className="text-sm font-semibold">{t("todos.emptyTitle")}</div>
              <p className="mt-1.5 text-xs leading-5 text-muted-foreground">
                {!selectedListId && activeView === "today"
                  ? t("todos.emptyTodayDesc")
                  : !selectedListId && activeView === "completed"
                    ? t("todos.emptyCompletedDesc")
                    : t("todos.emptyDefaultDesc")}
              </p>
              {(selectedListId || activeView !== "completed") && (
                <Button size="sm" className="mt-5 rounded-xl px-4" onClick={() => openTodoEditor()}>
                  <Plus className="size-3.5" />
                  {t("todos.createFirst")}
                </Button>
              )}
            </div>
          ) : (
            <div className="space-y-2">
              <AnimatePresence mode="popLayout">
                {todos.map((item, idx) => {
                  const listObj = item.list_id ? listMap.get(item.list_id) : null;
                  const dueLabel = formatDueLabel(item);
                  const subTotal = item.subtasks.length;
                  const subDone = item.subtasks.filter((s) => s.is_completed).length;
                  const isSubExpanded = expandedTodoIds.has(item.id);
                  const visibleTags = item.tags.slice(0, 3);
                  const extraTags = item.tags.slice(3);

                  return (
                    <motion.article
                      key={item.id}
                      layout
                      initial={{ opacity: 0, y: 10 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0, scale: 0.97, y: -4 }}
                      transition={{
                        ...SPRING_GENTLE,
                        delay: Math.min((idx % PAGE_SIZE) * 0.02, 0.12),
                      }}
                      className={`glass-card group rounded-2xl px-3.5 py-2.5 transition-colors hover:border-primary/40 md:px-4 md:py-3 ${
                        item.is_completed ? "opacity-75" : ""
                      }`}
                    >
                      <div className="flex items-start gap-3">
                        {/* Priority-ring circular checkbox */}
                        <button
                          type="button"
                          disabled={item.my_role === "viewer"}
                          aria-label={
                            item.is_completed ? t("todos.markIncomplete") : t("todos.markComplete")
                          }
                          onClick={() => {
                            if (item.my_role !== "viewer") void handleToggleComplete(item);
                          }}
                          className={`mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full border-2 transition-all ${
                            item.is_completed
                              ? "border-emerald-500 bg-emerald-500 text-white"
                              : PRIORITY_META[item.priority].ringClass
                          } ${item.my_role === "viewer" ? "cursor-not-allowed opacity-50" : ""}`}
                        >
                          {item.is_completed && <Check className="size-3" strokeWidth={2.8} />}
                        </button>

                        {/* Clickable content area */}
                        <div
                          className="min-w-0 flex-1 cursor-pointer"
                          onClick={() => openTodoEditor(item)}
                        >
                          <div className="flex items-center gap-2">
                            <span
                              className={`text-[14px] font-medium leading-snug ${
                                item.is_completed
                                  ? "text-muted-foreground line-through"
                                  : "text-foreground"
                              }`}
                            >
                              {item.title}
                            </span>

                            {item.source_type === "mcp" && (
                              <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-accent/80 px-2 py-0.5 text-[10px] font-medium text-accent-foreground">
                                <Bot className="size-2.5" />
                                {item.source_label || t("common.ai")}
                              </span>
                            )}
                          </div>

                          {item.description && (
                            <p className="mt-1 line-clamp-1 text-xs text-muted-foreground">
                              {item.description}
                            </p>
                          )}

                          {/* Compact metadata line */}
                          <div
                            className="mt-2 flex flex-wrap items-center gap-x-2.5 gap-y-1.5 text-[11px] text-muted-foreground"
                            onClick={(e) => e.stopPropagation()}
                          >
                            <span
                              className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 font-semibold ${PRIORITY_META[item.priority].badgeClass}`}
                            >
                              <Flag className={`size-2.5 ${PRIORITY_META[item.priority].iconClass}`} />
                              <span>{priorityShortLabel(item.priority)}</span>
                            </span>

                            {dueLabel && (
                                <span
                                  className={`inline-flex items-center gap-1 font-medium tabular-nums ${
                                    item.is_overdue
                                      ? "text-destructive"
                                      : item.due_date === todayStr
                                        ? "text-primary"
                                        : ""
                                  }`}
                                >
                                  <Calendar className="size-3" />
                                  {dueLabel}
                                </span>
                              )}

                              {listObj && !selectedListId && (
                                <button
                                  type="button"
                                  onClick={() => setSelectedListId(listObj.id)}
                                  className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-0.5 transition-colors hover:bg-foreground/[0.05] hover:text-foreground"
                                >
                                  <span
                                    className={`size-1.5 rounded-full ${getListDotClass(listObj.color)}`}
                                    style={getListDotStyle(listObj.color)}
                                  />
                                  <span>{listObj.name}</span>
                                  {item.is_shared_with_me && (
                                    <Users className="size-2.5 text-primary/80" />
                                  )}
                                </button>
                              )}

                              {item.assignee && (
                                <span className="inline-flex items-center gap-1 rounded-full bg-primary/8 px-1.5 py-0.5 text-[10.5px] font-medium text-foreground">
                                  <CatAvatar preset={item.assignee.avatar} className="size-3.5" />
                                  <span>{item.assignee.display_name}</span>
                                </span>
                              )}

                              {subTotal > 0 && (
                                <button
                                  type="button"
                                  onClick={() => toggleSubtasksExpanded(item.id)}
                                  className="inline-flex items-center gap-1 rounded-md bg-foreground/[0.045] px-1.5 py-0.5 font-medium text-foreground/80 transition-colors hover:bg-accent hover:text-primary"
                                >
                                  <ListChecks className="size-3" />
                                  <span className="tabular-nums">
                                    {t("todos.subtaskProgress", { done: subDone, total: subTotal })}
                                  </span>
                                  <ChevronDown
                                    className={`size-3 transition-transform ${
                                      isSubExpanded ? "rotate-180" : ""
                                    }`}
                                  />
                                </button>
                              )}

                              {visibleTags.map((tag) => (
                                <span
                                  key={tag}
                                  className="rounded-md bg-foreground/[0.045] px-1.5 py-0.5"
                                >
                                  #{tag}
                                </span>
                              ))}
                              {extraTags.length > 0 && (
                                <SimpleTooltip
                                  content={extraTags.map((tg) => `#${tg}`).join("  ")}
                                >
                                  <span className="rounded-md bg-foreground/[0.045] px-1.5 py-0.5 font-medium">
                                    +{extraTags.length}
                                  </span>
                                </SimpleTooltip>
                              )}

                              {item.linked_note_id && (
                                <button
                                  type="button"
                                  onClick={() => navigate(`/notes?id=${item.linked_note_id}`)}
                                  className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 font-medium text-primary/90 transition-colors hover:bg-accent hover:text-primary"
                                >
                                  <FileText className="size-3" />
                                  <span>{t("todos.linkedNote")}</span>
                                </button>
                              )}
                            </div>
                        </div>

                        {/* Actions menu */}
                        <div className="shrink-0">
                          <DropdownMenu>
                            <DropdownMenuTrigger
                              aria-label={t("todos.cardActions")}
                              className="flex size-7 items-center justify-center rounded-lg text-muted-foreground outline-none transition-opacity hover:bg-foreground/[0.06] hover:text-foreground md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100 group-has-[[data-popup-open]]:opacity-100"
                            >
                              <MoreHorizontal className="size-4" />
                            </DropdownMenuTrigger>
                            <DropdownMenuContent align="end" className="w-40">
                              <DropdownMenuItem onClick={() => openTodoEditor(item)}>
                                <Pencil className="size-3.5" />
                                {item.my_role === "viewer" ? t("notes.viewPreview") : t("common.edit")}
                              </DropdownMenuItem>
                              {item.my_role !== "viewer" && (
                                <>
                                  <DropdownMenuItem onClick={() => void handleToggleComplete(item)}>
                                    <CheckCircle2 className="size-3.5 text-emerald-500" />
                                    {item.is_completed
                                      ? t("todos.markIncomplete")
                                      : t("todos.markComplete")}
                                  </DropdownMenuItem>
                                  <DropdownMenuSeparator />
                                  <DropdownMenuItem
                                    variant="destructive"
                                    onClick={() => void handleDeleteTodo(item)}
                                  >
                                    <Trash2 className="size-3.5" />
                                    {t("notes.moveToTrash")}
                                  </DropdownMenuItem>
                                </>
                              )}
                            </DropdownMenuContent>
                          </DropdownMenu>
                        </div>
                      </div>

                      {/* Expandable inline subtasks */}
                      <AnimatePresence initial={false}>
                        {isSubExpanded && subTotal > 0 && (
                          <motion.div
                            initial={{ height: 0, opacity: 0 }}
                            animate={{ height: "auto", opacity: 1 }}
                            exit={{ height: 0, opacity: 0 }}
                            transition={SPRING_GENTLE}
                            className="overflow-hidden"
                          >
                            <div className="mt-2.5 ml-8 space-y-1.5 border-l border-border/70 pl-3 pt-1">
                              {item.subtasks.map((sub) => (
                                <label
                                  key={sub.id}
                                  className="flex cursor-pointer items-center gap-2 text-xs"
                                >
                                  <Checkbox
                                    checked={sub.is_completed}
                                    onCheckedChange={() => void handleToggleInlineSubtask(item, sub)}
                                  />
                                  <span
                                    className={
                                      sub.is_completed
                                        ? "text-muted-foreground line-through"
                                        : "text-foreground/90"
                                    }
                                  >
                                    {sub.title}
                                  </span>
                                </label>
                              ))}
                            </div>
                          </motion.div>
                        )}
                      </AnimatePresence>
                    </motion.article>
                  );
                })}
              </AnimatePresence>
            </div>
          )}

          {/* Desktop Pagination */}
          {!isMobile && !loading && totalPages > 1 && (
            <div className="mt-6 flex flex-col items-center justify-between gap-3 border-t border-border/50 pt-4 sm:flex-row">
              <span className="text-xs text-muted-foreground tabular-nums">
                {t("todos.paginationRange", {
                  start: (page - 1) * PAGE_SIZE + 1,
                  end: Math.min(page * PAGE_SIZE, total),
                  total,
                })}
              </span>
              <Pagination className="mx-0 w-auto">
                <PaginationContent>
                  <PaginationItem>
                    <PaginationPrevious
                      href={`#page-${Math.max(1, page - 1)}`}
                      text={t("todos.paginationPrev")}
                      aria-disabled={page <= 1}
                      tabIndex={page <= 1 ? -1 : undefined}
                      className={page <= 1 ? "pointer-events-none opacity-45" : undefined}
                      onClick={(e) => {
                        e.preventDefault();
                        goToPage(page - 1);
                      }}
                    />
                  </PaginationItem>
                  {paginationPages.map((p, idx) =>
                    p === "ellipsis" ? (
                      <PaginationItem key={`ellipsis-${idx}`}>
                        <PaginationEllipsis />
                      </PaginationItem>
                    ) : (
                      <PaginationItem key={p}>
                        <PaginationLink
                          href={`#page-${p}`}
                          isActive={p === page}
                          className="tabular-nums"
                          onClick={(e) => {
                            e.preventDefault();
                            goToPage(p);
                          }}
                        >
                          {p}
                        </PaginationLink>
                      </PaginationItem>
                    ),
                  )}
                  <PaginationItem>
                    <PaginationNext
                      href={`#page-${Math.min(totalPages, page + 1)}`}
                      text={t("todos.paginationNext")}
                      aria-disabled={page >= totalPages}
                      tabIndex={page >= totalPages ? -1 : undefined}
                      className={page >= totalPages ? "pointer-events-none opacity-45" : undefined}
                      onClick={(e) => {
                        e.preventDefault();
                        goToPage(page + 1);
                      }}
                    />
                  </PaginationItem>
                </PaginationContent>
              </Pagination>
            </div>
          )}

          {/* Mobile Infinite Scroll Sentinel */}
          {isMobile && !loading && todos.length > 0 && (
            <div ref={sentinelRef} className="mt-4 flex min-h-10 items-center justify-center">
              {loadingMore ? (
                <div className="inline-flex items-center gap-2 text-xs text-muted-foreground">
                  <Spinner className="size-3.5" />
                  <span>{t("todos.loadingMore")}</span>
                </div>
              ) : loadMoreError ? (
                <Button size="xs" variant="outline" className="rounded-lg" onClick={loadMore}>
                  {t("memories.retry")}
                </Button>
              ) : !hasMore && total > PAGE_SIZE ? (
                <span className="text-[11px] text-muted-foreground/75">
                  {t("todos.allLoaded", { total })}
                </span>
              ) : null}
            </div>
          )}
        </div>
      </div>

      {/* Mobile Slide-Out Directory Drawer */}
      <Sheet open={mobileDrawerOpen} onOpenChange={setMobileDrawerOpen}>
        <SheetContent
          side="left"
          className="glass-popover w-[82vw] max-w-[300px] gap-0 p-0 md:hidden"
        >
          <SheetHeader className="border-b border-border/60 px-4 py-3.5">
            <SheetTitle className="text-sm font-bold">{t("todos.drawerTitle")}</SheetTitle>
          </SheetHeader>

          <div className="flex-1 space-y-5 overflow-y-auto px-3 py-3.5 pb-[calc(1.5rem+env(safe-area-inset-bottom))]">
            {/* Smart Views */}
            <div className="space-y-0.5">
              <div className="px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                {t("todos.smartSection")}
              </div>
              {smartViews.map((item) => {
                const active = !selectedListId && activeView === item.id;
                const Icon = item.icon;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {
                      setSelectedListId(null);
                      setActiveView(item.id);
                      setMobileDrawerOpen(false);
                    }}
                    className={`flex h-10 w-full items-center gap-2.5 rounded-xl px-2.5 text-[13.5px] transition-colors ${
                      active
                        ? "glass-active-row font-semibold text-foreground"
                        : "text-muted-foreground active:bg-foreground/[0.05]"
                    }`}
                  >
                    <span className="flex size-4 shrink-0 items-center justify-center">
                      <Icon className={`size-4 ${item.iconClass}`} />
                    </span>
                    <span className="min-w-0 flex-1 truncate text-left">{item.label}</span>
                    {item.count > 0 && (
                      <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
                        {item.count}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>

            {/* Custom Lists */}
            <div className="space-y-0.5">
              <div className="flex items-center justify-between px-2.5 pb-1">
                <span className="text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                  {t("todos.listsSection")}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setMobileDrawerOpen(false);
                    openCreateList();
                  }}
                  className="inline-flex items-center gap-1 rounded-lg px-2 py-0.5 text-[11px] font-medium text-primary active:bg-accent"
                >
                  <Plus className="size-3.5" />
                  <span>{t("todos.newList")}</span>
                </button>
              </div>

              {ownLists.length === 0 ? (
                <div className="px-2.5 py-2 text-xs text-muted-foreground/75">
                  {t("todos.listEmptyHint")}
                </div>
              ) : (
                ownLists.map((lst) => {
                  const active = selectedListId === lst.id;
                  return (
                    <div
                      key={lst.id}
                      className={`flex h-10 w-full items-center gap-2 rounded-xl px-2.5 text-[13.5px] transition-colors ${
                        active
                          ? "glass-active-row font-semibold text-foreground"
                          : "text-muted-foreground"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedListId(lst.id);
                          setMobileDrawerOpen(false);
                        }}
                        className="flex min-w-0 flex-1 items-center gap-2.5 text-left"
                      >
                        <span className="flex size-4 shrink-0 items-center justify-center">
                          <span
                            className={`size-2.5 rounded-full ${getListDotClass(lst.color)}`}
                            style={getListDotStyle(lst.color)}
                          />
                        </span>
                        <span className="min-w-0 flex-1 truncate">{lst.name}</span>
                        {lst.pending_count > 0 && (
                          <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
                            {lst.pending_count}
                          </span>
                        )}
                      </button>

                      <DropdownMenu>
                        <DropdownMenuTrigger
                          aria-label={t("todos.cardActions")}
                          className="flex size-7 shrink-0 items-center justify-center rounded-lg text-muted-foreground outline-none active:bg-foreground/[0.06]"
                        >
                          <MoreHorizontal className="size-4" />
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end" className="w-40">
                          <DropdownMenuItem
                            onClick={() => {
                              setMobileDrawerOpen(false);
                              openEditList(lst);
                            }}
                          >
                            <Pencil className="size-3.5" />
                            {t("todos.editList")}
                          </DropdownMenuItem>
                          <DropdownMenuItem
                            onClick={() => {
                              setMobileDrawerOpen(false);
                              setCollabListTarget(lst);
                            }}
                          >
                            <Users className="size-3.5" />
                            {t("collab.manageMembersBtn")}
                          </DropdownMenuItem>
                          <DropdownMenuSeparator />
                          <DropdownMenuItem
                            variant="destructive"
                            onClick={() => {
                              setMobileDrawerOpen(false);
                              setDeleteListTarget(lst);
                            }}
                          >
                            <Trash2 className="size-3.5" />
                            {t("todos.deleteList")}
                          </DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </div>
                  );
                })
              )}
            </div>

            {sharedLists.length > 0 && (
              <div className="space-y-0.5 border-t border-border/60 pt-4">
                <div className="flex items-center gap-1.5 px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                  <Users className="size-3 text-primary/80" />
                  <span>{t("collab.sharedWithMeSection")}</span>
                </div>
                {sharedLists.map((lst) => {
                  const active = selectedListId === lst.id;
                  return (
                    <div
                      key={lst.id}
                      className={`flex h-10 w-full items-center gap-2 rounded-xl px-2.5 text-[13.5px] transition-colors ${
                        active
                          ? "glass-active-row font-semibold text-foreground"
                          : "text-muted-foreground"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedListId(lst.id);
                          setMobileDrawerOpen(false);
                        }}
                        className="flex min-w-0 flex-1 items-center gap-2.5 text-left"
                      >
                        <span className="flex size-4 shrink-0 items-center justify-center">
                          <span
                            className={`size-2.5 rounded-full ${getListDotClass(lst.color)}`}
                            style={getListDotStyle(lst.color)}
                          />
                        </span>
                        <span className="min-w-0 flex-1 truncate">{lst.name}</span>
                        {lst.pending_count > 0 && (
                          <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
                            {lst.pending_count}
                          </span>
                        )}
                      </button>
                      <DropdownMenu>
                        <DropdownMenuTrigger
                          aria-label={t("todos.cardActions")}
                          className="flex size-7 shrink-0 items-center justify-center rounded-lg text-muted-foreground outline-none active:bg-foreground/[0.06]"
                        >
                          <MoreHorizontal className="size-4" />
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end" className="w-40">
                          {lst.my_role === "owner" && (
                            <DropdownMenuItem
                              onClick={() => {
                                setMobileDrawerOpen(false);
                                openEditList(lst);
                              }}
                            >
                              <Pencil className="size-3.5" />
                              {t("todos.editList")}
                            </DropdownMenuItem>
                          )}
                          <DropdownMenuItem
                            onClick={() => {
                              setMobileDrawerOpen(false);
                              setCollabListTarget(lst);
                            }}
                          >
                            <Users className="size-3.5" />
                            {t("collab.manageMembersBtn")}
                          </DropdownMenuItem>
                          {lst.my_role === "owner" && (
                            <>
                              <DropdownMenuSeparator />
                              <DropdownMenuItem
                                variant="destructive"
                                onClick={() => {
                                  setMobileDrawerOpen(false);
                                  setDeleteListTarget(lst);
                                }}
                              >
                                <Trash2 className="size-3.5" />
                                {t("todos.deleteList")}
                              </DropdownMenuItem>
                            </>
                          )}
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </div>
                  );
                })}
              </div>
            )}

            {/* Priority Filter + Show Completed inside Drawer */}
            <div className="space-y-3 border-t border-border/60 pt-4">
              <div className="space-y-1.5 px-1">
                <div className="px-1.5 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                  {t("todos.priorityLabel")}
                </div>
                <div className="grid grid-cols-4 gap-1 rounded-xl bg-secondary p-1">
                  {(
                    [
                      { value: "all", label: t("common.all") },
                      { value: "high", label: t("todos.priorityShortHigh") },
                      { value: "medium", label: t("todos.priorityShortMedium") },
                      { value: "low", label: t("todos.priorityShortLow") },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setPriorityFilter(opt.value)}
                      className={`inline-flex items-center justify-center gap-1 rounded-lg py-1.5 text-xs font-medium transition-colors ${
                        priorityFilter === opt.value
                          ? "bg-card text-foreground shadow-2xs"
                          : "text-muted-foreground"
                      }`}
                    >
                      {opt.value !== "all" && (
                        <Flag className={`size-3 ${PRIORITY_META[opt.value].iconClass}`} />
                      )}
                      <span>{opt.label}</span>
                    </button>
                  ))}
                </div>
              </div>

              {selectedListId && (
                <label className="flex cursor-pointer items-center justify-between rounded-xl px-2.5 py-2 text-xs text-foreground">
                  <span>{t("todos.showCompletedInList")}</span>
                  <Switch checked={showCompletedInList} onCheckedChange={setShowCompletedInList} />
                </label>
              )}
            </div>
          </div>
        </SheetContent>
      </Sheet>

      {/* Desktop Todo Editor Dialog */}
      <Dialog open={Boolean(editorDialog)} onOpenChange={(open) => !open && setEditorDialog(null)}>
        <DialogContent className="rounded-2xl sm:max-w-lg">
          {editorDialog && (
            <TodoEditor
              todo={editorDialog.todo}
              lists={lists}
              defaultListId={selectedListId}
              onCancel={() => setEditorDialog(null)}
              onSaved={() => {
                setEditorDialog(null);
                void reloadCurrentView();
              }}
            />
          )}
        </DialogContent>
      </Dialog>

      {/* Create / Edit Custom List Modal (Bottom Sheet on mobile) */}
      <ResponsiveModal
        open={listDialogOpen}
        onOpenChange={setListDialogOpen}
        mobileVariant="sheet"
        desktopClassName="sm:max-w-sm"
      >
        <ResponsiveModalHeader>
          <ResponsiveModalTitle>
            {editingList ? t("todos.editList") : t("todos.newList")}
          </ResponsiveModalTitle>
        </ResponsiveModalHeader>
        <ResponsiveModalBody className="space-y-4">
            <Field {...listForm.group("name")} className="gap-1.5">
              <FieldLabel htmlFor="todo-list-name" className="text-xs">
                {t("todos.listNameLabel")}
              </FieldLabel>
              <Input
                id="todo-list-name"
                autoFocus
                value={listNameInput}
                onChange={(e) => setListNameInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    void handleSaveList();
                  }
                }}
                placeholder={t("todos.listNamePlaceholder")}
                className="h-9.5 rounded-xl bg-secondary"
                {...listForm.field("name")}
              />
              <FieldError {...listForm.error("name")} />
            </Field>

            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <Label className="text-xs">{t("todos.listColorLabel")}</Label>
                <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-muted-foreground">
                  <span
                    className={`size-2.5 rounded-full ${getListDotClass(listColorInput)}`}
                    style={getListDotStyle(listColorInput)}
                  />
                  {resolveListHex(listColorInput).toUpperCase()}
                </span>
              </div>

              <div className="grid grid-cols-6 gap-2.5">
                {Object.entries(TODO_LIST_COLORS).map(([key, meta]) => {
                  const selected = listColorInput === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      aria-label={meta.label}
                      onClick={() => setListColorInput(key)}
                      className={`mx-auto flex size-8 items-center justify-center rounded-full transition-transform hover:scale-110 ${
                        selected
                          ? "scale-110 ring-2 ring-primary ring-offset-2 ring-offset-card"
                          : ""
                      }`}
                    >
                      <span
                        className={`flex size-6 items-center justify-center rounded-full ${meta.dot}`}
                      >
                        {selected && <Check className="size-3.5 text-white" strokeWidth={2.8} />}
                      </span>
                    </button>
                  );
                })}
              </div>

              <label className="flex cursor-pointer items-center justify-between rounded-xl border border-border/70 bg-secondary/60 px-3 py-2 text-xs transition-colors hover:border-primary/40">
                <span className="font-medium text-foreground/85">
                  {t("todos.listCustomColor")}
                </span>
                <div className="flex items-center gap-2">
                  {isCustomHexColor(listColorInput) && (
                    <span className="rounded-md bg-accent px-1.5 py-0.5 text-[10px] font-medium text-primary">
                      {t("todos.listCustomActive")}
                    </span>
                  )}
                  <input
                    type="color"
                    value={resolveListHex(listColorInput)}
                    onChange={(e) => setListColorInput(e.target.value)}
                    className="size-6 cursor-pointer rounded-md border-0 bg-transparent p-0"
                  />
                </div>
              </label>
            </div>

            {!editingList && listFriends.length > 0 && (
              <div className="space-y-2 border-t border-border/60 pt-3">
                <Label className="inline-flex items-center gap-1.5 text-xs">
                  <Users className="size-3.5 text-primary" />
                  {t("collab.shareWithFriendsOptional")}
                </Label>
                <div className="max-h-32 space-y-1 overflow-y-auto rounded-xl border border-border/60 bg-secondary/40 p-2">
                  {listFriends.map((f) => {
                    const checked = selectedCollabFriendIds.includes(f.friend.id);
                    return (
                      <label
                        key={f.friend.id}
                        className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1 text-xs hover:bg-background/70"
                      >
                        <Checkbox
                          checked={checked}
                          onCheckedChange={(v) => {
                            setSelectedCollabFriendIds((prev) =>
                              v
                                ? [...prev, f.friend.id]
                                : prev.filter((id) => id !== f.friend.id),
                            );
                          }}
                        />
                        <CatAvatar preset={f.friend.avatar} className="size-5 shrink-0" />
                        <span className="truncate font-medium">{f.friend.display_name}</span>
                      </label>
                    );
                  })}
                </div>
              </div>
            )}
        </ResponsiveModalBody>
        <ResponsiveModalFooter>
          <Button
            variant="outline"
            className="rounded-xl"
            onClick={() => setListDialogOpen(false)}
          >
            {t("common.cancel")}
          </Button>
          <Button
            className="rounded-xl"
            onClick={() => void handleSaveList()}
          >
            {t("common.save")}
          </Button>
        </ResponsiveModalFooter>
      </ResponsiveModal>

      <ConfirmDialog
        open={Boolean(deleteListTarget)}
        onOpenChange={(open) => !open && setDeleteListTarget(null)}
        title={t("todos.listDeleteConfirmTitle")}
        description={t("todos.listDeleteConfirmDesc", {
          name: deleteListTarget?.name || "",
          count: deleteListTarget?.total_count ?? 0,
        })}
        confirmLabel={t("common.delete")}
        destructive
        onConfirm={() => {
          if (deleteListTarget) void handleDeleteList(deleteListTarget);
        }}
      />

      <CollaboratorsDialog
        open={Boolean(collabListTarget)}
        onOpenChange={(open) => !open && setCollabListTarget(null)}
        resourceType="todo_list"
        resourceId={collabListTarget?.id ?? null}
        resourceTitle={collabListTarget?.name ?? ""}
        onChanged={() => void loadLists()}
        onLeft={() => {
          if (selectedListId && collabListTarget?.id === selectedListId) {
            setSelectedListId(null);
            setActiveView("all");
          }
          void reloadCurrentView();
        }}
      />
    </div>
  );
}
