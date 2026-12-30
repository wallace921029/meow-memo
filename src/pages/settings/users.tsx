import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Crown,
  HardDrive,
  Infinity as InfinityIcon,
  Mail,
  Search,
  Users,
  X,
} from "lucide-react";
import { cn } from "cn";
import { api, getApiError } from "@/lib/api";
import { useAuth } from "@/context/auth-context";
import { USER_LEVELS, formatBytes, getUserLevelMeta } from "@/lib/user-levels";
import { Button } from "@/components/ui/button";
import { CatAvatar } from "@/components/ui/cat-avatar";
import { Input } from "@/components/ui/input";
import {
  Pagination,
  PaginationContent,
  PaginationEllipsis,
  PaginationItem,
  PaginationLink,
  PaginationNext,
  PaginationPrevious,
} from "@/components/ui/pagination";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { CatPawLevelIcon } from "@/components/settings/cat-paw-icon";
import { UserLevelBadge } from "@/components/settings/user-level-badge";
import type { AdminUserItem, AdminUsersPage, AdminUsersSummary } from "@/types/api";

const PAGE_SIZE = 10;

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

function getStorageDisplay(u: AdminUserItem) {
  const levelMeta = getUserLevelMeta(u.level);
  const isUnlimited = Boolean(levelMeta.isUnlimited || u.storage_quota_bytes === null);
  const quota = !isUnlimited ? u.storage_quota_bytes || levelMeta.quotaBytes || 1 : 0;
  const ratio = !isUnlimited && quota > 0 ? Math.min(100, (u.storage_used_bytes / quota) * 100) : 0;
  const barWidth = isUnlimited ? 100 : u.storage_used_bytes > 0 ? Math.max(3, ratio) : 0;
  const barTone = isUnlimited
    ? "bg-gradient-to-r from-amber-400/90 via-yellow-300/90 to-amber-500/90"
    : ratio >= 95
      ? "bg-rose-500"
      : ratio >= 80
        ? "bg-amber-500"
        : "bg-primary";
  return { levelMeta, isUnlimited, barWidth, barTone };
}

