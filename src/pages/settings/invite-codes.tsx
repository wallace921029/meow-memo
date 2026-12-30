import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import {
  Check,
  CircleCheck,
  Copy,
  Infinity as InfinityIcon,
  Pencil,
  Plus,
  Search,
  Ticket,
  Trash2,
  UserPlus,
  X,
} from "lucide-react";
import { cn } from "cn";
import { api, getApiError } from "@/lib/api";
import { useCopyText } from "@/hooks/use-copy-text";
import { InviteCodeDialog } from "@/components/settings/invite-code-dialog";
import { SettingsPagination } from "@/components/settings/settings-pagination";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import type { InviteCode, InviteCodesPage, InviteCodesSummary, InviteCodeStatus } from "@/types/api";

const PAGE_SIZE = 10;
// Limits of the list and batch delete endpoints.
const MAX_LIST_LIMIT = 100;
const MAX_DELETE_SIZE = 1000;

const STATUS_META = {
  active: {
    labelKey: "invites.statusActive",
    className: "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300",
  },
  used_up: {
    labelKey: "invites.statusUsedUp",
    className: "bg-amber-500/15 text-amber-700 dark:text-amber-300",
  },
  expired: {
    labelKey: "invites.statusExpired",
    className: "bg-foreground/[0.07] text-muted-foreground",
  },
} as const satisfies Record<InviteCodeStatus, { labelKey: string; className: string }>;

const STATUSES = Object.keys(STATUS_META) as InviteCodeStatus[];

function StatusBadge({ status }: { status: InviteCodeStatus }) {
  const { t } = useTranslation();
  const { labelKey, className } = STATUS_META[status];
  return (
    <span
      className={cn(
        "inline-block shrink-0 rounded-full px-2 py-0.5 text-[10.5px] font-medium whitespace-nowrap",
        className,
      )}
    >
      {t(labelKey)}
    </span>
  );
}

function UsageMeter({ code }: { code: InviteCode }) {
  const { t } = useTranslation();
  const ratio = code.max_uses ? Math.min(100, (code.used_count / code.max_uses) * 100) : 0;
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-2 font-mono text-[11px] tabular-nums">
        <span className="font-medium text-foreground">{code.used_count}</span>
        {code.max_uses ? (
          <span className="text-muted-foreground">/ {code.max_uses}</span>
        ) : (
          <span className="inline-flex items-center gap-0.5 text-muted-foreground">
            <InfinityIcon className="size-3" />
            {t("invites.unlimited")}
          </span>
        )}
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-foreground/[0.08]">
        <div
          className={cn("h-full rounded-full", ratio >= 100 ? "bg-amber-500" : "bg-primary")}
          style={{ width: `${ratio}%` }}
        />
      </div>
    </div>
  );
}

