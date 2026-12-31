import { useDebouncedSearch } from "@/hooks/use-debounced-search";
import { useAbortableLoad } from "@/hooks/use-abortable-load";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useOutlet, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { AnimatePresence, motion } from "motion/react";
import {
  Archive,
  ArrowUpRight,
  BookOpen,
  Bot,
  CheckCircle2,
  Clock,
  FileText,
  GitBranch,
  Layers,
  MoreHorizontal,
  PanelLeft,
  Pencil,
  Plus,
  Search,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { splitSource } from "@/lib/excerpt";
import { SPRING_GENTLE, SPRING_SNAPPY } from "@/lib/motion";
import type { Memory, MemoryPage, MemoryStatus, MemoryTier } from "@/types/api";
import {
  SidebarExpandLogoButton,
  SidebarPortal,
} from "@/components/layout/app-shell";
import { useHideMobileDock } from "@/components/layout/shell-sidebar-context";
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
import { toast } from "@/components/ui/toast";
import { MemoryEditor } from "@/components/memories/memory-editor";
import { useIsMobile } from "@/hooks/use-mobile";
import { markIndexed, useEmbeddingProgress } from "@/hooks/use-embedding-progress";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { EmbeddingBadge } from "@/components/ui/embedding-badge";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import {
  ResponsiveModal,
  ResponsiveModalBody,
  ResponsiveModalDescription,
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
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { optionalText, requiredText } from "@/lib/validation";

const PAGE_SIZE = 18;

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

const TIER_STYLE: Record<MemoryTier, { dotClass: string; textClass: string }> = {
  short: {
    dotClass: "bg-[#f2a93b]",
    textClass: "text-[#b86d14] dark:text-[#f7c372]",
  },
  mid: {
    dotClass: "bg-[#5196f0]",
    textClass: "text-[#2968b3] dark:text-[#8bc0fa]",
  },
  long: {
    dotClass: "bg-[#3cb584]",
    textClass: "text-[#1f7a54] dark:text-[#76d8ad]",
  },
};

const promoteSchema = z.object({ summary: optionalText(255), content: requiredText() });

export default function MemoriesPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();

  const tierMeta: Record<
    MemoryTier,
    { label: string; shortLabel: string; desc: string; dotClass: string; textClass: string }
  > = {
    short: {
      ...TIER_STYLE.short,
      label: t("memories.tierShort"),
      shortLabel: t("memories.tierShortLabel"),
      desc: t("memories.tierShortDesc"),
    },
    mid: {
      ...TIER_STYLE.mid,
      label: t("memories.tierMid"),
      shortLabel: t("memories.tierMidLabel"),
      desc: t("memories.tierMidDesc"),
    },
    long: {
      ...TIER_STYLE.long,
      label: t("memories.tierLong"),
      shortLabel: t("memories.tierLongLabel"),
      desc: t("memories.tierLongDesc"),
    },
  };

  const statusOptions = [
    {
      id: "active",
      label: t("memories.statusActive"),
      icon: CheckCircle2,
      iconClass: "text-emerald-500",
    },
    {
      id: "expired",
      label: t("memories.statusExpired"),
      icon: Clock,
      iconClass: "text-amber-500",
    },
    {
      id: "promoted",
      label: t("memories.statusPromoted"),
      icon: Sparkles,
      iconClass: "text-primary",
    },
    {
      id: "archived",
      label: t("memories.statusArchived"),
      icon: Archive,
      iconClass: "text-muted-foreground",
    },
  ] as const;
  const [searchParams] = useSearchParams();
  const highlightId = searchParams.get("highlight");
  const initialTier = (searchParams.get("tier") as MemoryTier | null) || "all";

  const [tierFilter, setTierFilter] = useState<"all" | MemoryTier>(
    initialTier === "short" || initialTier === "mid" || initialTier === "long"
      ? initialTier
      : "all",
  );
  const [viewFilter, setViewFilter] = useState<"active" | "expired" | "promoted" | "archived">(
    "active",
  );
  const [searchQuery, setSearchQuery, debouncedQuery] = useDebouncedSearch();
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const [mobileSearchOpen, setMobileSearchOpen] = useState(false);

  const [memories, setMemories] = useState<Memory[]>([]);
  const [total, setTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadMoreError, setLoadMoreError] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  useHideMobileDock(selectedIds.length > 0);

  const isMobile = useIsMobile();
  const filterKey = `${tierFilter}|${viewFilter}|${debouncedQuery}|${isMobile ? "m" : "d"}`;
  const [pageState, setPageState] = useState({ key: filterKey, page: 1 });
  const page = pageState.key === filterKey ? pageState.page : 1;
  const setPage = useCallback(
    (nextPage: number) => setPageState({ key: filterKey, page: nextPage }),
    [filterKey],
  );

  const editorPage = useOutlet();
  const showingList = !editorPage;
  const [dialog, setDialog] = useState<{ memory?: Memory } | null>(null);
  const defaultTier = tierFilter === "all" ? "short" : tierFilter;

  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const sentinelRef = useRef<HTMLDivElement | null>(null);
  const requestSeqRef = useRef(0);
  const nextOffsetRef = useRef(0);
  const loadedCountRef = useRef(0);

  useEffect(() => {
    loadedCountRef.current = memories.length;
  }, [memories.length]);

  function openEditor(memory?: Memory) {
    if (isMobile) {
      const tierQuery = tierFilter === "all" ? "" : `?tier=${tierFilter}`;
      const target = memory ? `/memories/${memory.id}/edit` : `/memories/new${tierQuery}`;
      void navigate(target, { state: { from: "/memories" } });
    } else {
      setDialog({ memory });
    }
  }

  // Promote / Distill Dialog
  const [submitting, setSubmitting] = useState(false);
  const [promoteOpen, setPromoteOpen] = useState(false);
  const [promoteSourceIds, setPromoteSourceIds] = useState<string[]>([]);
  const [promoteTargetTier, setPromoteTargetTier] = useState<"mid" | "long">("mid");
  const [promoteSummary, setPromoteSummary] = useState("");
  const [promoteContent, setPromoteContent] = useState("");
  const [promoteImportance, setPromoteImportance] = useState(4);
  const [promoteTags, setPromoteTags] = useState("");
  const promoteForm = useValidation(promoteSchema, {
    summary: promoteSummary,
    content: promoteContent,
  });

  const buildFilterParams = useCallback(
    (offset: number, limit: number) => {
      const params: Record<string, string | number | boolean> = { limit, offset };
      if (tierFilter !== "all") params.tier = tierFilter;
      if (viewFilter === "expired") {
        params.status = "active";
        params.expired_only = true;
      } else {
        params.status = viewFilter as MemoryStatus;
      }
      if (debouncedQuery) params.q = debouncedQuery;
      return params;
    },
    [tierFilter, viewFilter, debouncedQuery],
  );

  const fetchMemoriesPage = useCallback(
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
        const res = await api.get<MemoryPage>("/memories/page", {
          signal,
          params: buildFilterParams(offset, limit),
        });
        if (signal?.aborted || seq !== requestSeqRef.current) return;
        const data = res.data;
        setTotal(data.total);
        setHasMore(data.has_more);
        nextOffsetRef.current = data.offset + data.items.length;

        if (append) {
          setMemories((prev) => {
            const seen = new Set(prev.map((item) => item.id));
            const fresh = data.items.filter((item) => !seen.has(item.id));
            return [...prev, ...fresh];
          });
        } else {
          setMemories(data.items);
          if (!isMobile && offset > 0 && data.items.length === 0 && data.total > 0) {
            setPage(Math.max(1, Math.ceil(data.total / PAGE_SIZE)));
          }
        }
      } catch (err) {
        if (signal?.aborted || seq !== requestSeqRef.current) return;
        if (append) setLoadMoreError(true);
        toast.add({ title: getApiError(err, t("memories.loadFailed")), type: "error" });
      } finally {
        if (!signal?.aborted && seq === requestSeqRef.current) {
          if (append) setLoadingMore(false);
          else setLoading(false);
        }
      }
    },
    [buildFilterParams, isMobile, setPage, t],
  );

  useEmbeddingProgress("memory", memories, (ids) => setMemories((prev) => markIndexed(prev, ids)));

  const reloadCurrentView = useCallback(async () => {
    if (isMobile) {
      const targetLimit = Math.min(100, Math.max(PAGE_SIZE, loadedCountRef.current));
      await fetchMemoriesPage({ offset: 0, limit: targetLimit, append: false });
    } else {
      await fetchMemoriesPage({ offset: (page - 1) * PAGE_SIZE, limit: PAGE_SIZE, append: false });
    }
  }, [fetchMemoriesPage, isMobile, page]);

  const loadPage = useCallback((signal: AbortSignal) => {
    return fetchMemoriesPage({ offset: isMobile ? 0 : (page - 1) * PAGE_SIZE, signal });
  }, [fetchMemoriesPage, isMobile, page]);
  useAbortableLoad(loadPage, showingList);

  const loadMore = useCallback(() => {
    if (!isMobile || !hasMore || loading || loadingMore) return;
    void fetchMemoriesPage({ offset: nextOffsetRef.current, limit: PAGE_SIZE, append: true });
  }, [fetchMemoriesPage, hasMore, isMobile, loading, loadingMore]);

  // Mobile infinite scroll sentinel observer
  useEffect(() => {
    if (!isMobile || !showingList || !hasMore || loading || loadingMore || loadMoreError) return;
    const root = scrollContainerRef.current;
    const sentinel = sentinelRef.current;
    if (!sentinel) return;

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          loadMore();
        }
      },
      { root, rootMargin: "240px" },
    );
    observer.observe(sentinel);
    return () => observer.disconnect();
  }, [hasMore, isMobile, loadMore, loadMoreError, loading, loadingMore, showingList]);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const paginationPages = useMemo(
    () => getPaginationPages(page, totalPages),
    [page, totalPages],
  );

  const goToPage = (nextPage: number) => {
    const clamped = Math.min(totalPages, Math.max(1, nextPage));
    if (clamped === page) return;
    setSelectedIds([]);
    setPage(clamped);
    scrollContainerRef.current?.scrollTo({ top: 0, behavior: "smooth" });
  };

  if (editorPage) return editorPage;

  const openPromoteDialog = (ids: string[]) => {
    const selected = memories.filter((m) => ids.includes(m.id));
    if (selected.length === 0) return;
    setPromoteSourceIds(ids);
    const hasMid = selected.some((m) => m.tier === "mid");
    setPromoteTargetTier(hasMid ? "long" : "mid");
    setPromoteSummary(selected.length === 1 ? selected[0].summary || "" : "");
    setPromoteContent(
      selected.length === 1
        ? selected[0].content
        : selected.map((m, idx) => `${idx + 1}. ${m.content}`).join("\n"),
    );
    setPromoteImportance(Math.max(...selected.map((m) => m.importance)));
    const mergedTags = Array.from(new Set(selected.flatMap((m) => m.tags)));
    setPromoteTags(mergedTags.join(", "));
    promoteForm.reset();
    setPromoteOpen(true);
  };

  const handleConfirmPromote = async () => {
    if (!promoteForm.validate()) return;
    setSubmitting(true);
    try {
      const parsedTags = promoteTags
        .split(/[,，]/)
        .map((s) => s.trim())
        .filter(Boolean);
      await api.post("/memories/promote", {
        source_memory_ids: promoteSourceIds,
        target_tier: promoteTargetTier,
        summary: promoteSummary.trim() || null,
        content: promoteContent.trim(),
        importance: promoteImportance,
        tags: parsedTags,
      });
      setPromoteOpen(false);
      setSelectedIds([]);
      toast.add({
        title: t("memories.promotedToast", {
          tier: promoteTargetTier === "long" ? t("memories.tierLong") : t("memories.tierMid"),
        }),
        description: t("memories.promotedToastDesc"),
        type: "success",
      });
      await reloadCurrentView();
    } catch (err) {
      toast.add({ title: getApiError(err, t("memories.promoteFailed")), type: "error" });
    } finally {
      setSubmitting(false);
    }
  };

  const handleArchive = async (m: Memory) => {
    try {
      await api.post(`/memories/${m.id}/archive`);
      toast.add({ title: t("memories.archivedToast"), type: "success" });
      await reloadCurrentView();
    } catch (err) {
      toast.add({ title: getApiError(err, t("memories.archiveFailed")), type: "error" });
    }
  };

  const handleDelete = async (m: Memory) => {
    try {
      await api.delete(`/memories/${m.id}`);
      setSelectedIds((prev) => prev.filter((id) => id !== m.id));
      toast.add({ title: t("memories.deletedToast"), type: "info" });
      await reloadCurrentView();
    } catch (err) {
      toast.add({ title: getApiError(err, t("memories.deleteFailed")), type: "error" });
    }
  };

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const activeTitle = tierFilter === "all" ? t("memories.tierAll") : tierMeta[tierFilter].label;
  const activeStatusObj = statusOptions.find((st) => st.id === viewFilter) || statusOptions[0];
  const ActiveStatusIcon = activeStatusObj.icon;
  const tierItems = [
    { id: "all", label: t("memories.tierAll"), dot: null },
    { id: "short", label: t("memories.tierShort"), dot: "bg-[#f2a93b]" },
    { id: "mid", label: t("memories.tierMid"), dot: "bg-[#5196f0]" },
    { id: "long", label: t("memories.tierLong"), dot: "bg-[#3cb584]" },
  ] as const;

  return (
    <div className="relative flex h-full flex-col overflow-hidden bg-transparent">
      {/* Desktop Unified Sidebar Controls */}
      <SidebarPortal>
        <motion.div layoutScroll className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto pr-0.5">
          {/* Search + New Button */}
          <div className="flex items-center gap-1.5">
            <div className="glass-pill flex h-8.5 min-w-0 flex-1 items-center gap-2 rounded-[11px] px-2.5 transition-colors focus-within:border-primary/60">
              <Search className="size-3.5 shrink-0 text-muted-foreground/75" />
              <input
                placeholder={t("memories.filterPlaceholder")}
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
            <SimpleTooltip content={t("memories.newMemory")} side="bottom">
              <Button
                size="icon-sm"
                className="size-8.5 shrink-0 rounded-[11px]"
                onClick={() => openEditor()}
              >
                <Plus className="size-4" />
              </Button>
            </SimpleTooltip>
          </div>

          {/* Tier Navigation */}
          <div className="space-y-0.5">
            <div className="px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
              {t("memories.tierSection")}
            </div>
            {tierItems.map((item) => {
              const active = tierFilter === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    setTierFilter(item.id);
                    setSelectedIds([]);
                  }}
                  className={`relative flex h-8.5 w-full items-center gap-2.5 rounded-[11px] border border-transparent px-2.5 text-[13px] transition-colors ${
                    active
                      ? "font-semibold text-foreground"
                      : "text-muted-foreground hover:bg-foreground/[0.045] hover:text-foreground"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="memories-tier-pill"
                      transition={SPRING_SNAPPY}
                      className="glass-active-row pointer-events-none absolute inset-0 rounded-[11px]"
                    />
                  )}
                  <span className="relative z-10 flex items-center gap-2.5">
                    <span className="flex size-4 shrink-0 items-center justify-center">
                      {item.dot ? (
                        <span className={`size-2 rounded-full ${item.dot}`} />
                      ) : (
                        <Layers className={`size-3.5 ${active ? "text-primary" : ""}`} />
                      )}
                    </span>
                    <span>{item.label}</span>
                  </span>
                </button>
              );
            })}
          </div>

          {/* Status Navigation */}
          <div className="space-y-0.5">
            <div className="px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
              {t("memories.statusSection")}
            </div>
            {statusOptions.map((st) => {
              const active = viewFilter === st.id;
              const StatusIcon = st.icon;
              return (
                <button
                  key={st.id}
                  type="button"
                  onClick={() => {
                    setViewFilter(st.id);
                    setSelectedIds([]);
                  }}
                  className={`relative flex h-8 w-full items-center rounded-[10px] border border-transparent px-2.5 text-[12.5px] transition-colors ${
                    active
                      ? "font-semibold text-accent-foreground"
                      : "text-muted-foreground hover:bg-foreground/[0.045] hover:text-foreground"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="memories-status-pill"
                      transition={SPRING_SNAPPY}
                      className="pointer-events-none absolute inset-0 rounded-[10px] bg-accent"
                    />
                  )}
                  <span className="relative z-10 flex items-center gap-2.5">
                    <span className="flex size-4 shrink-0 items-center justify-center">
                      <StatusIcon
                        className={`size-3.5 transition-opacity ${st.iconClass} ${
                          active ? "opacity-100" : "opacity-75"
                        }`}
                      />
                    </span>
                    <span>{st.label}</span>
                  </span>
                </button>
              );
            })}
          </div>
        </motion.div>
      </SidebarPortal>

      {/* Main Sheet Single-Row Header */}
      <div className="flex h-12.5 shrink-0 items-center justify-between gap-2 border-b border-border/60 px-3 sm:px-5">
        {/* Mobile: Tappable Drawer Trigger + Active Tier Title */}
        <div className="flex min-w-0 items-center gap-1.5 md:hidden">
          <button
            type="button"
            aria-label={t("memories.openDrawer")}
            onClick={() => setMobileDrawerOpen(true)}
            className="-ml-1 flex min-w-0 items-center gap-2 rounded-xl px-2 py-1.5 text-left transition-colors active:bg-foreground/[0.06]"
          >
            <PanelLeft className="size-4 shrink-0 text-muted-foreground" />
            {tierFilter !== "all" && (
              <span className={`size-2 shrink-0 rounded-full ${tierMeta[tierFilter].dotClass}`} />
            )}
            <span className="truncate text-[15px] font-bold tracking-tight">{activeTitle}</span>
            <span className="shrink-0 rounded-full bg-secondary px-1.5 py-0.5 text-[11px] font-medium text-muted-foreground tabular-nums">
              {total}
            </span>
          </button>

          {viewFilter !== "active" && (
            <button
              type="button"
              onClick={() => {
                setViewFilter("active");
                setSelectedIds([]);
              }}
              className="inline-flex shrink-0 items-center gap-1 rounded-full bg-accent px-2 py-0.5 text-[10.5px] font-semibold text-accent-foreground"
            >
              <ActiveStatusIcon className={`size-2.5 shrink-0 ${activeStatusObj.iconClass}`} />
              <span>{activeStatusObj.label}</span>
              <X className="size-2.5 opacity-75" />
            </button>
          )}
        </div>

        {/* Desktop: Expand Sidebar Logo + Active Tier Title */}
        <div className="hidden min-w-0 items-center gap-2 md:flex">
          <SidebarExpandLogoButton />
          <h1 className="truncate text-sm font-bold tracking-tight">{activeTitle}</h1>
          <span className="shrink-0 rounded-full bg-secondary px-2 py-0.5 text-[11px] text-muted-foreground tabular-nums">
            {t("memories.countBadge", { count: total })}
          </span>
        </div>

        <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
          {/* Mobile collapsible search toggle */}
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label={t("memories.toggleSearch")}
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

          <Button
            size="sm"
            aria-label={t("memories.newMemory")}
            className="size-8 shrink-0 rounded-[10px] p-0 text-xs md:w-auto md:px-3"
            onClick={() => openEditor()}
          >
            <Plus className="size-4 md:size-3.5" />
            <span className="hidden md:inline">{t("memories.newMemory")}</span>
          </Button>
        </div>
      </div>

      {/* Mobile Collapsible Search Bar */}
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
              <Search className="pointer-events-none absolute top-1/2 left-6 size-3.5 -translate-y-1/2 text-muted-foreground" />
              <Input
                autoFocus={mobileSearchOpen}
                placeholder={t("memories.filterPlaceholder")}
                className="h-9 rounded-xl bg-card pr-8 pl-8.5 text-xs"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery("")}
                  className="absolute top-1/2 right-5.5 -translate-y-1/2 rounded-md p-1 text-muted-foreground hover:text-foreground"
                >
                  <X className="size-3.5" />
                </button>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Clean Memory Cards Canvas */}
      <div
        ref={scrollContainerRef}
        className="flex-1 overflow-y-auto px-4 py-5 pb-24 sm:px-7 sm:py-6 md:pb-8"
      >
        {loading ? (
          <div className="py-20 text-center text-xs text-muted-foreground">
            {t("memories.loadingList")}
          </div>
        ) : memories.length === 0 ? (
          <div className="mx-auto mt-10 flex max-w-sm flex-col items-center rounded-3xl border border-dashed border-border bg-secondary/40 px-6 py-14 text-center">
            <MeowEmptyCat variant="memory" size={68} className="mb-3" />
            <div className="text-sm font-semibold">{t("memories.emptyTitle")}</div>
            <p className="mt-1.5 text-xs leading-5 text-muted-foreground">
              {tierFilter !== "all" ? tierMeta[tierFilter].desc : t("memories.emptyDesc")}
            </p>
            <Button size="sm" className="mt-5 rounded-xl px-4" onClick={() => openEditor()}>
              <Plus className="size-3.5" />
              {t("memories.createFirst")}
            </Button>
          </div>
        ) : (
          <div className="mx-auto max-w-6xl">
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              <AnimatePresence mode="popLayout">
              {memories.map((m, idx) => {
                const meta = tierMeta[m.tier];
                const canPromote = m.status === "active" && m.tier !== "long";
                const isSelected = selectedIds.includes(m.id);
                const isHighlighted = highlightId === m.id;
                const multiSelectActive = selectedIds.length > 0;
                const excerpt = splitSource(m.content);
                const visibleTags = m.tags.slice(0, 3);
                const extraTags = m.tags.slice(3);
                return (
                  <motion.article
                    key={m.id}
                    layout
                    initial={{ opacity: 0, y: 14, scale: 0.97 }}
                    animate={{ opacity: 1, y: 0, scale: 1 }}
                    exit={{ opacity: 0, scale: 0.95, y: -6 }}
                    whileHover={{ y: -2 }}
                    transition={{
                      ...SPRING_GENTLE,
                      delay: Math.min((idx % PAGE_SIZE) * 0.025, 0.15),
                    }}
                    onClick={() => {
                      if (multiSelectActive && canPromote) {
                        toggleSelect(m.id);
                      } else {
                        openEditor(m);
                      }
                    }}
                    className={`glass-card group flex cursor-pointer flex-col justify-between rounded-[18px] p-4.5 transition-colors ${
                      isSelected
                        ? "border-primary ring-2 ring-primary/25"
                        : isHighlighted
                          ? "border-primary ring-2 ring-primary/20"
                          : "hover:border-primary/40"
                    }`}
                  >
                    <div className="min-w-0">
                      {/* Row 1: Uniform flush-left header (tier + importance + optional AI badge | checkbox + menu) */}
                      <div className="flex h-6 items-center justify-between gap-2">
                        <div className="flex min-w-0 items-center gap-2">
                          <span
                            className={`inline-flex shrink-0 items-center gap-1.5 text-[11.5px] font-semibold ${meta.textClass}`}
                          >
                            <span className={`size-1.5 rounded-full ${meta.dotClass}`} />
                            {meta.shortLabel}
                          </span>

                          <span className="text-border">·</span>

                          <SimpleTooltip
                            content={t("memories.importanceTooltip", { value: m.importance })}
                          >
                            <span
                              className="inline-flex shrink-0 items-center gap-0.5 py-1"
                              onClick={(e) => e.stopPropagation()}
                            >
                              {[1, 2, 3, 4, 5].map((dot) => (
                                <span
                                  key={dot}
                                  className={`size-1 rounded-full ${
                                    dot <= m.importance
                                      ? "bg-foreground/55 dark:bg-foreground/70"
                                      : "bg-foreground/12"
                                  }`}
                                />
                              ))}
                            </span>
                          </SimpleTooltip>

                          {m.source_type === "mcp" && (
                            <span className="inline-flex min-w-0 items-center gap-1 rounded-full bg-accent/80 px-2 py-0.5 text-[10.5px] font-medium text-accent-foreground">
                              <Bot className="size-2.5 shrink-0" />
                              <span className="truncate">{m.source_label || t("common.ai")}</span>
                            </span>
                          )}
                        </div>

                        <div
                          className="flex shrink-0 items-center gap-1"
                          onClick={(e) => e.stopPropagation()}
                        >
                          {canPromote && (
                            <div
                              className={`flex items-center justify-center transition-opacity ${
                                isSelected || multiSelectActive
                                  ? "opacity-100"
                                  : "opacity-100 md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100"
                              }`}
                            >
                              <Checkbox
                                checked={isSelected}
                                aria-label={t("memories.selectCard")}
                                onCheckedChange={() => toggleSelect(m.id)}
                              />
                            </div>
                          )}

                          <DropdownMenu>
                            <DropdownMenuTrigger
                              aria-label={t("memories.cardActions")}
                              className="flex size-6.5 items-center justify-center rounded-lg text-muted-foreground transition-all outline-none hover:bg-foreground/[0.06] hover:text-foreground md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100 group-has-[[data-popup-open]]:opacity-100"
                            >
                              <MoreHorizontal className="size-4" />
                            </DropdownMenuTrigger>
                            <DropdownMenuContent align="end" className="w-40">
                              <DropdownMenuItem onClick={() => openEditor(m)}>
                                <Pencil className="size-3.5" />
                                {t("common.edit")}
                              </DropdownMenuItem>
                              {canPromote && (
                                <DropdownMenuItem onClick={() => openPromoteDialog([m.id])}>
                                  <ArrowUpRight className="size-3.5 text-primary" />
                                  {t("memories.promoteAction")}
                                </DropdownMenuItem>
                              )}
                              {m.status === "active" && (
                                <DropdownMenuItem onClick={() => void handleArchive(m)}>
                                  <Archive className="size-3.5" />
                                  {t("memories.archiveTooltip")}
                                </DropdownMenuItem>
                              )}
                              <DropdownMenuSeparator />
                              <DropdownMenuItem
                                variant="destructive"
                                onClick={() => void handleDelete(m)}
                              >
                                <Trash2 className="size-3.5" />
                                {t("notes.moveToTrash")}
                              </DropdownMenuItem>
                            </DropdownMenuContent>
                          </DropdownMenu>
                        </div>
                      </div>

                      {/* Row 2: Main readable body (uniform vertical clamping) */}
                      <div className="mt-2.5">
                        {m.summary ? (
                          <>
                            <h3 className="line-clamp-2 text-[14.5px] font-semibold leading-snug tracking-[-0.01em] text-foreground">
                              {m.summary}
                            </h3>
                            <p className="mt-1.5 line-clamp-3 text-[13px] leading-relaxed text-muted-foreground">
                              {excerpt.text}
                            </p>
                          </>
                        ) : (
                          <p className="line-clamp-4 text-[13.5px] leading-relaxed text-foreground/90">
                            {excerpt.text}
                          </p>
                        )}
                      </div>

                      {excerpt.source && (
                        <Link
                          to={excerpt.source.to}
                          onClick={(e) => e.stopPropagation()}
                          className="mt-2.5 flex w-fit max-w-full items-center gap-1.5 text-[11.5px] text-primary hover:underline"
                        >
                          <BookOpen className="size-3 shrink-0" />
                          <span className="truncate">{excerpt.source.label}</span>
                        </Link>
                      )}

                      {/* Row 3: Quiet inline tags (max 3 + overflow tooltip) */}
                      {visibleTags.length > 0 && (
                        <div className="mt-3 flex flex-wrap items-center gap-1.5">
                          {visibleTags.map((tag) => (
                            <span
                              key={tag}
                              className="max-w-36 truncate rounded-md bg-foreground/[0.045] px-1.5 py-0.5 text-[11px] text-muted-foreground"
                            >
                              #{tag}
                            </span>
                          ))}
                          {extraTags.length > 0 && (
                            <SimpleTooltip content={extraTags.map((tg) => `#${tg}`).join("  ")}>
                              <span
                                onClick={(e) => e.stopPropagation()}
                                className="rounded-md bg-foreground/[0.045] px-1.5 py-0.5 text-[11px] font-medium text-muted-foreground/80"
                              >
                                +{extraTags.length}
                              </span>
                            </SimpleTooltip>
                          )}
                        </div>
                      )}
                    </div>

                    {/* Row 4: Calm single-row metadata & relations footer */}
                    <div className="mt-3.5 flex items-center justify-between gap-2 border-t border-border/50 pt-2.5 text-[11px] text-muted-foreground">
                      <div className="flex min-w-0 items-center gap-2.5 tabular-nums">
                        <SimpleTooltip content={dayjs(m.updated_at).format("YYYY-MM-DD HH:mm")}>
                          <span onClick={(e) => e.stopPropagation()}>
                            {dayjs(m.updated_at).format("MM-DD")}
                          </span>
                        </SimpleTooltip>
                        {m.expires_at && (
                          <span
                            className={`inline-flex items-center gap-1 ${
                              m.is_expired ? "font-medium text-destructive" : ""
                            }`}
                          >
                            <Clock className="size-3" />
                            {m.is_expired
                              ? t("memories.expiredBadge")
                              : dayjs(m.expires_at).format("MM-DD")}
                          </span>
                        )}
                        {m.access_count > 0 && (
                          <span className="truncate">
                            {t("memories.accessHits", { count: m.access_count })}
                          </span>
                        )}
                        <EmbeddingBadge status={m.embedding_status} />
                      </div>

                      <div
                        className="flex shrink-0 items-center gap-1.5"
                        onClick={(e) => e.stopPropagation()}
                      >
                        {m.promoted_from_ids.length > 0 && (
                          <SimpleTooltip
                            content={t("memories.promotedFrom", {
                              count: m.promoted_from_ids.length,
                            })}
                          >
                            <span className="inline-flex items-center gap-0.5 text-muted-foreground/80">
                              <GitBranch className="size-3" />
                              <span className="tabular-nums">{m.promoted_from_ids.length}</span>
                            </span>
                          </SimpleTooltip>
                        )}
                        {m.linked_note_id && (
                          <button
                            type="button"
                            onClick={() => navigate(`/notes?id=${m.linked_note_id}`)}
                            className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium text-primary/90 transition-colors hover:bg-accent hover:text-primary"
                          >
                            <FileText className="size-3" />
                            <span>{t("memories.linkedNote")}</span>
                          </button>
                        )}
                      </div>
                    </div>
                  </motion.article>
                );
              })}
              </AnimatePresence>
            </div>

            {/* Desktop Pagination Bar */}
            {!isMobile && totalPages > 1 && (
              <div className="mt-6 flex flex-col items-center justify-between gap-3 border-t border-border/50 pt-4 sm:flex-row">
                <span className="text-xs text-muted-foreground tabular-nums">
                  {t("memories.paginationRange", {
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
                        text={t("memories.paginationPrev")}
                        aria-disabled={page <= 1}
                        tabIndex={page <= 1 ? -1 : undefined}
                        className={page <= 1 ? "pointer-events-none opacity-45" : undefined}
                        onClick={(e) => {
                          e.preventDefault();
                          goToPage(page - 1);
                        }}
                      />
                    </PaginationItem>
                    {paginationPages.map((item, idx) =>
                      item === "ellipsis" ? (
                        <PaginationItem key={`ellipsis-${idx}`}>
                          <PaginationEllipsis />
                        </PaginationItem>
                      ) : (
                        <PaginationItem key={item}>
                          <PaginationLink
                            href={`#page-${item}`}
                            isActive={item === page}
                            className="tabular-nums"
                            onClick={(e) => {
                              e.preventDefault();
                              goToPage(item);
                            }}
                          >
                            {item}
                          </PaginationLink>
                        </PaginationItem>
                      ),
                    )}
                    <PaginationItem>
                      <PaginationNext
                        href={`#page-${Math.min(totalPages, page + 1)}`}
                        text={t("memories.paginationNext")}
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

            {/* Mobile Infinite Scroll Sentinel & Footer */}
            {isMobile && (
              <div ref={sentinelRef} className="mt-5 flex min-h-10 items-center justify-center">
                {loadingMore ? (
                  <div className="inline-flex items-center gap-2 text-xs text-muted-foreground">
                    <Spinner className="size-3.5" />
                    <span>{t("memories.loadingMore")}</span>
                  </div>
                ) : loadMoreError ? (
                  <div className="inline-flex items-center gap-2 text-xs text-muted-foreground">
                    <span>{t("memories.loadMoreFailed")}</span>
                    <Button
                      size="xs"
                      variant="outline"
                      className="rounded-lg"
                      onClick={() => loadMore()}
                    >
                      {t("memories.retry")}
                    </Button>
                  </div>
                ) : hasMore ? (
                  <Button
                    size="xs"
                    variant="ghost"
                    className="rounded-xl text-xs text-muted-foreground"
                    onClick={() => loadMore()}
                  >
                    {t("memories.loadMoreButton")}
                  </Button>
                ) : total > PAGE_SIZE ? (
                  <span className="text-[11px] text-muted-foreground/75">
                    {t("memories.allLoaded", { total })}
                  </span>
                ) : null}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Floating Batch Promote Action Bar */}
      <AnimatePresence>
        {selectedIds.length > 0 && (
          <motion.div
            initial={{ opacity: 0, y: 24, scale: 0.95 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 24, scale: 0.95 }}
            transition={SPRING_SNAPPY}
            className="btn-liquid-primary fixed right-4 bottom-[calc(env(safe-area-inset-bottom)+14px)] left-4 z-30 mx-auto flex max-w-md items-center justify-between gap-3 rounded-2xl px-4 py-2.5 text-primary-foreground backdrop-blur-xl md:bottom-6"
          >
            <span className="text-xs font-medium">
              {t("memories.selectedCount", { count: selectedIds.length })}
            </span>
            <div className="flex items-center gap-2">
              <Button
                size="xs"
                variant="secondary"
                className="rounded-xl"
                onClick={() => openPromoteDialog(selectedIds)}
              >
                <Sparkles className="size-3" />
                {t("memories.batchPromote")}
              </Button>
              <SimpleTooltip content={t("memories.clearSelection")}>
                <button
                  type="button"
                  onClick={() => setSelectedIds([])}
                  className="rounded-lg p-1 opacity-75 hover:opacity-100"
                >
                  <X className="size-3.5" />
                </button>
              </SimpleTooltip>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Mobile Slide-Out Directory Drawer */}
      <Sheet open={mobileDrawerOpen} onOpenChange={setMobileDrawerOpen}>
        <SheetContent side="left" className="w-[min(82vw,19rem)] p-0">
          <SheetHeader className="border-b border-border/60 px-4 py-3.5">
            <SheetTitle className="text-sm font-bold">{t("memories.drawerTitle")}</SheetTitle>
          </SheetHeader>

          <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-3 py-4">
            {/* Memory Tiers */}
            <div className="space-y-1">
              <div className="px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                {t("memories.tierSection")}
              </div>
              {tierItems.map((item) => {
                const active = tierFilter === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {
                      setTierFilter(item.id);
                      setSelectedIds([]);
                      setMobileDrawerOpen(false);
                    }}
                    className={`flex h-10 w-full items-center gap-2.5 rounded-xl px-2.5 text-[13.5px] transition-colors ${
                      active
                        ? "glass-active-row font-semibold text-foreground"
                        : "text-muted-foreground active:bg-foreground/[0.06]"
                    }`}
                  >
                    <span className="flex size-4 shrink-0 items-center justify-center">
                      {item.dot ? (
                        <span className={`size-2 rounded-full ${item.dot}`} />
                      ) : (
                        <Layers className={`size-4 ${active ? "text-primary" : ""}`} />
                      )}
                    </span>
                    <span className="truncate">{item.label}</span>
                  </button>
                );
              })}
            </div>

            {/* Status Views */}
            <div className="space-y-1">
              <div className="px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                {t("memories.statusSection")}
              </div>
              {statusOptions.map((st) => {
                const active = viewFilter === st.id;
                const StatusIcon = st.icon;
                return (
                  <button
                    key={st.id}
                    type="button"
                    onClick={() => {
                      setViewFilter(st.id);
                      setSelectedIds([]);
                      setMobileDrawerOpen(false);
                    }}
                    className={`flex h-10 w-full items-center gap-2.5 rounded-xl px-2.5 text-[13.5px] transition-colors ${
                      active
                        ? "bg-accent font-semibold text-accent-foreground"
                        : "text-muted-foreground active:bg-foreground/[0.06]"
                    }`}
                  >
                    <span className="flex size-4 shrink-0 items-center justify-center">
                      <StatusIcon
                        className={`size-4 transition-opacity ${st.iconClass} ${
                          active ? "opacity-100" : "opacity-75"
                        }`}
                      />
                    </span>
                    <span className="truncate">{st.label}</span>
                  </button>
                );
              })}
            </div>
          </div>
        </SheetContent>
      </Sheet>

      <Dialog open={!!dialog} onOpenChange={(open) => { if (!open) setDialog(null); }}>
        <DialogContent className="rounded-2xl sm:max-w-lg">
          {dialog && (
            <MemoryEditor
              memory={dialog.memory}
              defaultTier={defaultTier}
              onCancel={() => setDialog(null)}
              onSaved={() => {
                setDialog(null);
                void reloadCurrentView();
              }}
            />
          )}
        </DialogContent>
      </Dialog>

      {/* Promote / Distill Modal (Bottom Sheet on mobile) */}
      <ResponsiveModal
        open={promoteOpen}
        onOpenChange={setPromoteOpen}
        mobileVariant="sheet"
        desktopClassName="sm:max-w-lg"
      >
        <ResponsiveModalHeader>
          <ResponsiveModalTitle className="flex items-center gap-2">
            <Sparkles className="size-4 text-primary" />
            {t("memories.promoteDialogTitle", { count: promoteSourceIds.length })}
          </ResponsiveModalTitle>
          <ResponsiveModalDescription>{t("memories.promoteDialogDesc")}</ResponsiveModalDescription>
        </ResponsiveModalHeader>
        <ResponsiveModalBody className="space-y-3.5">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label className="text-xs">{t("memories.promoteTargetLabel")}</Label>
                <div className="grid grid-cols-2 gap-1 rounded-xl bg-secondary p-1">
                  {(["mid", "long"] as const).map((tier) => (
                    <button
                      key={tier}
                      type="button"
                      onClick={() => setPromoteTargetTier(tier)}
                      className={`rounded-lg py-1.5 text-xs font-medium transition-all ${
                        promoteTargetTier === tier
                          ? "bg-card text-foreground shadow-2xs"
                          : "text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {tier === "mid" ? t("memories.tierMid") : t("memories.tierLong")}
                    </button>
                  ))}
                </div>
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs">{t("memories.importanceLabel")}</Label>
                <div className="grid grid-cols-5 gap-1 rounded-xl bg-secondary p-1">
                  {[1, 2, 3, 4, 5].map((n) => (
                    <button
                      key={n}
                      type="button"
                      onClick={() => setPromoteImportance(n)}
                      className={`rounded-lg py-1.5 text-xs font-semibold transition-all ${
                        promoteImportance === n
                          ? "bg-primary text-primary-foreground shadow-2xs"
                          : "text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {n}
                    </button>
                  ))}
                </div>
              </div>
            </div>
            <Field {...promoteForm.group("summary")} className="gap-1.5">
              <FieldLabel htmlFor="promote-summary" className="text-xs">{t("memories.promoteSummaryLabel")}</FieldLabel>
              <Input
                id="promote-summary"
                value={promoteSummary}
                onChange={(e) => setPromoteSummary(e.target.value)}
                placeholder={t("memories.promoteSummaryPlaceholder")}
                className="h-9.5 rounded-xl bg-secondary"
                {...promoteForm.field("summary")}
              />
              <FieldError {...promoteForm.error("summary")} />
            </Field>
            <Field {...promoteForm.group("content")} className="gap-1.5">
              <FieldLabel htmlFor="promote-content" className="text-xs">{t("memories.promoteContentLabel")}</FieldLabel>
              <Textarea
                rows={5}
                id="promote-content"
                value={promoteContent}
                onChange={(e) => setPromoteContent(e.target.value)}
                placeholder={t("memories.promoteContentPlaceholder")}
                className="rounded-xl bg-secondary"
                {...promoteForm.field("content")}
              />
              <FieldError {...promoteForm.error("content")} />
            </Field>
            <div className="space-y-1.5">
              <Label className="text-xs">{t("memories.tagsLabel")}</Label>
              <Input
                value={promoteTags}
                onChange={(e) => setPromoteTags(e.target.value)}
                className="h-9.5 rounded-xl bg-secondary"
              />
            </div>
        </ResponsiveModalBody>
        <ResponsiveModalFooter>
          <Button variant="outline" className="rounded-xl" onClick={() => setPromoteOpen(false)}>
            {t("common.cancel")}
          </Button>
          <Button
            className="rounded-xl"
            disabled={submitting}
            onClick={() => void handleConfirmPromote()}
          >
            {submitting ? t("memories.promoting") : t("memories.confirmPromote")}
          </Button>
        </ResponsiveModalFooter>
      </ResponsiveModal>
    </div>
  );
}