export default function UsersAdminPage() {
  const { t } = useTranslation();
  const { user: currentUser, refreshMe } = useAuth();

  const [users, setUsers] = useState<AdminUserItem[]>([]);
  const [total, setTotal] = useState(0);
  const [summary, setSummary] = useState<AdminUsersSummary>({
    total_users: 0,
    total_storage_bytes: 0,
    unlimited_users: 0,
  });
  const [loading, setLoading] = useState(true);
  const [updatingUserId, setUpdatingUserId] = useState<string | null>(null);
  const [selectedUserId, setSelectedUserId] = useState<string | null>(null);

  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [levelFilter, setLevelFilter] = useState<string>("all");
  const [page, setPage] = useState(1);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(query.trim());
      setPage(1);
    }, 220);
    return () => window.clearTimeout(timer);
  }, [query]);

  const loadUsers = useCallback(async () => {
    setLoading(true);
    try {
      const params: Record<string, string | number> = {
        limit: PAGE_SIZE,
        offset: (page - 1) * PAGE_SIZE,
      };
      if (debouncedQuery) params.q = debouncedQuery;
      if (levelFilter !== "all") params.level = Number(levelFilter);

      const res = await api.get<AdminUsersPage>("/admin/users", { params });
      setUsers(res.data.items);
      setTotal(res.data.total);
      setSummary(res.data.summary);
    } catch (err) {
      toast.add({ title: getApiError(err, t("common.requestFailed")), type: "error" });
    } finally {
      setLoading(false);
    }
  }, [page, debouncedQuery, levelFilter, t]);

  useEffect(() => {
    void loadUsers();
  }, [loadUsers]);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const paginationPages = getPaginationPages(page, totalPages);
  const selectedUser = selectedUserId
    ? users.find((item) => item.id === selectedUserId) ?? null
    : null;

  const handleUpdateUserLevel = async (targetUser: AdminUserItem, nextLevel: number) => {
    if (updatingUserId || targetUser.level === nextLevel) return;
    setUpdatingUserId(targetUser.id);
    try {
      const res = await api.patch<AdminUserItem>(`/admin/users/${targetUser.id}/level`, {
        level: nextLevel,
      });
      if (currentUser?.id === res.data.id) {
        await refreshMe();
      }
      toast.add({ title: t("levels.adminUpdatedToast"), type: "success" });
      await loadUsers();
    } catch (err) {
      toast.add({ title: getApiError(err, t("levels.adminUpdateFailed")), type: "error" });
    } finally {
      setUpdatingUserId(null);
    }
  };

  return (
    <div className="space-y-4 sm:space-y-5">
      {/* Desktop Header (mobile already renders the title in the top navigation bar) */}
      <div className="hidden border-b border-border/60 pb-4 md:block">
        <h2 className="flex items-center gap-2 text-base font-semibold">
          <Users className="size-4 text-primary" />
          {t("levels.adminUsersTitle")}
        </h2>
        <p className="mt-1 text-xs leading-5 text-muted-foreground">
          {t("levels.adminUsersDesc")}
        </p>
      </div>
      <p className="text-xs leading-5 text-muted-foreground md:hidden">
        {t("levels.adminUsersDesc")}
      </p>

      {/* Summary Stats */}
      <div className="grid grid-cols-3 gap-2 sm:gap-3">
        <div className="flex flex-col justify-between rounded-2xl border border-border/70 bg-card/80 p-3 sm:p-3.5">
          <div className="flex items-center gap-1 text-[11px] text-muted-foreground sm:gap-1.5">
            <Users className="size-3 shrink-0 text-primary sm:size-3.5" />
            <span className="truncate">{t("levels.adminTotalUsers")}</span>
          </div>
          <div className="mt-1.5 font-mono text-base font-bold tabular-nums sm:mt-1 sm:text-lg">
            {summary.total_users}
          </div>
        </div>
        <div className="flex flex-col justify-between rounded-2xl border border-border/70 bg-card/80 p-3 sm:p-3.5">
          <div className="flex items-center gap-1 text-[11px] text-muted-foreground sm:gap-1.5">
            <HardDrive className="size-3 shrink-0 text-primary sm:size-3.5" />
            <span className="truncate">{t("levels.adminTotalStorage")}</span>
          </div>
          <div className="mt-1.5 truncate font-mono text-base font-bold tabular-nums sm:mt-1 sm:text-lg">
            {formatBytes(summary.total_storage_bytes)}
          </div>
        </div>
        <div className="flex flex-col justify-between rounded-2xl border border-amber-400/30 bg-gradient-to-br from-amber-400/[0.09] to-yellow-300/[0.04] p-3 sm:p-3.5">
          <div className="flex items-center gap-1 text-[11px] text-muted-foreground sm:gap-1.5">
            <InfinityIcon className="size-3 shrink-0 text-amber-500 dark:text-amber-300 sm:size-3.5" />
            <span className="truncate sm:hidden">{t("levels.adminUnlimitedUsersShort")}</span>
            <span className="hidden truncate sm:inline">{t("levels.adminUnlimitedUsers")}</span>
          </div>
          <div className="mt-1.5 font-mono text-base font-bold tabular-nums sm:mt-1 sm:text-lg">
            {summary.unlimited_users}
          </div>
        </div>
      </div>

      {/* Search + Level Filter */}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("levels.adminSearchPlaceholder")}
            className="h-10 rounded-xl bg-secondary/70 pr-8 pl-9 text-xs sm:h-9.5"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery("")}
              className="absolute top-1/2 right-2.5 -translate-y-1/2 text-muted-foreground hover:text-foreground"
            >
              <X className="size-3.5" />
            </button>
          )}
        </div>

        <Select
          value={levelFilter}
          onValueChange={(v) => {
            setLevelFilter(v || "all");
            setPage(1);
          }}
        >
          <SelectTrigger className="h-10 w-full rounded-xl bg-secondary/70 px-3 text-xs sm:h-9.5 sm:w-44">
            <SelectValue>
              {levelFilter === "all" ? (
                t("levels.adminFilterAll")
              ) : (
                <UserLevelBadge level={Number(levelFilter)} size="xs" />
              )}
            </SelectValue>
          </SelectTrigger>
          <SelectContent align="end">
            <SelectItem value="all">{t("levels.adminFilterAll")}</SelectItem>
            {USER_LEVELS.map((tier) => (
              <SelectItem key={tier.level} value={String(tier.level)}>
                <span className="flex items-center gap-2">
                  <CatPawLevelIcon level={tier.level} className="h-4" />
                  <span>
                    Lv.{tier.level} {t(tier.nameKey)}
                  </span>
                  <span className="font-mono text-[10.5px] text-muted-foreground">
                    {tier.isUnlimited ? t("levels.unlimited") : `${tier.quotaGb} GB`}
                  </span>
                </span>
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {/* Users Container: Mobile Card List (< md) + Desktop Data Table (>= md) */}
      <div className="overflow-hidden rounded-2xl border border-border/70 bg-card/80">
        {/* Mobile Card List */}
        <div className="md:hidden">
          {loading ? (
            <div className="py-12 text-center text-xs text-muted-foreground">
              {t("common.loading")}
            </div>
          ) : users.length === 0 ? (
            <div className="py-12 text-center text-xs text-muted-foreground">
              {t("levels.adminEmptySearch")}
            </div>
          ) : (
            <div className="divide-y divide-border/50">
              {users.map((u) => {
                const displayName = u.nickname || u.username;
                const { levelMeta, isUnlimited, barWidth, barTone } = getStorageDisplay(u);

                return (
                  <button
                    key={u.id}
                    type="button"
                    onClick={() => setSelectedUserId(u.id)}
                    className="flex w-full flex-col gap-2.5 px-3.5 py-3.5 text-left transition-colors active:bg-accent/60"
                  >
                    {/* Top Row: Avatar + Identity + Level Badge */}
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex min-w-0 items-center gap-2.5">
                        <CatAvatar preset={u.avatar} className="size-9 shrink-0" />
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            <span className="truncate text-[13.5px] font-semibold text-foreground">
                              {displayName}
                            </span>
                            {u.is_superadmin && (
                              <span className="inline-flex size-4 shrink-0 items-center justify-center rounded-full bg-primary/12 text-primary">
                                <Crown className="size-2.5" />
                              </span>
                            )}
                          </div>
                          <div className="mt-0.5 flex items-center gap-1.5 font-mono text-[11px] text-muted-foreground">
                            <span>{u.public_id}</span>
                            <span className="opacity-45">·</span>
                            <span className="truncate font-sans">@{u.username}</span>
                          </div>
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-1 pt-0.5">
                        <UserLevelBadge level={u.level} size="xs" />
                        <ChevronRight className="size-4 text-muted-foreground/55" />
                      </div>
                    </div>

                    {/* Storage Progress */}
                    <div className="space-y-1.5 rounded-xl bg-secondary/45 px-3 py-2">
                      <div className="flex items-center justify-between gap-2 font-mono text-[11px] tabular-nums">
                        <span className="font-medium text-foreground">
                          {formatBytes(u.storage_used_bytes)}
                        </span>
                        {isUnlimited ? (
                          <span className="inline-flex items-center gap-0.5 text-amber-600 dark:text-amber-300">
                            <InfinityIcon className="size-3" />
                            <span>{t("levels.unlimited")}</span>
                          </span>
                        ) : (
                          <span className="text-muted-foreground">
                            / {levelMeta.quotaGb} GB
                          </span>
                        )}
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-foreground/[0.08]">
                        <div
                          className={`h-full rounded-full transition-all ${barTone}`}
                          style={{ width: `${barWidth}%` }}
                        />
                      </div>
                    </div>

                    {/* Footer Meta: Email + Joined Date */}
                    <div className="flex items-center justify-between gap-3 text-[11px] text-muted-foreground">
                      <span className="flex min-w-0 items-center gap-1 truncate">
                        <Mail className="size-3 shrink-0 opacity-65" />
                        <span className="truncate">{u.email}</span>
                      </span>
                      <span className="shrink-0 font-mono tabular-nums">
                        {dayjs(u.created_at).format("YYYY-MM-DD")}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Desktop Data Table */}
        <div className="hidden md:block">
          <Table>
            <TableHeader>
              <TableRow className="border-border/60 bg-secondary/45 hover:bg-secondary/45">
                <TableHead className="px-4 text-xs text-muted-foreground">
                  {t("levels.colUser")}
                </TableHead>
                <TableHead className="px-3 text-xs text-muted-foreground">
                  {t("levels.colEmail")}
                </TableHead>
                <TableHead className="px-3 text-xs text-muted-foreground">
                  {t("levels.colStorage")}
                </TableHead>
                <TableHead className="px-3 text-xs text-muted-foreground">
                  {t("levels.colLevel")}
                </TableHead>
                <TableHead className="px-4 text-right text-xs text-muted-foreground">
                  {t("levels.colJoined")}
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {loading ? (
                <TableRow className="hover:bg-transparent">
                  <TableCell
                    colSpan={5}
                    className="py-12 text-center text-xs text-muted-foreground"
                  >
                    {t("common.loading")}
                  </TableCell>
                </TableRow>
              ) : users.length === 0 ? (
                <TableRow className="hover:bg-transparent">
                  <TableCell
                    colSpan={5}
                    className="py-12 text-center text-xs text-muted-foreground"
                  >
                    {t("levels.adminEmptySearch")}
                  </TableCell>
                </TableRow>
              ) : (
                users.map((u) => {
                  const displayName = u.nickname || u.username;
                  const { levelMeta, isUnlimited, barWidth, barTone } = getStorageDisplay(u);

                  const breakdownTooltip = [
                    `${t("nav.notes")}: ${formatBytes(u.breakdown.notes_bytes)}`,
                    `${t("nav.todos")}: ${formatBytes(u.breakdown.todos_bytes)}`,
                    `${t("nav.tasks")}: ${formatBytes(u.breakdown.tasks_bytes)}`,
                    `${t("nav.memories")}: ${formatBytes(u.breakdown.memories_bytes)}`,
                    `${t("levels.breakdownEmbeddings")}: ${formatBytes(u.breakdown.embeddings_bytes)}`,
                  ].join(" · ");

                  return (
                    <TableRow key={u.id} className="border-border/50">
                      {/* User */}
                      <TableCell className="px-4 py-3">
                        <div className="flex items-center gap-2.5">
                          <CatAvatar preset={u.avatar} className="size-8 shrink-0" />
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5">
                              <span className="max-w-36 truncate text-xs font-semibold text-foreground">
                                {displayName}
                              </span>
                              {u.is_superadmin && (
                                <SimpleTooltip content={t("common.superadmin")}>
                                  <span className="inline-flex size-4 items-center justify-center rounded-full bg-primary/12 text-primary">
                                    <Crown className="size-2.5" />
                                  </span>
                                </SimpleTooltip>
                              )}
                            </div>
                            <div className="mt-0.5 flex items-center gap-1.5 font-mono text-[11px] text-muted-foreground">
                              <span>{u.public_id}</span>
                              <span className="opacity-45">·</span>
                              <span className="font-sans">@{u.username}</span>
                            </div>
                          </div>
                        </div>
                      </TableCell>

                      {/* Email */}
                      <TableCell className="px-3 py-3 text-xs text-muted-foreground">
                        <span className="block max-w-44 truncate">{u.email}</span>
                      </TableCell>

                      {/* Storage Usage (hover for 5-module breakdown) */}
                      <TableCell className="px-3 py-3">
                        <SimpleTooltip content={breakdownTooltip} side="top">
                          <div className="w-40 cursor-default space-y-1.5">
                            <div className="flex items-center justify-between gap-2 font-mono text-[11px] tabular-nums">
                              <span className="font-medium text-foreground">
                                {formatBytes(u.storage_used_bytes)}
                              </span>
                              {isUnlimited ? (
                                <span className="inline-flex items-center gap-0.5 text-amber-600 dark:text-amber-300">
                                  <InfinityIcon className="size-3" />
                                  <span>{t("levels.unlimited")}</span>
                                </span>
                              ) : (
                                <span className="text-muted-foreground">
                                  / {levelMeta.quotaGb} GB
                                </span>
                              )}
                            </div>
                            <div className="h-1.5 w-full overflow-hidden rounded-full bg-foreground/[0.08]">
                              <div
                                className={`h-full rounded-full transition-all ${barTone}`}
                                style={{ width: `${barWidth}%` }}
                              />
                            </div>
                          </div>
                        </SimpleTooltip>
                      </TableCell>

                      {/* Level Selector */}
                      <TableCell className="px-3 py-3">
                        <Select
                          value={String(u.level)}
                          disabled={updatingUserId === u.id}
                          onValueChange={(val) => {
                            const parsed = Number(val);
                            if (parsed >= 1 && parsed <= 6) {
                              void handleUpdateUserLevel(u, parsed);
                            }
                          }}
                        >
                          <SelectTrigger className="h-8.5 w-44 rounded-xl bg-secondary px-2 text-xs">
                            <SelectValue>
                              <UserLevelBadge level={u.level} size="xs" />
                            </SelectValue>
                          </SelectTrigger>
                          <SelectContent align="end">
                            {USER_LEVELS.map((tier) => (
                              <SelectItem key={tier.level} value={String(tier.level)}>
                                <span className="flex items-center gap-2">
                                  <CatPawLevelIcon level={tier.level} className="h-4" />
                                  <span>
                                    Lv.{tier.level} {t(tier.nameKey)}
                                  </span>
                                  <span className="font-mono text-[10.5px] text-muted-foreground">
                                    {tier.isHidden
                                      ? `${t("levels.hiddenTierBadge")} · ${t("levels.unlimited")}`
                                      : `${tier.quotaGb} GB`}
                                  </span>
                                </span>
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </TableCell>

                      {/* Joined Date */}
                      <TableCell className="px-4 py-3 text-right font-mono text-[11.5px] text-muted-foreground tabular-nums">
                        {dayjs(u.created_at).format("YYYY-MM-DD")}
                      </TableCell>
                    </TableRow>
                  );
                })
              )}
            </TableBody>
          </Table>
        </div>

        {/* Pagination Footer */}
        {!loading && total > 0 && (
          <div className="flex flex-col items-center justify-between gap-2.5 border-t border-border/60 bg-secondary/25 px-3.5 py-3 sm:flex-row sm:px-4">
            <span className="text-center text-xs text-muted-foreground tabular-nums sm:text-left">
              {t("levels.paginationRange", {
                start: (page - 1) * PAGE_SIZE + 1,
                end: Math.min(page * PAGE_SIZE, total),
                total,
              })}
            </span>

            {totalPages > 1 && (
              <>
                {/* Compact Mobile Pagination */}
                <div className="flex w-full items-center justify-between gap-2 sm:hidden">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    className="h-9 rounded-xl px-3 text-xs"
                  >
                    <ChevronLeft className="mr-1 size-3.5" />
                    {t("todos.paginationPrev")}
                  </Button>
                  <span className="font-mono text-xs text-muted-foreground tabular-nums">
                    {t("levels.pageIndicator", { page, total: totalPages })}
                  </span>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={page >= totalPages}
                    onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                    className="h-9 rounded-xl px-3 text-xs"
                  >
                    {t("todos.paginationNext")}
                    <ChevronRight className="ml-1 size-3.5" />
                  </Button>
                </div>

                {/* Desktop Pagination */}
                <Pagination className="mx-0 hidden w-auto sm:flex">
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
                          if (page > 1) setPage(page - 1);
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
                              setPage(p);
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
                          if (page < totalPages) setPage(page + 1);
                        }}
                      />
                    </PaginationItem>
                  </PaginationContent>
                </Pagination>
              </>
            )}
          </div>
        )}
      </div>

      {/* Mobile User Detail & Tier Bottom Sheet */}
      <Sheet
        open={Boolean(selectedUser)}
        onOpenChange={(open) => {
          if (!open) setSelectedUserId(null);
        }}
      >
        <SheetContent
          side="bottom"
          className="glass-popover flex max-h-[88dvh] flex-col gap-0 overflow-hidden rounded-t-[24px] border-t border-border/70 p-0"
        >
          {/* Grabber Pill */}
          <div className="flex shrink-0 justify-center pt-2.5 pb-1">
            <span className="h-1 w-10 rounded-full bg-muted-foreground/30" />
          </div>

          {selectedUser &&
            (() => {
              const displayName = selectedUser.nickname || selectedUser.username;
              const { levelMeta, isUnlimited, barWidth, barTone } = getStorageDisplay(selectedUser);
              const breakdownItems = [
                { key: "notes", label: t("nav.notes"), bytes: selectedUser.breakdown.notes_bytes },
                { key: "todos", label: t("nav.todos"), bytes: selectedUser.breakdown.todos_bytes },
                { key: "tasks", label: t("nav.tasks"), bytes: selectedUser.breakdown.tasks_bytes },
                {
                  key: "memories",
                  label: t("nav.memories"),
                  bytes: selectedUser.breakdown.memories_bytes,
                },
                {
                  key: "embeddings",
                  label: t("levels.breakdownEmbeddings"),
                  bytes: selectedUser.breakdown.embeddings_bytes,
                },
              ];

              return (
                <>
                  <SheetHeader className="shrink-0 border-b border-border/60 px-4 pt-1.5 pb-3.5 pr-11 text-left">
                    <div className="flex items-center gap-3">
                      <CatAvatar preset={selectedUser.avatar} className="size-10 shrink-0" />
                      <div className="min-w-0">
                        <SheetTitle className="flex items-center gap-1.5 text-[15px] font-semibold">
                          <span className="truncate">{displayName}</span>
                          {selectedUser.is_superadmin && (
                            <span className="inline-flex size-4 shrink-0 items-center justify-center rounded-full bg-primary/12 text-primary">
                              <Crown className="size-2.5" />
                            </span>
                          )}
                        </SheetTitle>
                        <SheetDescription className="mt-0.5 truncate text-xs">
                          <span className="font-mono">{selectedUser.public_id}</span> · @
                          {selectedUser.username} · {selectedUser.email}
                        </SheetDescription>
                      </div>
                    </div>
                  </SheetHeader>

                  <div className="min-h-0 flex-1 space-y-5 overflow-y-auto overscroll-contain px-4 pt-4 pb-[calc(1.5rem+env(safe-area-inset-bottom))]">
                    {/* Storage Summary & 5-Module Breakdown */}
                    <section className="space-y-3">
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-medium text-foreground">
                          {t("levels.storageBreakdownTitle")}
                        </span>
                        <span className="font-mono text-[11px] text-muted-foreground tabular-nums">
                          {t("levels.joinedOn", {
                            date: dayjs(selectedUser.created_at).format("YYYY-MM-DD"),
                          })}
                        </span>
                      </div>

                      <div className="space-y-1.5 rounded-2xl border border-border/60 bg-secondary/40 p-3">
                        <div className="flex items-center justify-between gap-2 font-mono text-xs tabular-nums">
                          <span className="font-semibold text-foreground">
                            {formatBytes(selectedUser.storage_used_bytes)}
                          </span>
                          {isUnlimited ? (
                            <span className="inline-flex items-center gap-1 text-amber-600 dark:text-amber-300">
                              <InfinityIcon className="size-3.5" />
                              <span>{t("levels.unlimited")}</span>
                            </span>
                          ) : (
                            <span className="text-muted-foreground">
                              / {levelMeta.quotaGb} GB
                            </span>
                          )}
                        </div>
                        <div className="h-2 w-full overflow-hidden rounded-full bg-foreground/[0.08]">
                          <div
                            className={`h-full rounded-full transition-all ${barTone}`}
                            style={{ width: `${barWidth}%` }}
                          />
                        </div>
                      </div>

                      <div className="grid grid-cols-2 gap-2">
                        {breakdownItems.map((item) => (
                          <div
                            key={item.key}
                            className="flex items-center justify-between rounded-xl border border-border/60 bg-secondary/35 px-3 py-2 text-xs last:col-span-2"
                          >
                            <span className="text-muted-foreground">{item.label}</span>
                            <span className="font-mono font-semibold text-foreground tabular-nums">
                              {formatBytes(item.bytes)}
                            </span>
                          </div>
                        ))}
                      </div>
                    </section>

                    {/* Tier Picker (Lv.1 - Lv.6) */}
                    <section className="space-y-2.5">
                      <div className="text-xs font-medium text-foreground">
                        {t("levels.selectTierTitle")}
                      </div>
                      <div className="space-y-2">
                        {USER_LEVELS.map((tier) => {
                          const isCurrent = selectedUser.level === tier.level;
                          const isBusy = updatingUserId === selectedUser.id;
                          return (
                            <button
                              key={tier.level}
                              type="button"
                              disabled={isBusy}
                              onClick={() => void handleUpdateUserLevel(selectedUser, tier.level)}
                              className={cn(
                                "flex min-h-13 w-full items-center justify-between gap-3 rounded-2xl border px-3.5 py-2.5 text-left transition-colors active:scale-[0.99] disabled:opacity-60",
                                isCurrent
                                  ? tier.isHidden
                                    ? "border-amber-400/50 bg-gradient-to-r from-amber-400/14 via-yellow-300/10 to-amber-500/12"
                                    : "border-primary/55 bg-primary/[0.08]"
                                  : "border-border/60 bg-card/70 active:bg-accent/60",
                              )}
                            >
                              <div className="flex min-w-0 items-center gap-3">
                                <span
                                  className={cn(
                                    "inline-flex size-10 shrink-0 items-center justify-center rounded-xl",
                                    tier.badgeClass,
                                  )}
                                >
                                  <CatPawLevelIcon level={tier.level} className="h-7" />
                                </span>
                                <div className="min-w-0">
                                  <div className="flex items-center gap-1.5 text-[13px] font-semibold text-foreground">
                                    <span>
                                      Lv.{tier.level} {t(tier.nameKey)}
                                    </span>
                                    {tier.isHidden && (
                                      <span className="rounded-full bg-amber-400/20 px-1.5 py-0.5 text-[10px] font-medium text-amber-700 dark:text-amber-200">
                                        {t("levels.hiddenTierBadge")}
                                      </span>
                                    )}
                                  </div>
                                  <div className="font-mono text-[11px] text-muted-foreground">
                                    {tier.isUnlimited
                                      ? t("levels.unlimited")
                                      : `${tier.quotaGb} GB`}
                                  </div>
                                </div>
                              </div>
                              {isCurrent && (
                                <span className="inline-flex size-6 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground">
                                  <Check className="size-3.5" />
                                </span>
                              )}
                            </button>
                          );
                        })}
                      </div>
                    </section>
                  </div>
                </>
              );
            })()}
        </SheetContent>
      </Sheet>
    </div>
  );
}