export default function InviteCodesPage() {
  const { t } = useTranslation();
  const { copiedId, copyText } = useCopyText();

  const [codes, setCodes] = useState<InviteCode[]>([]);
  const [total, setTotal] = useState(0);
  const [summary, setSummary] = useState<InviteCodesSummary>({
    total_codes: 0,
    active_codes: 0,
    total_registrations: 0,
  });
  const [loading, setLoading] = useState(true);
  // null until loaded, so the switch does not flash the wrong state.
  const [openRegistration, setOpenRegistration] = useState<boolean | null>(null);
  const [savingRegistration, setSavingRegistration] = useState(false);

  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | InviteCodeStatus>("all");
  const [page, setPage] = useState(1);

  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<InviteCode | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<InviteCode | null>(null);

  // Kept while paging, so codes from several pages can be deleted together.
  const [selectedIds, setSelectedIds] = useState<ReadonlySet<string>>(new Set());
  const [selectingAll, setSelectingAll] = useState(false);
  const [batchConfirmOpen, setBatchConfirmOpen] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(query.trim());
      setPage(1);
      setSelectedIds(new Set());
    }, 220);
    return () => window.clearTimeout(timer);
  }, [query]);

  const filters = useMemo(
    () => ({
      q: debouncedQuery || undefined,
      status: statusFilter === "all" ? undefined : statusFilter,
    }),
    [debouncedQuery, statusFilter],
  );

  const loadCodes = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const { data } = await api.get<InviteCodesPage>("/admin/invite-codes", {
          signal,
          params: {
            limit: PAGE_SIZE,
            offset: (page - 1) * PAGE_SIZE,
            ...filters,
          },
        });
        // The last row of the last page is gone: step back instead of showing an empty page.
        if (data.items.length === 0 && data.total > 0) {
          setPage(Math.ceil(data.total / PAGE_SIZE));
          return;
        }
        setCodes(data.items);
        setTotal(data.total);
        setSummary(data.summary);
        setOpenRegistration(data.open_registration);
        setLoading(false);
      } catch (err) {
        if (signal?.aborted) return;
        toast.add({ title: getApiError(err), type: "error" });
        setLoading(false);
      }
    },
    [page, filters],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadCodes(controller.signal);
    return () => controller.abort();
  }, [loadCodes]);

  const handleRegistrationChange = async (next: boolean) => {
    setSavingRegistration(true);
    try {
      await api.put("/admin/registration", { open_registration: next });
      setOpenRegistration(next);
      toast.add({
        title: t(next ? "invites.openedToast" : "invites.closedToast"),
        type: "success",
      });
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setSavingRegistration(false);
    }
  };

  const openDialog = (code: InviteCode | null) => {
    setEditing(code);
    setDialogOpen(true);
  };

  const handleSaved = () => {
    // New codes are listed first.
    if (editing || page === 1) void loadCodes();
    else setPage(1);
  };

  const select = (ids: string[], selected: boolean) =>
    setSelectedIds((prev) => {
      const next = new Set(prev);
      for (const id of ids) {
        if (selected) next.add(id);
        else next.delete(id);
      }
      return next;
    });

  const selectableTotal = Math.min(total, MAX_DELETE_SIZE);

  const handleSelectAll = async () => {
    setSelectingAll(true);
    try {
      const ids: string[] = [];
      while (ids.length < selectableTotal) {
        const { data } = await api.get<InviteCodesPage>("/admin/invite-codes", {
          params: { ...filters, limit: MAX_LIST_LIMIT, offset: ids.length },
        });
        ids.push(...data.items.map((item) => item.id));
        if (!data.has_more) break;
      }
      setSelectedIds(new Set(ids.slice(0, MAX_DELETE_SIZE)));
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setSelectingAll(false);
    }
  };

  const handleBatchDelete = async () => {
    try {
      const { data } = await api.post<{ deleted: number }>("/admin/invite-codes/delete", {
        ids: [...selectedIds],
      });
      toast.add({ title: t("invites.batchDeletedToast", { count: data.deleted }), type: "info" });
      setSelectedIds(new Set());
      await loadCodes();
    } catch (err) {
      toast.add({ title: getApiError(err, t("invites.deleteFailed")), type: "error" });
    }
  };

  const handleDelete = async (code: InviteCode) => {
    try {
      await api.delete(`/admin/invite-codes/${code.id}`);
      toast.add({ title: t("invites.deletedToast", { code: code.code }), type: "info" });
      select([code.id], false);
      await loadCodes();
    } catch (err) {
      toast.add({ title: getApiError(err, t("invites.deleteFailed")), type: "error" });
    }
  };

  const expiryText = (code: InviteCode) =>
    code.expires_at
      ? dayjs(code.expires_at).format("YYYY-MM-DD HH:mm")
      : t("invites.expiryNever");

  const copyButton = (code: InviteCode) => (
    <Button
      variant="ghost"
      size="icon-sm"
      aria-label={t("invites.copyCode")}
      onClick={() => void copyText(code.id, code.code)}
    >
      {copiedId === code.id ? (
        <Check className="size-3.5 text-emerald-600" />
      ) : (
        <Copy className="size-3.5" />
      )}
    </Button>
  );

  const pageIds = codes.map((code) => code.id);
  const pageSelected = pageIds.length > 0 && pageIds.every((id) => selectedIds.has(id));

  const rowCheckbox = (code: InviteCode) => (
    <Checkbox
      checked={selectedIds.has(code.id)}
      onCheckedChange={(checked) => select([code.id], checked)}
      aria-label={t("invites.selectCode", { code: code.code })}
    />
  );

  const rowActions = (code: InviteCode) => (
    <>
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label={t("common.edit")}
        onClick={() => openDialog(code)}
      >
        <Pencil className="size-3.5" />
      </Button>
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label={t("common.delete")}
        className="text-destructive hover:text-destructive"
        onClick={() => setDeleteTarget(code)}
      >
        <Trash2 className="size-3.5" />
      </Button>
    </>
  );

  const placeholder = loading
    ? t("common.loading")
    : codes.length > 0
      ? null
      : debouncedQuery || statusFilter !== "all"
        ? t("invites.emptySearch")
        : t("invites.empty");

  const stats = [
    { label: t("invites.statTotal"), value: summary.total_codes, icon: Ticket },
    { label: t("invites.statActive"), value: summary.active_codes, icon: CircleCheck },
    { label: t("invites.statRegistrations"), value: summary.total_registrations, icon: UserPlus },
  ];

  return (
    <div className="space-y-4 sm:space-y-5">
      {/* Mobile already renders the title in the top navigation bar */}
      <div className="flex items-center justify-between gap-3 md:border-b md:border-border/60 md:pb-4">
        <div className="min-w-0">
          <h2 className="hidden items-center gap-2 text-base font-semibold md:flex">
            <Ticket className="size-4 text-primary" />
            {t("invites.title")}
          </h2>
          <p className="text-xs leading-5 text-muted-foreground md:mt-1">{t("invites.desc")}</p>
        </div>
        <Button size="sm" className="shrink-0 rounded-xl" onClick={() => openDialog(null)}>
          <Plus className="size-3.5" />
          {t("invites.create")}
        </Button>
      </div>

      <label
        htmlFor="open-registration"
        className="flex cursor-pointer items-center justify-between gap-4 rounded-2xl border border-border/70 bg-card/80 p-3.5"
      >
        <span className="min-w-0">
          <span className="block text-[13px] font-medium">{t("invites.openRegistration")}</span>
          <span
            id="open-registration-hint"
            className="mt-0.5 block text-xs leading-5 text-muted-foreground"
          >
            {t(openRegistration ? "invites.openHint" : "invites.closedHint")}
          </span>
        </span>
        <Switch
          id="open-registration"
          aria-describedby="open-registration-hint"
          checked={openRegistration ?? false}
          disabled={openRegistration === null || savingRegistration}
          onCheckedChange={(checked) => void handleRegistrationChange(checked)}
        />
      </label>

      {/* Summary Stats */}
      <div className="grid grid-cols-3 gap-2 sm:gap-3">
        {stats.map(({ label, value, icon: Icon }) => (
          <div
            key={label}
            className="flex flex-col justify-between rounded-2xl border border-border/70 bg-card/80 p-3 sm:p-3.5"
          >
            <div className="flex items-center gap-1 text-[11px] text-muted-foreground sm:gap-1.5">
              <Icon className="size-3 shrink-0 text-primary sm:size-3.5" />
              <span className="truncate">{label}</span>
            </div>
            <div className="mt-1.5 font-mono text-base font-bold tabular-nums sm:mt-1 sm:text-lg">
              {value}
            </div>
          </div>
        ))}
      </div>

      {/* Search + Status Filter */}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("invites.searchPlaceholder")}
            aria-label={t("invites.searchPlaceholder")}
            className="h-10 rounded-xl bg-secondary/70 pr-8 pl-9 text-xs sm:h-9.5"
          />
          {query && (
            <button
              type="button"
              aria-label={t("invites.clearSearch")}
              onClick={() => setQuery("")}
              className="absolute top-1/2 right-2.5 -translate-y-1/2 text-muted-foreground hover:text-foreground"
            >
              <X className="size-3.5" />
            </button>
          )}
        </div>
        <Select
          value={statusFilter}
          onValueChange={(v) => {
            setStatusFilter(v || "all");
            setPage(1);
            setSelectedIds(new Set());
          }}
        >
          <SelectTrigger
            aria-label={t("invites.colStatus")}
            className="h-10 w-full rounded-xl bg-secondary/70 px-3 text-xs sm:h-9.5 sm:w-36"
          >
            <SelectValue>
              {statusFilter === "all"
                ? t("invites.filterAll")
                : t(STATUS_META[statusFilter].labelKey)}
            </SelectValue>
          </SelectTrigger>
          <SelectContent align="end">
            <SelectItem value="all">{t("invites.filterAll")}</SelectItem>
            {STATUSES.map((status) => (
              <SelectItem key={status} value={status}>
                {t(STATUS_META[status].labelKey)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {/* Card List (< lg, the table does not fit next to the sidebar) + Data Table (>= lg) */}
      <div className="overflow-clip rounded-2xl border border-border/70 bg-card/80">
        <div className="lg:hidden">
          {placeholder ? (
            <div className="px-6 py-12 text-center text-xs text-muted-foreground">{placeholder}</div>
          ) : (
            <div className="divide-y divide-border/50">
              {codes.map((code) => (
                <div key={code.id} className="space-y-2.5 px-3.5 py-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-1">
                      <span className="mr-2 flex">{rowCheckbox(code)}</span>
                      <span className="truncate font-mono text-[13.5px] font-semibold tracking-wide">
                        {code.code}
                      </span>
                      {copyButton(code)}
                    </div>
                    <StatusBadge status={code.status} />
                  </div>
                  {code.note && (
                    <p className="-mt-1.5 truncate text-[11px] text-muted-foreground">{code.note}</p>
                  )}
                  <div className="rounded-xl bg-secondary/45 px-3 py-2">
                    <UsageMeter code={code} />
                  </div>
                  <div className="flex items-center justify-between gap-2 text-[11px] text-muted-foreground">
                    <span className="tabular-nums">
                      {code.expires_at
                        ? t("invites.expiresAt", { time: expiryText(code) })
                        : t("invites.neverExpires")}
                    </span>
                    <span className="-my-1 -mr-1.5 flex shrink-0 items-center">
                      {rowActions(code)}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="hidden lg:block">
          <Table>
            <TableHeader>
              <TableRow className="border-border/60 bg-secondary/45 hover:bg-secondary/45">
                <TableHead className="w-0 pr-0 pl-4">
                  <Checkbox
                    checked={pageSelected}
                    disabled={codes.length === 0}
                    onCheckedChange={(checked) => select(pageIds, checked)}
                    aria-label={t("invites.selectPage")}
                  />
                </TableHead>
                <TableHead className="px-3 text-xs text-muted-foreground">
                  {t("invites.colCode")}
                </TableHead>
                <TableHead className="px-3 text-xs text-muted-foreground">
                  {t("invites.colStatus")}
                </TableHead>
                <TableHead className="px-3 text-xs text-muted-foreground">
                  {t("invites.colUsage")}
                </TableHead>
                <TableHead className="px-3 text-xs text-muted-foreground">
                  {t("invites.colExpiry")}
                </TableHead>
                <TableHead className="hidden px-3 text-xs text-muted-foreground xl:table-cell">
                  {t("invites.colCreated")}
                </TableHead>
                <TableHead className="px-4 text-right text-xs text-muted-foreground">
                  {t("invites.colActions")}
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {placeholder ? (
                <TableRow className="hover:bg-transparent">
                  <TableCell
                    colSpan={7}
                    className="py-12 text-center text-xs text-muted-foreground"
                  >
                    {placeholder}
                  </TableCell>
                </TableRow>
              ) : (
                codes.map((code) => (
                  <TableRow key={code.id} className="border-border/50">
                    <TableCell className="w-0 py-2.5 pr-0 pl-4">{rowCheckbox(code)}</TableCell>
                    <TableCell className="px-3 py-2.5">
                      <div className="flex items-center gap-1">
                        <span className="font-mono text-xs font-semibold tracking-wide">
                          {code.code}
                        </span>
                        {copyButton(code)}
                      </div>
                      {code.note && (
                        <span
                          title={code.note}
                          className="block max-w-44 truncate text-[11px] text-muted-foreground"
                        >
                          {code.note}
                        </span>
                      )}
                    </TableCell>
                    <TableCell className="px-3 py-2.5">
                      <StatusBadge status={code.status} />
                    </TableCell>
                    <TableCell className="px-3 py-2.5">
                      <div className="w-28">
                        <UsageMeter code={code} />
                      </div>
                    </TableCell>
                    <TableCell className="px-3 py-2.5 text-[11.5px] text-muted-foreground tabular-nums">
                      {expiryText(code)}
                    </TableCell>
                    <TableCell className="hidden px-3 py-2.5 text-[11.5px] text-muted-foreground tabular-nums xl:table-cell">
                      {dayjs(code.created_at).format("YYYY-MM-DD")}
                    </TableCell>
                    <TableCell className="px-4 py-2.5">
                      <div className="-mr-1.5 flex justify-end">{rowActions(code)}</div>
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </div>

        {/* Below the rows, so they do not move when the first one is selected. The negative offset
            cancels the bottom padding of the settings scroll area. */}
        {selectedIds.size > 0 && (
          <div className="sticky -bottom-6 z-10 flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-border/60 bg-popover px-3.5 py-2 text-xs md:-bottom-7 lg:px-4">
            <span className="font-medium tabular-nums" aria-live="polite">
              {t("invites.selectedCount", { count: selectedIds.size })}
            </span>
            {selectedIds.size < selectableTotal && (
              <Button
                variant="link"
                size="xs"
                className="px-0"
                disabled={selectingAll}
                onClick={() => void handleSelectAll()}
              >
                {t("invites.selectAllMatching", { count: selectableTotal })}
              </Button>
            )}
            <Button
              variant="link"
              size="xs"
              className="px-0 text-muted-foreground"
              onClick={() => setSelectedIds(new Set())}
            >
              {t("invites.clearSelection")}
            </Button>
            <Button
              variant="destructive"
              size="sm"
              className="ml-auto rounded-xl"
              disabled={selectingAll}
              onClick={() => setBatchConfirmOpen(true)}
            >
              <Trash2 className="size-3.5" />
              {t("invites.batchDelete")}
            </Button>
          </div>
        )}

        {!loading && (
          <SettingsPagination
            page={page}
            pageSize={PAGE_SIZE}
            total={total}
            rangeKey="invites.paginationRange"
            onPageChange={setPage}
          />
        )}
      </div>

      <InviteCodeDialog
        open={dialogOpen}
        code={editing}
        onOpenChange={setDialogOpen}
        onSaved={handleSaved}
      />

      <ConfirmDialog
        open={batchConfirmOpen}
        onOpenChange={setBatchConfirmOpen}
        title={t("invites.batchDeleteConfirmTitle", { count: selectedIds.size })}
        description={t("invites.batchDeleteConfirmDesc")}
        confirmLabel={t("invites.confirmDelete")}
        destructive
        onConfirm={handleBatchDelete}
      />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title={t("invites.deleteConfirmTitle")}
        description={t("invites.deleteConfirmDesc", { code: deleteTarget?.code || "" })}
        confirmLabel={t("invites.confirmDelete")}
        destructive
        onConfirm={() => {
          if (deleteTarget) void handleDelete(deleteTarget);
        }}
      />
    </div>
  );
}
