import { useCallback, useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { AnimatePresence, motion } from "motion/react";
import {
  Archive,
  ArrowUpRight,
  Bot,
  Clock,
  FileText,
  GitBranch,
  Layers,
  Pencil,
  Plus,
  Search,
  Sparkles,
  Trash2,
  User as UserIcon,
  X,
} from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { SPRING_GENTLE, SPRING_SNAPPY } from "@/lib/motion";
import type { Memory, MemoryStatus, MemoryTier, NoteSummary } from "@/types/api";
import {
  SidebarExpandLogoButton,
  SidebarPortal,
  useHideMobileDock,
} from "@/components/layout/app-shell";
import { MeowEmptyCat } from "@/components/ui/meow-logo";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { toast } from "@/components/ui/toast";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

const TIER_STYLE: Record<MemoryTier, { dotClass: string; badgeClass: string }> = {
  short: {
    dotClass: "bg-[#f2a93b]",
    badgeClass: "bg-[#fff5e3] text-[#a66314] dark:bg-[#f2a93b]/15 dark:text-[#f7c372]",
  },
  mid: {
    dotClass: "bg-[#5196f0]",
    badgeClass: "bg-[#ebf4ff] text-[#2665ab] dark:bg-[#5196f0]/15 dark:text-[#8bc0fa]",
  },
  long: {
    dotClass: "bg-[#3cb584]",
    badgeClass: "bg-[#e9f8f1] text-[#217a56] dark:bg-[#3cb584]/15 dark:text-[#76d8ad]",
  },
};

export default function MemoriesPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();

  const tierMeta: Record<
    MemoryTier,
    { label: string; shortLabel: string; desc: string; dotClass: string; badgeClass: string }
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
    { id: "active", label: t("memories.statusActive") },
    { id: "expired", label: t("memories.statusExpired") },
    { id: "promoted", label: t("memories.statusPromoted") },
    { id: "archived", label: t("memories.statusArchived") },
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
  const [searchQuery, setSearchQuery] = useState("");

  const [memories, setMemories] = useState<Memory[]>([]);
  const [notes, setNotes] = useState<NoteSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  useHideMobileDock(selectedIds.length > 0);

  // Create / Edit Dialog
  const [editorOpen, setEditorOpen] = useState(false);
  const [editingMemory, setEditingMemory] = useState<Memory | null>(null);
  const [formTier, setFormTier] = useState<MemoryTier>("short");
  const [formSummary, setFormSummary] = useState("");
  const [formContent, setFormContent] = useState("");
  const [formImportance, setFormImportance] = useState(3);
  const [formTags, setFormTags] = useState("");
  const [formTtlDays, setFormTtlDays] = useState<string>("7");
  const [formLinkedNoteId, setFormLinkedNoteId] = useState<string>("");
  const [submitting, setSubmitting] = useState(false);

  // Promote / Distill Dialog
  const [promoteOpen, setPromoteOpen] = useState(false);
  const [promoteSourceIds, setPromoteSourceIds] = useState<string[]>([]);
  const [promoteTargetTier, setPromoteTargetTier] = useState<"mid" | "long">("mid");
  const [promoteSummary, setPromoteSummary] = useState("");
  const [promoteContent, setPromoteContent] = useState("");
  const [promoteImportance, setPromoteImportance] = useState(4);
  const [promoteTags, setPromoteTags] = useState("");

  const loadMemories = useCallback(async () => {
    setLoading(true);
    try {
      const params: Record<string, string | boolean> = {};
      if (tierFilter !== "all") params.tier = tierFilter;
      if (viewFilter === "expired") {
        params.status = "active";
        params.expired_only = true;
      } else {
        params.status = viewFilter as MemoryStatus;
      }
      if (searchQuery.trim()) params.q = searchQuery.trim();
      const res = await api.get<Memory[]>("/memories", { params });
      setMemories(res.data);
    } catch (err) {
      toast.add({ title: getApiError(err, t("memories.loadFailed")), type: "error" });
    } finally {
      setLoading(false);
    }
  }, [tierFilter, viewFilter, searchQuery, t]);

  const loadNotes = useCallback(async () => {
    try {
      const res = await api.get<NoteSummary[]>("/notes", { params: { limit: 100 } });
      setNotes(res.data);
    } catch {
      // ignore optional linked-note dropdown failure
    }
  }, []);

  useEffect(() => {
    void loadMemories();
  }, [loadMemories]);

  useEffect(() => {
    void loadNotes();
  }, [loadNotes]);

  const openCreateDialog = () => {
    setEditingMemory(null);
    const defaultTier = tierFilter === "all" ? "short" : tierFilter;
    setFormTier(defaultTier);
    setFormSummary("");
    setFormContent("");
    setFormImportance(3);
    setFormTags("");
    setFormTtlDays(defaultTier === "short" ? "7" : "");
    setFormLinkedNoteId("");
    setEditorOpen(true);
  };

  const openEditDialog = (m: Memory) => {
    setEditingMemory(m);
    setFormTier(m.tier);
    setFormSummary(m.summary || "");
    setFormContent(m.content);
    setFormImportance(m.importance);
    setFormTags(m.tags.join(", "));
    setFormTtlDays("");
    setFormLinkedNoteId(m.linked_note_id || "");
    setEditorOpen(true);
  };

  const handleSaveMemory = async () => {
    if (!formContent.trim()) return;
    setSubmitting(true);
    try {
      const parsedTags = formTags
        .split(/[,，]/)
        .map((s) => s.trim())
        .filter(Boolean);
      const ttlParsed = formTtlDays.trim() === "" ? undefined : Number(formTtlDays);

      if (editingMemory) {
        await api.patch(`/memories/${editingMemory.id}`, {
          tier: formTier,
          summary: formSummary.trim() || null,
          content: formContent.trim(),
          importance: formImportance,
          tags: parsedTags,
          linked_note_id: formLinkedNoteId || null,
          ...(ttlParsed !== undefined && !Number.isNaN(ttlParsed) ? { ttl_days: ttlParsed } : {}),
        });
        toast.add({ title: t("memories.updatedToast"), type: "success" });
      } else {
        await api.post("/memories", {
          tier: formTier,
          summary: formSummary.trim() || null,
          content: formContent.trim(),
          importance: formImportance,
          tags: parsedTags,
          linked_note_id: formLinkedNoteId || null,
          ...(ttlParsed !== undefined && !Number.isNaN(ttlParsed) ? { ttl_days: ttlParsed } : {}),
        });
        toast.add({ title: t("memories.createdToast"), type: "success" });
      }
      setEditorOpen(false);
      await loadMemories();
    } catch (err) {
      toast.add({ title: getApiError(err, t("memories.saveFailed")), type: "error" });
    } finally {
      setSubmitting(false);
    }
  };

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
    setPromoteOpen(true);
  };

  const handleConfirmPromote = async () => {
    if (!promoteContent.trim()) return;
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
      await loadMemories();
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
      await loadMemories();
    } catch (err) {
      toast.add({ title: getApiError(err, t("memories.archiveFailed")), type: "error" });
    }
  };

  const handleDelete = async (m: Memory) => {
    try {
      await api.delete(`/memories/${m.id}`);
      setSelectedIds((prev) => prev.filter((id) => id !== m.id));
      toast.add({ title: t("memories.deletedToast"), type: "info" });
      await loadMemories();
    } catch (err) {
      toast.add({ title: getApiError(err, t("memories.deleteFailed")), type: "error" });
    }
  };

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const activeTitle = tierFilter === "all" ? t("memories.tierAll") : tierMeta[tierFilter].label;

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
                onClick={openCreateDialog}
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
            {(
              [
                { id: "all", label: t("memories.tierAll"), dot: null },
                { id: "short", label: t("memories.tierShort"), dot: "bg-[#f2a93b]" },
                { id: "mid", label: t("memories.tierMid"), dot: "bg-[#5196f0]" },
                { id: "long", label: t("memories.tierLong"), dot: "bg-[#3cb584]" },
              ] as const
            ).map((item) => {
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
                    {item.dot ? (
                      <span className={`size-2 shrink-0 rounded-full ${item.dot}`} />
                    ) : (
                      <Layers className={`size-3.5 ${active ? "text-primary" : ""}`} />
                    )}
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
              return (
                <button
                  key={st.id}
                  type="button"
                  onClick={() => {
                    setViewFilter(st.id);
                    setSelectedIds([]);
                  }}
                  className={`relative flex h-8 w-full items-center rounded-[10px] px-2.5 text-[12.5px] transition-colors ${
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
                  <span className="relative z-10">{st.label}</span>
                </button>
              );
            })}
          </div>
        </motion.div>
      </SidebarPortal>

      {/* Main Sheet Single-Row Header */}
      <div className="flex h-12.5 shrink-0 items-center justify-between gap-2 border-b border-border/60 px-4 sm:px-5">
        <div className="flex items-center gap-2">
          <SidebarExpandLogoButton />
          <h1 className="text-sm font-bold tracking-tight">{activeTitle}</h1>
          <span className="rounded-full bg-secondary px-2 py-0.5 text-[11px] text-muted-foreground tabular-nums">
            {t("memories.countBadge", { count: memories.length })}
          </span>
        </div>

        <Button
          size="sm"
          className="h-8 rounded-[10px] px-3 text-xs"
          onClick={openCreateDialog}
        >
          <Plus className="size-3.5" />
          {t("memories.newMemory")}
        </Button>
      </div>

      {/* Mobile Compact Filters */}
      <div className="shrink-0 space-y-2 border-b border-border/60 bg-secondary/50 px-3.5 py-2.5 md:hidden">
        <div className="no-scrollbar flex items-center gap-1.5 overflow-x-auto">
          {(
            [
              { id: "all", label: t("memories.tierAllShort"), dot: null },
              { id: "short", label: t("memories.tierShortLabel"), dot: "bg-[#f2a93b]" },
              { id: "mid", label: t("memories.tierMidLabel"), dot: "bg-[#5196f0]" },
              { id: "long", label: t("memories.tierLongLabel"), dot: "bg-[#3cb584]" },
            ] as const
          ).map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                setTierFilter(item.id);
                setSelectedIds([]);
              }}
              className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium ${
                tierFilter === item.id
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border bg-card text-muted-foreground"
              }`}
            >
              {item.dot && <span className={`size-1.5 rounded-full ${item.dot}`} />}
              {item.label}
            </button>
          ))}
          <div className="mx-0.5 h-3.5 w-px shrink-0 bg-border" />
          {statusOptions.map((st) => (
            <button
              key={st.id}
              type="button"
              onClick={() => {
                setViewFilter(st.id);
                setSelectedIds([]);
              }}
              className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-medium ${
                viewFilter === st.id
                  ? "bg-accent text-accent-foreground"
                  : "text-muted-foreground"
              }`}
            >
              {st.label}
            </button>
          ))}
        </div>
        <div className="relative">
          <Search className="pointer-events-none absolute top-2.5 left-3 size-3.5 text-muted-foreground" />
          <Input
            placeholder={t("memories.filterPlaceholder")}
            className="h-8.5 rounded-xl bg-card pl-8.5 text-xs"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
        </div>
      </div>

      {/* Clean Memory Cards Canvas */}
      <div className="flex-1 overflow-y-auto px-4 py-5 pb-24 sm:px-7 sm:py-6">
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
            <Button size="sm" className="mt-5 rounded-xl px-4" onClick={openCreateDialog}>
              <Plus className="size-3.5" />
              {t("memories.createFirst")}
            </Button>
          </div>
        ) : (
          <div className="mx-auto grid max-w-5xl gap-3.5 sm:grid-cols-2 xl:grid-cols-3">
            <AnimatePresence mode="popLayout">
            {memories.map((m, idx) => {
              const meta = tierMeta[m.tier];
              const isSelected = selectedIds.includes(m.id);
              const isHighlighted = highlightId === m.id;
              return (
                <motion.article
                  key={m.id}
                  layout
                  initial={{ opacity: 0, y: 22, scale: 0.94 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, scale: 0.92, y: -8 }}
                  whileHover={{ y: -5, scale: 1.015 }}
                  transition={{ ...SPRING_GENTLE, delay: Math.min(idx * 0.055, 0.3) }}
                  className={`glass-card group flex flex-col justify-between rounded-[18px] p-4.5 transition-colors ${
                    isSelected
                      ? "border-primary ring-2 ring-primary/25"
                      : isHighlighted
                        ? "border-primary ring-2 ring-primary/20"
                        : "hover:border-primary/45"
                  }`}
                >
                  <div className="space-y-3">
                    {/* Header row */}
                    <div className="flex items-start gap-2.5">
                      {m.status === "active" && m.tier !== "long" && (
                        <Checkbox
                          checked={isSelected}
                          onCheckedChange={() => toggleSelect(m.id)}
                          className="mt-0.5"
                        />
                      )}
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${meta.badgeClass}`}
                          >
                            <span className={`size-1.5 rounded-full ${meta.dotClass}`} />
                            {meta.shortLabel}
                          </span>

                          <SimpleTooltip
                            content={t("memories.importanceTooltip", { value: m.importance })}
                          >
                            <span className="inline-flex items-center gap-0.5 px-1">
                              {[1, 2, 3, 4, 5].map((dot) => (
                                <span
                                  key={dot}
                                  className={`size-1.5 rounded-full ${
                                    dot <= m.importance ? "bg-primary" : "bg-muted"
                                  }`}
                                />
                              ))}
                            </span>
                          </SimpleTooltip>

                          {m.source_type === "mcp" ? (
                            <span className="ml-auto inline-flex items-center gap-1 rounded-full bg-accent px-2 py-0.5 text-[10.5px] font-medium text-accent-foreground">
                              <Bot className="size-2.5" />
                              {m.source_label || t("common.ai")}
                            </span>
                          ) : (
                            <span className="ml-auto inline-flex items-center gap-1 rounded-full bg-muted/80 px-2 py-0.5 text-[10.5px] text-muted-foreground">
                              <UserIcon className="size-2.5" />
                              {t("common.human")}
                            </span>
                          )}
                        </div>

                        {m.summary && (
                          <h3 className="mt-2.5 text-sm font-semibold leading-snug text-foreground">
                            {m.summary}
                          </h3>
                        )}
                      </div>
                    </div>

                    {/* Content */}
                    <p className="whitespace-pre-wrap text-[13px] leading-6 text-muted-foreground">
                      {m.content}
                    </p>

                    {/* Tags & Relations */}
                    {(m.tags.length > 0 ||
                      m.promoted_from_ids.length > 0 ||
                      m.linked_note_id ||
                      m.is_expired) && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                        {m.is_expired && (
                          <Badge variant="destructive" className="rounded-full px-2 py-0 text-[10px]">
                            {t("memories.expiredBadge")}
                          </Badge>
                        )}
                        {m.tags.map((tag) => (
                          <span
                            key={tag}
                            className="rounded-md bg-muted/80 px-2 py-0.5 text-[11px] text-muted-foreground"
                          >
                            #{tag}
                          </span>
                        ))}
                        {m.promoted_from_ids.length > 0 && (
                          <span className="inline-flex items-center gap-1 rounded-full border border-border bg-card px-2 py-0.5 text-[10px] text-muted-foreground">
                            <GitBranch className="size-2.5" />
                            {t("memories.promotedFrom", { count: m.promoted_from_ids.length })}
                          </span>
                        )}
                        {m.linked_note_id && (
                          <button
                            type="button"
                            onClick={() => navigate(`/notes?id=${m.linked_note_id}`)}
                            className="inline-flex items-center gap-1 rounded-full bg-accent px-2 py-0.5 text-[10.5px] font-medium text-accent-foreground hover:bg-primary/20"
                          >
                            <FileText className="size-2.5" />
                            {t("memories.linkedNote")}
                          </button>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Card Footer */}
                  <div className="mt-4 flex items-center justify-between border-t border-border/60 pt-3 text-[11px] text-muted-foreground">
                    <div className="flex flex-wrap items-center gap-2">
                      <span>{dayjs(m.updated_at).format("MM-DD HH:mm")}</span>
                      {m.expires_at && (
                        <span className="inline-flex items-center gap-1">
                          <Clock className="size-3" />
                          {dayjs(m.expires_at).format("MM-DD")}
                        </span>
                      )}
                      {m.access_count > 0 && (
                        <span>{t("memories.accessHits", { count: m.access_count })}</span>
                      )}
                    </div>

                    <div className="flex items-center gap-0.5">
                      {m.status === "active" && m.tier !== "long" && (
                        <button
                          type="button"
                          onClick={() => openPromoteDialog([m.id])}
                          className="inline-flex items-center gap-0.5 rounded-full bg-accent px-2.5 py-1 text-[11px] font-semibold text-accent-foreground transition-colors hover:bg-primary/20"
                        >
                          {t("memories.promoteButton")}
                          <ArrowUpRight className="size-3" />
                        </button>
                      )}
                      <SimpleTooltip content={t("common.edit")}>
                        <Button
                          variant="ghost"
                          size="icon-xs"
                          className="rounded-lg"
                          onClick={() => openEditDialog(m)}
                        >
                          <Pencil className="size-3" />
                        </Button>
                      </SimpleTooltip>
                      {m.status === "active" && (
                        <SimpleTooltip content={t("memories.archiveTooltip")}>
                          <Button
                            variant="ghost"
                            size="icon-xs"
                            className="rounded-lg"
                            onClick={() => void handleArchive(m)}
                          >
                            <Archive className="size-3" />
                          </Button>
                        </SimpleTooltip>
                      )}
                      <SimpleTooltip content={t("notes.moveToTrash")}>
                        <Button
                          variant="ghost"
                          size="icon-xs"
                          className="rounded-lg hover:bg-destructive/10 hover:text-destructive"
                          onClick={() => void handleDelete(m)}
                        >
                          <Trash2 className="size-3" />
                        </Button>
                      </SimpleTooltip>
                    </div>
                  </div>
                </motion.article>
              );
            })}
            </AnimatePresence>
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

      {/* Create / Edit Dialog */}
      <Dialog open={editorOpen} onOpenChange={setEditorOpen}>
        <DialogContent className="max-h-[90dvh] overflow-y-auto rounded-2xl sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>
              {editingMemory ? t("memories.editDialogTitle") : t("memories.createDialogTitle")}
            </DialogTitle>
            <DialogDescription>{t("memories.editorDialogDesc")}</DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
            <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label className="text-xs">{t("memories.tierLabel")}</Label>
                <div className="grid grid-cols-3 gap-1 rounded-xl bg-secondary p-1">
                  {(["short", "mid", "long"] as const).map((tier) => (
                    <button
                      key={tier}
                      type="button"
                      onClick={() => {
                        setFormTier(tier);
                        if (!editingMemory) {
                          setFormTtlDays(tier === "short" ? "7" : "");
                        }
                      }}
                      className={`rounded-lg py-1.5 text-xs font-medium transition-all ${
                        formTier === tier
                          ? "bg-card text-foreground shadow-2xs"
                          : "text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {tierMeta[tier].shortLabel}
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
                      onClick={() => setFormImportance(n)}
                      className={`rounded-lg py-1.5 text-xs font-semibold transition-all ${
                        formImportance === n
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

            <div className="space-y-1.5">
              <Label className="text-xs">{t("memories.summaryLabel")}</Label>
              <Input
                value={formSummary}
                onChange={(e) => setFormSummary(e.target.value)}
                placeholder={t("memories.summaryPlaceholder")}
                className="h-9.5 rounded-xl bg-secondary"
              />
            </div>

            <div className="space-y-1.5">
              <Label className="text-xs">{t("memories.contentLabel")}</Label>
              <Textarea
                rows={4}
                value={formContent}
                onChange={(e) => setFormContent(e.target.value)}
                placeholder={t("memories.contentPlaceholder")}
                className="rounded-xl bg-secondary"
              />
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label className="text-xs">{t("memories.tagsLabel")}</Label>
                <Input
                  value={formTags}
                  onChange={(e) => setFormTags(e.target.value)}
                  placeholder="preference, coding"
                  className="h-9.5 rounded-xl bg-secondary"
                />
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs">{t("memories.ttlLabel")}</Label>
                <Input
                  type="number"
                  min={0}
                  max={3650}
                  value={formTtlDays}
                  onChange={(e) => setFormTtlDays(e.target.value)}
                  placeholder={
                    formTier === "short"
                      ? t("memories.ttlShortPlaceholder")
                      : t("memories.ttlDefaultPlaceholder")
                  }
                  className="h-9.5 rounded-xl bg-secondary"
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <Label className="text-xs">{t("memories.linkedNoteLabel")}</Label>
              <Select
                value={formLinkedNoteId || "__none__"}
                onValueChange={(val) =>
                  setFormLinkedNoteId(!val || val === "__none__" ? "" : String(val))
                }
              >
                <SelectTrigger className="h-9.5 w-full rounded-xl bg-secondary text-xs">
                  <SelectValue placeholder={t("memories.linkedNoteNone")}>
                    {(value) => {
                      if (!value || value === "__none__") return t("memories.linkedNoteNone");
                      return (
                        notes.find((n) => n.id === value)?.title || t("memories.linkedNoteSelected")
                      );
                    }}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent align="start" alignItemWithTrigger={false}>
                  <SelectItem value="__none__">{t("memories.linkedNoteNone")}</SelectItem>
                  {notes.map((n) => (
                    <SelectItem key={n.id} value={n.id}>
                      {n.title}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" className="rounded-xl" onClick={() => setEditorOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              className="rounded-xl"
              disabled={submitting || !formContent.trim()}
              onClick={() => void handleSaveMemory()}
            >
              {submitting ? t("common.saving") : t("common.save")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Promote / Distill Dialog */}
      <Dialog open={promoteOpen} onOpenChange={setPromoteOpen}>
        <DialogContent className="max-h-[90dvh] overflow-y-auto rounded-2xl sm:max-w-lg">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Sparkles className="size-4 text-primary" />
              {t("memories.promoteDialogTitle", { count: promoteSourceIds.length })}
            </DialogTitle>
            <DialogDescription>{t("memories.promoteDialogDesc")}</DialogDescription>
          </DialogHeader>
          <div className="space-y-3.5">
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
            <div className="space-y-1.5">
              <Label className="text-xs">{t("memories.promoteSummaryLabel")}</Label>
              <Input
                value={promoteSummary}
                onChange={(e) => setPromoteSummary(e.target.value)}
                placeholder={t("memories.promoteSummaryPlaceholder")}
                className="h-9.5 rounded-xl bg-secondary"
              />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs">{t("memories.promoteContentLabel")}</Label>
              <Textarea
                rows={5}
                value={promoteContent}
                onChange={(e) => setPromoteContent(e.target.value)}
                placeholder={t("memories.promoteContentPlaceholder")}
                className="rounded-xl bg-secondary"
              />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs">{t("memories.tagsLabel")}</Label>
              <Input
                value={promoteTags}
                onChange={(e) => setPromoteTags(e.target.value)}
                className="h-9.5 rounded-xl bg-secondary"
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" className="rounded-xl" onClick={() => setPromoteOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              className="rounded-xl"
              disabled={submitting || !promoteContent.trim()}
              onClick={() => void handleConfirmPromote()}
            >
              {submitting ? t("memories.promoting") : t("memories.confirmPromote")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
