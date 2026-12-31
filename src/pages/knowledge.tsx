import { useAbortableLoad } from "@/hooks/use-abortable-load";
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useOutlet } from "react-router";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { motion } from "motion/react";
import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  FilePenLine,
  Globe,
  Layers,
  MoreHorizontal,
  PanelLeft,
  Pencil,
  Plus,
  RotateCw,
  Search,
  Sparkles,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { useAuth } from "@/context/auth-context";
import { api, getApiError } from "@/lib/api";
import {
  ACCEPTED_KNOWLEDGE_EXTENSIONS,
  ensureKnowledgeBase,
  isSupportedKnowledgeFile,
  resolvePreferredBaseId,
  setLastKnowledgeBaseId,
} from "@/lib/knowledge";
import { SPRING_SNAPPY } from "@/lib/motion";
import { formatBytes, formatFileSizeLimit, getUserLevelMeta, MIB } from "@/lib/user-levels";
import type {
  KnowledgeBase,
  KnowledgeDocument,
  KnowledgeDocumentPage,
  KnowledgeSearchResponse,
} from "@/types/api";
import { BaseDialog } from "@/components/knowledge/base-dialog";
import { BaseSelect } from "@/components/knowledge/base-select";
import { KnowledgeDocIcon } from "@/components/knowledge/document-icon";
import { detectKnowledgeFileKind, getKnowledgeDocKind } from "@/components/knowledge/document-kind";
import { DocumentMenu } from "@/components/knowledge/document-menu";
import { DocumentStatus } from "@/components/knowledge/document-status";
import { isProcessing } from "@/components/knowledge/indexing";
import { FailedReasonModal } from "@/components/knowledge/failed-reason-modal";
import { ImportUrlSheet } from "@/components/knowledge/import-url-sheet";
import { getListDotClass, getListDotStyle } from "@/components/todos/todo-meta";
import { SidebarExpandLogoButton, SidebarPortal } from "@/components/layout/app-shell";
import { SettingsPagination } from "@/components/settings/settings-pagination";
import { Button } from "@/components/ui/button";
import { buttonVariants } from "@/components/ui/button-variants";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { MeowEmptyCat } from "@/components/ui/meow-logo";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";
import { TruncatedText } from "@/components/ui/truncated-tooltip";

const PAGE_SIZE = 20;
const POLL_MS = 2000;

type DialogState =
  | { kind: "base"; base?: KnowledgeBase }
  | { kind: "url"; baseId: string | null }
  | null;

interface UploadQueueItem {
  id: number;
  file: File;
  baseId: string;
  baseName: string;
  state: "waiting" | "uploading" | "done" | "failed";
  percent: number;
  error?: string;
}

export default function KnowledgePage() {
  const { t } = useTranslation();
  const { user, refreshMe } = useAuth();
  const navigate = useNavigate();
  const reader = useOutlet();
  const reading = Boolean(reader);
  const maxFileBytes = user?.max_file_bytes ?? getUserLevelMeta(user?.level).maxFileBytes;
  const maxFileMb = Math.round(maxFileBytes / MIB);

  const [bases, setBases] = useState<KnowledgeBase[] | null>(null);
  const [baseId, setBaseId] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<"all" | "failed" | "unindexed">("all");
  const [documents, setDocuments] = useState<KnowledgeDocumentPage | null>(null);
  const [page, setPage] = useState(1);
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState<{
    query: string;
    baseId: string | null;
    result?: KnowledgeSearchResponse;
    error?: string;
  } | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [addSheetOpen, setAddSheetOpen] = useState(false);
  const [sheetTargetBaseId, setSheetTargetBaseId] = useState<string | null>(null);
  const [dialog, setDialog] = useState<DialogState>(null);
  const [dialogKey, setDialogKey] = useState(0);
  const [deleteTarget, setDeleteTarget] = useState<KnowledgeBase | null>(null);
  const [failedDetailDoc, setFailedDetailDoc] = useState<KnowledgeDocument | null>(null);
  const [retryingFailedId, setRetryingFailedId] = useState<string | null>(null);
  const [uploadQueue, setUploadQueue] = useState<UploadQueueItem[]>([]);
  const [draggingFiles, setDraggingFiles] = useState(false);

  const requestSeq = useRef(0);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const pendingUploadBaseRef = useRef<string | null>(null);
  const nextUploadId = useRef(0);
  const dragDepthRef = useRef(0);

  const openDialog = (next: DialogState) => {
    setDialogKey((key) => key + 1);
    setDialog(next);
  };

  /** Quiet reloads happen in the background and keep what is shown when they fail. */
  const load = useCallback(
    async (quiet = false, signal?: AbortSignal) => {
      const seq = ++requestSeq.current;
      try {
        const [baseList, documentPage] = await Promise.all([
          api.get<KnowledgeBase[]>("/knowledge/bases", { signal }),
          api.get<KnowledgeDocumentPage>("/knowledge/documents", {
            signal,
            params: {
              base_id: baseId ?? undefined,
              status: statusFilter === "all" ? undefined : statusFilter,
              limit: PAGE_SIZE,
              offset: (page - 1) * PAGE_SIZE,
            },
          }),
        ]);
        if (seq !== requestSeq.current) return;
        setBases(baseList.data);
        setDocuments(documentPage.data);
        if (page > 1 && documentPage.data.items.length === 0) setPage(page - 1);
      } catch (err) {
        if (!signal?.aborted && seq === requestSeq.current && !quiet) {
          toast.add({ title: getApiError(err, t("knowledge.loadFailed")), type: "error" });
        }
      }
    },
    [baseId, page, statusFilter, t],
  );

  const loadPage = useCallback((signal: AbortSignal) => load(reading, signal), [load, reading]);
  useAbortableLoad(loadPage);

  const processing = !reading && Boolean(documents?.items.some(isProcessing));
  useEffect(() => {
    if (!processing) return;
    let timer: number;
    let active = true;
    const poll = () => {
      timer = window.setTimeout(async () => {
        await load(true);
        if (active) poll();
      }, POLL_MS);
    };
    poll();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [processing, load]);

  const trimmedQuery = query.trim();
  const currentSearch = search?.query === trimmedQuery && search.baseId === baseId ? search : null;
  const result = currentSearch?.result ?? null;
  const searchError = currentSearch?.error ?? null;
  useEffect(() => {
    if (!trimmedQuery) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const { data } = await api.get<KnowledgeSearchResponse>("/knowledge/search", {
          params: { q: trimmedQuery, base_id: baseId ?? undefined, limit: 20 },
          signal: controller.signal,
        });
        setSearch({ query: trimmedQuery, baseId, result: data });
      } catch (err) {
        if (!controller.signal.aborted) setSearch({ query: trimmedQuery, baseId, error: getApiError(err) });
      }
    }, 350);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [trimmedQuery, baseId]);

  const selected = bases?.find((base) => base.id === baseId);
  const title = selected?.name ?? t("knowledge.all");
  const semantic = documents?.semantic ?? false;
  const preferredBaseId = resolvePreferredBaseId(bases ?? [], baseId);
  const preferredBase = bases?.find((b) => b.id === preferredBaseId);

  const selectBase = (id: string | null) => {
    setDrawerOpen(false);
    if (id) setLastKnowledgeBaseId(id);
    if (reading) void navigate("/knowledge");
    if (id === baseId) return;
    setBaseId(id);
    setStatusFilter("all");
    setPage(1);
    setDocuments(null);
  };

  const handleBaseCreated = (created: KnowledgeBase) => {
    setBases((current) => {
      const list = current ?? [];
      return list.some((b) => b.id === created.id) ? list : [...list, created];
    });
  };

  const handleDocumentsAdded = (targetBaseId: string) => {
    setLastKnowledgeBaseId(targetBaseId);
    if (baseId !== null && baseId !== targetBaseId) selectBase(targetBaseId);
    else if (page > 1) setPage(1);
    else void load();
  };

  const updateQueueItem = (id: number, values: Partial<UploadQueueItem>) =>
    setUploadQueue((current) => current.map((item) => (item.id === id ? { ...item, ...values } : item)));

  const uploadBatch = async (picked: File[], overrideBaseId?: string | null) => {
    if (!picked.length) return;
    const supported = picked.filter(isSupportedKnowledgeFile);
    const rejected = picked.filter((f) => !isSupportedKnowledgeFile(f));
    if (rejected.length > 0) {
      toast.add({
        title: t("knowledge.unsupported", { name: rejected.map((f) => f.name).join(", ") }),
        type: "error",
      });
    }
    const accepted = supported.filter((file) => {
      if (file.size === 0) {
        toast.add({ title: t("files.emptyFileError"), type: "error" });
        return false;
      }
      if (file.size > maxFileBytes) {
        toast.add({
          title: t("files.tooLargeError", {
            name: file.name,
            size: formatFileSizeLimit(maxFileMb),
          }),
          type: "error",
        });
        return false;
      }
      return true;
    });
    if (!accepted.length) return;

    let targetBase: KnowledgeBase;
    try {
      const ensured = await ensureKnowledgeBase(
        bases ?? [],
        overrideBaseId ?? baseId,
        t("knowledge.defaultBaseName"),
      );
      targetBase = ensured.base;
      if (ensured.created) handleBaseCreated(targetBase);
      setLastKnowledgeBaseId(targetBase.id);
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
      return;
    }

    const entries: UploadQueueItem[] = accepted.map((file) => {
      nextUploadId.current += 1;
      return {
        id: nextUploadId.current,
        file,
        baseId: targetBase.id,
        baseName: targetBase.name,
        state: "waiting",
        percent: 0,
      };
    });
    setUploadQueue((current) => [...entries, ...current]);

    let succeeded = 0;
    let failed = 0;
    for (const item of entries) {
      updateQueueItem(item.id, { state: "uploading", percent: 0, error: undefined });
      const form = new FormData();
      form.append("base_id", item.baseId);
      form.append("file", item.file);
      try {
        await api.post<KnowledgeDocument>("/knowledge/documents/upload", form, {
          headers: { "Content-Type": "multipart/form-data" },
          onUploadProgress: ({ loaded, total }) => {
            if (total) updateQueueItem(item.id, { percent: Math.round((loaded / total) * 100) });
          },
        });
        succeeded += 1;
        updateQueueItem(item.id, { state: "done", percent: 100 });
        window.setTimeout(() => {
          setUploadQueue((current) => current.filter((q) => q.id !== item.id));
        }, 2400);
      } catch (err) {
        failed += 1;
        updateQueueItem(item.id, { state: "failed", error: getApiError(err) });
      }
    }

    if (succeeded > 0) {
      handleDocumentsAdded(targetBase.id);
      void refreshMe();
      if (failed === 0) {
        toast.add({
          title: t("knowledge.uploadedTo", { count: succeeded, name: targetBase.name }),
          type: "success",
        });
      }
    }
    if (failed > 0) {
      toast.add({ title: t("knowledge.uploadFailed", { count: failed }), type: "error" });
    }
  };

  const retryUploadItem = async (item: UploadQueueItem) => {
    updateQueueItem(item.id, { state: "uploading", percent: 0, error: undefined });
    const form = new FormData();
    form.append("base_id", item.baseId);
    form.append("file", item.file);
    try {
      await api.post<KnowledgeDocument>("/knowledge/documents/upload", form, {
        headers: { "Content-Type": "multipart/form-data" },
        onUploadProgress: ({ loaded, total }) => {
          if (total) updateQueueItem(item.id, { percent: Math.round((loaded / total) * 100) });
        },
      });
      updateQueueItem(item.id, { state: "done", percent: 100 });
      handleDocumentsAdded(item.baseId);
      window.setTimeout(() => {
        setUploadQueue((current) => current.filter((q) => q.id !== item.id));
      }, 2400);
    } catch (err) {
      updateQueueItem(item.id, { state: "failed", error: getApiError(err) });
    }
  };

  const triggerFilePicker = (targetBaseId?: string | null) => {
    pendingUploadBaseRef.current = targetBaseId ?? baseId;
    setAddSheetOpen(false);
    fileInputRef.current?.click();
  };

  const openNewTextEditor = (targetBaseId?: string | null) => {
    setAddSheetOpen(false);
    const resolved = targetBaseId ?? baseId;
    void navigate(resolved ? `/knowledge/new?base_id=${encodeURIComponent(resolved)}` : "/knowledge/new");
  };

  const openWebImport = (targetBaseId?: string | null) => {
    setAddSheetOpen(false);
    openDialog({ kind: "url", baseId: targetBaseId ?? baseId });
  };

  const openMobileAddSheet = () => {
    setSheetTargetBaseId(resolvePreferredBaseId(bases ?? [], baseId));
    setAddSheetOpen(true);
  };

  const deleteBase = async (base: KnowledgeBase) => {
    try {
      await api.delete(`/knowledge/bases/${base.id}`);
      toast.add({ title: t("knowledge.movedToTrash"), type: "success" });
      if (reading || base.id === baseId) selectBase(null);
      if (base.id !== baseId) await load();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    }
  };

  const retryFailedDoc = async (doc: KnowledgeDocument) => {
    setRetryingFailedId(doc.id);
    try {
      await api.post(`/knowledge/documents/${doc.id}/retry`);
      setFailedDetailDoc(null);
      await load();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setRetryingFailedId(null);
    }
  };

  const describe = (document: KnowledgeDocument) =>
    [
      baseId ? null : document.base_name,
      document.file
        ? `${document.file.filename.split(".").pop()?.toUpperCase()} · ${formatBytes(document.file.size_bytes)}`
        : document.source_url
          ? new URL(document.source_url).hostname.replace(/^www\./, "")
          : t("knowledge.textDoc"),
      document.page_count ? t("knowledge.pages", { count: document.page_count }) : null,
      document.char_count
        ? t("knowledge.chars", { amount: document.char_count.toLocaleString() })
        : null,
      dayjs(document.created_at).format("YYYY-MM-DD"),
    ]
      .filter(Boolean)
      .join(" · ");

  const baseList = (inDrawer: boolean) => (
    <div className="space-y-0.5">
      {[null, ...(bases ?? [])].map((base) => {
        const active = (base?.id ?? null) === baseId;
        return (
          <div
            key={base?.id ?? "all"}
            className={`group relative flex w-full items-center gap-2 border border-transparent px-2.5 transition-colors ${
              inDrawer
                ? "min-h-10 rounded-xl text-[13.5px]"
                : "min-h-8.5 rounded-[11px] text-[13px]"
            } ${
              active
                ? "font-semibold text-foreground"
                : "text-muted-foreground hover:bg-foreground/[0.045] hover:text-foreground"
            }`}
          >
            {active && (
              <motion.span
                layoutId={inDrawer ? undefined : "knowledge-base-pill"}
                transition={SPRING_SNAPPY}
                className="glass-active-row pointer-events-none absolute inset-0 rounded-[11px]"
              />
            )}
            <button
              type="button"
              onClick={() => selectBase(base?.id ?? null)}
              className="relative z-10 flex min-w-0 flex-1 items-center gap-2.5 self-stretch py-1.5 text-left"
            >
              <span className="flex size-3.5 shrink-0 items-center justify-center">
                {base ? (
                  <span
                    className={`size-2.5 rounded-full ${getListDotClass(base.color || "cyan")}`}
                    style={getListDotStyle(base.color)}
                  />
                ) : (
                  <Layers className={`size-3.5 ${active ? "text-primary" : ""}`} />
                )}
              </span>
              <span className="min-w-0 flex-1">
                <TruncatedText text={base?.name ?? t("knowledge.all")} side="right" />
                {base?.description && (
                  <TruncatedText
                    text={base.description}
                    side="right"
                    className="text-[11px] leading-4 font-normal text-muted-foreground/75"
                  />
                )}
              </span>
              {base && (
                <span className="shrink-0 text-[11px] text-muted-foreground/75 tabular-nums">
                  {base.document_count}
                </span>
              )}
            </button>
            {base && (
              <DropdownMenu>
                <DropdownMenuTrigger
                  aria-label={t("knowledge.baseActions", { name: base.name })}
                  className={`relative z-10 -mr-1 grid size-6 shrink-0 place-items-center rounded-md text-muted-foreground outline-none hover:bg-foreground/[0.06] hover:text-foreground ${
                    inDrawer
                      ? ""
                      : "opacity-0 group-focus-within:opacity-100 group-hover:opacity-100 group-has-[[data-popup-open]]:opacity-100"
                  }`}
                >
                  <MoreHorizontal className="size-3.5" />
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-40">
                  <DropdownMenuItem onClick={() => openDialog({ kind: "base", base })}>
                    <Pencil className="size-3.5" />
                    {t("knowledge.editBase")}
                  </DropdownMenuItem>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem variant="destructive" onClick={() => setDeleteTarget(base)}>
                    <Trash2 className="size-3.5" />
                    {t("common.delete")}
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            )}
          </div>
        );
      })}
      {bases?.length === 0 && (
        <div className="px-2.5 py-2 text-[11.5px] text-muted-foreground/70">
          {t("knowledge.noBases")}
        </div>
      )}
    </div>
  );

  const dropTargetName = selected?.name ?? preferredBase?.name ?? t("knowledge.defaultBaseName");

  return (
    <>
      <input
        ref={fileInputRef}
        type="file"
        multiple
        hidden
        accept={ACCEPTED_KNOWLEDGE_EXTENSIONS.join(",")}
        onChange={(e) => {
          const picked = Array.from(e.target.files ?? []);
          e.target.value = "";
          if (picked.length) void uploadBatch(picked, pendingUploadBaseRef.current);
        }}
      />

      <SidebarPortal>
        <motion.div layoutScroll className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto pr-0.5">
          <div className="flex items-center justify-between pr-1 pl-2.5">
            <span className="text-[11px] font-semibold tracking-wide text-muted-foreground/75">
              {t("knowledge.basesSection")}
            </span>
            <SimpleTooltip content={t("knowledge.newBase")} side="right">
              <button
                type="button"
                aria-label={t("knowledge.newBase")}
                onClick={() => openDialog({ kind: "base" })}
                className="grid size-6 place-items-center rounded-md text-muted-foreground transition-colors hover:bg-foreground/[0.06] hover:text-foreground"
              >
                <Plus className="size-3.5" />
              </button>
            </SimpleTooltip>
          </div>
          {baseList(false)}
        </motion.div>
      </SidebarPortal>
      {reader}

      {/* Kept while reading/editing, so going back returns to the same place. */}
      <div
        className={reading ? "hidden" : "relative flex h-full flex-col overflow-hidden"}
        onDragEnter={(e) => {
          if (!e.dataTransfer.types.includes("Files")) return;
          e.preventDefault();
          dragDepthRef.current += 1;
          setDraggingFiles(true);
        }}
        onDragOver={(e) => {
          if (!e.dataTransfer.types.includes("Files")) return;
          e.preventDefault();
        }}
        onDragLeave={(e) => {
          if (!e.dataTransfer.types.includes("Files")) return;
          dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
          if (dragDepthRef.current === 0) setDraggingFiles(false);
        }}
        onDrop={(e) => {
          if (!e.dataTransfer.files?.length) return;
          e.preventDefault();
          dragDepthRef.current = 0;
          setDraggingFiles(false);
          void uploadBatch(Array.from(e.dataTransfer.files), baseId);
        }}
      >
        {draggingFiles && (
          <div className="pointer-events-none absolute inset-3 z-30 flex flex-col items-center justify-center gap-2 rounded-3xl border-2 border-dashed border-primary bg-background/85 backdrop-blur-md">
            <div className="grid size-12 place-items-center rounded-2xl bg-primary/12 text-primary">
              <Upload className="size-6" />
            </div>
            <p className="text-sm font-semibold text-foreground">
              {t("knowledge.dropOverlayTitle", { name: dropTargetName })}
            </p>
            <p className="text-xs text-muted-foreground">{t("knowledge.fileHint")}</p>
          </div>
        )}

        <div className="flex h-12.5 shrink-0 items-center justify-between gap-2 border-b border-border/60 px-3 sm:px-5">
          <button
            type="button"
            aria-label={t("knowledge.openDrawer")}
            onClick={() => setDrawerOpen(true)}
            className="-ml-1 flex min-w-0 items-center gap-2 rounded-xl px-2 py-1.5 text-left transition-colors active:bg-foreground/[0.06] md:hidden"
          >
            <PanelLeft className="size-4 shrink-0 text-muted-foreground" />
            {selected && (
              <span
                className={`size-2.5 shrink-0 rounded-full ${getListDotClass(selected.color || "cyan")}`}
                style={getListDotStyle(selected.color)}
              />
            )}
            <span className="truncate text-[15px] font-bold tracking-tight">{title}</span>
            {documents && (
              <span className="shrink-0 rounded-full bg-secondary px-1.5 py-0.5 text-[11px] font-medium text-muted-foreground tabular-nums">
                {documents.total}
              </span>
            )}
          </button>
          <div className="hidden min-w-0 items-center gap-2 md:flex">
            <SidebarExpandLogoButton />
            {selected && (
              <span
                className={`size-2.5 shrink-0 rounded-full ${getListDotClass(selected.color || "cyan")}`}
                style={getListDotStyle(selected.color)}
              />
            )}
            <h1 className="shrink-0 truncate text-sm font-bold tracking-tight">{title}</h1>
            {documents && (
              <span className="shrink-0 rounded-full bg-secondary px-2 py-0.5 text-[11px] text-muted-foreground tabular-nums">
                {t("knowledge.count", { count: documents.total })}
              </span>
            )}
            {selected?.description && (
              <span
                className="truncate text-xs text-muted-foreground"
                title={selected.description}
              >
                {selected.description}
              </span>
            )}
          </div>

          {/* Mobile: opens thumb-friendly Bottom Sheet */}
          <Button
            size="sm"
            aria-label={t("knowledge.add")}
            disabled={bases === null}
            className="size-8 shrink-0 rounded-[10px] p-0 md:hidden"
            onClick={openMobileAddSheet}
          >
            <Plus className="size-4" />
          </Button>

          {/* Desktop: crisp action DropdownMenu */}
          <div className="hidden md:block">
            <DropdownMenu>
              <DropdownMenuTrigger
                disabled={bases === null}
                className={buttonVariants({
                  size: "sm",
                  className: "h-8 shrink-0 rounded-[10px] px-3 text-xs",
                })}
              >
                <Plus className="size-3.5" />
                <span>{t("knowledge.add")}</span>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-60 p-1.5">
                <DropdownMenuItem
                  className="items-start gap-2.5 rounded-xl px-2.5 py-2"
                  onClick={() => openNewTextEditor(baseId)}
                >
                  <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-lg bg-primary/12 text-primary">
                    <FilePenLine className="size-3.5" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-xs font-medium text-foreground">
                      {t("knowledge.actionNewDoc")}
                    </span>
                    <span className="mt-0.5 block text-[11px] leading-4 text-muted-foreground">
                      {t("knowledge.actionNewDocDesc")}
                    </span>
                  </span>
                </DropdownMenuItem>
                <DropdownMenuItem
                  className="items-start gap-2.5 rounded-xl px-2.5 py-2"
                  onClick={() => triggerFilePicker(baseId)}
                >
                  <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-lg bg-sky-500/12 text-sky-600 dark:text-sky-400">
                    <Upload className="size-3.5" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-xs font-medium text-foreground">
                      {t("knowledge.actionUpload")}
                    </span>
                    <span className="mt-0.5 block text-[11px] leading-4 text-muted-foreground">
                      {t("knowledge.actionUploadDesc")}
                    </span>
                  </span>
                </DropdownMenuItem>
                <DropdownMenuItem
                  className="items-start gap-2.5 rounded-xl px-2.5 py-2"
                  onClick={() => openWebImport(baseId)}
                >
                  <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-lg bg-emerald-500/12 text-emerald-600 dark:text-emerald-400">
                    <Globe className="size-3.5" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-xs font-medium text-foreground">
                      {t("knowledge.actionWeb")}
                    </span>
                    <span className="mt-0.5 block text-[11px] leading-4 text-muted-foreground">
                      {t("knowledge.actionWebDesc")}
                    </span>
                  </span>
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </div>

        <div
          ref={scrollRef}
          className="flex-1 overflow-y-auto px-4 py-4 pb-28 sm:px-7 sm:py-6 md:pb-8"
        >
          <div className="mx-auto max-w-4xl">
            {uploadQueue.length > 0 && (
              <div className="glass-card mb-4 divide-y divide-border/50 rounded-2xl">
                {uploadQueue.map((item) => (
                  <div key={item.id} className="flex items-center gap-3 px-3.5 py-2.5">
                    <KnowledgeDocIcon
                      kind={detectKnowledgeFileKind(item.file.name, item.file.type)}
                      size="sm"
                    />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="truncate text-xs font-medium">{item.file.name}</span>
                        <span className="shrink-0 rounded-md bg-secondary px-1.5 py-0.5 text-[10px] text-muted-foreground">
                          {item.baseName}
                        </span>
                      </div>
                      <div
                        className={`mt-0.5 truncate text-[11px] ${
                          item.state === "failed" ? "text-destructive" : "text-muted-foreground"
                        }`}
                        title={item.error}
                      >
                        {item.error ?? formatBytes(item.file.size)}
                      </div>
                      {item.state === "uploading" && (
                        <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-secondary">
                          <div
                            className="h-full rounded-full bg-primary transition-[width] duration-150"
                            style={{ width: `${item.percent}%` }}
                          />
                        </div>
                      )}
                    </div>
                    {item.state === "uploading" || item.state === "waiting" ? (
                      <span className="inline-flex shrink-0 items-center gap-1.5 text-[11px] text-muted-foreground tabular-nums">
                        <Spinner className="size-3.5" />
                        {item.percent}%
                      </span>
                    ) : item.state === "done" ? (
                      <CheckCircle2 className="size-4 shrink-0 text-emerald-500" />
                    ) : (
                      <div className="flex shrink-0 items-center gap-1">
                        <button
                          type="button"
                          aria-label={t("knowledge.retry")}
                          onClick={() => void retryUploadItem(item)}
                          className="grid size-7 place-items-center rounded-lg text-primary hover:bg-primary/10"
                        >
                          <RotateCw className="size-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={t("knowledge.removeFile", { name: item.file.name })}
                          onClick={() =>
                            setUploadQueue((all) => all.filter((q) => q.id !== item.id))
                          }
                          className="grid size-7 place-items-center rounded-lg text-muted-foreground hover:bg-foreground/[0.06] hover:text-foreground"
                        >
                          <X className="size-3.5" />
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            {(documents?.total || query || statusFilter !== "all" || (documents?.failed_count ?? 0) > 0) && (
              <div className="mb-4 space-y-2.5">
                <div className="glass-pill flex h-11 items-center gap-2.5 rounded-2xl px-3.5 transition-colors focus-within:border-primary/60">
                  <Search className="size-4 shrink-0 text-muted-foreground/75" />
                  <input
                    aria-label={t("knowledge.search")}
                    placeholder={t("knowledge.search")}
                    value={query}
                    maxLength={500}
                    onChange={(e) => setQuery(e.target.value)}
                    className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground/70"
                  />
                  {query && (
                    <button
                      type="button"
                      aria-label={t("knowledge.clearSearch")}
                      onClick={() => setQuery("")}
                      className="grid size-6 shrink-0 place-items-center text-muted-foreground hover:text-foreground"
                    >
                      <X className="size-4" />
                    </button>
                  )}
                </div>

                {!trimmedQuery && (
                  <div className="flex flex-wrap items-center gap-1.5 px-0.5">
                    <button
                      type="button"
                      onClick={() => {
                        setStatusFilter("all");
                        setPage(1);
                      }}
                      className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                        statusFilter === "all"
                          ? "bg-primary text-primary-foreground shadow-2xs"
                          : "bg-secondary/75 text-muted-foreground hover:bg-secondary hover:text-foreground"
                      }`}
                    >
                      <span>{t("knowledge.filterAll")}</span>
                    </button>

                    <button
                      type="button"
                      onClick={() => {
                        setStatusFilter(statusFilter === "failed" ? "all" : "failed");
                        setPage(1);
                      }}
                      className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                        statusFilter === "failed"
                          ? "bg-destructive text-white shadow-2xs"
                          : (documents?.failed_count ?? 0) > 0
                            ? "bg-destructive/10 text-destructive hover:bg-destructive/15"
                            : "bg-secondary/75 text-muted-foreground hover:bg-secondary hover:text-foreground"
                      }`}
                    >
                      <AlertCircle className="size-3.5" />
                      <span>{t("knowledge.filterFailed")}</span>
                      {(documents?.failed_count ?? 0) > 0 && (
                        <span
                          className={`rounded-full px-1.5 py-0.25 text-[10.5px] tabular-nums ${
                            statusFilter === "failed"
                              ? "bg-white/20 text-white"
                              : "bg-destructive/15 text-destructive"
                          }`}
                        >
                          {documents?.failed_count}
                        </span>
                      )}
                    </button>

                    {semantic && ((documents?.unindexed_count ?? 0) > 0 || statusFilter === "unindexed") && (
                      <button
                        type="button"
                        onClick={() => {
                          setStatusFilter(statusFilter === "unindexed" ? "all" : "unindexed");
                          setPage(1);
                        }}
                        className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                          statusFilter === "unindexed"
                            ? "bg-amber-600 text-white shadow-2xs dark:bg-amber-500"
                            : "bg-amber-500/12 text-amber-700 hover:bg-amber-500/18 dark:text-amber-300"
                        }`}
                      >
                        <Sparkles className="size-3.5" />
                        <span>{t("knowledge.filterUnindexed")}</span>
                        {(documents?.unindexed_count ?? 0) > 0 && (
                          <span
                            className={`rounded-full px-1.5 py-0.25 text-[10.5px] tabular-nums ${
                              statusFilter === "unindexed"
                                ? "bg-white/20 text-white"
                                : "bg-amber-500/20 text-amber-800 dark:text-amber-200"
                            }`}
                          >
                            {documents?.unindexed_count}
                          </span>
                        )}
                      </button>
                    )}
                  </div>
                )}
              </div>
            )}

            {trimmedQuery ? (
              <SearchResults
                result={result}
                error={searchError}
                onOpen={(id, passage) => void navigate(`/knowledge/${id}?passage=${passage}`)}
                onSetUp={() => void navigate("/settings/ai#embedding")}
              />
            ) : !documents ? (
              <div className="py-20 text-center text-xs text-muted-foreground">
                {t("common.loading")}
              </div>
            ) : documents.total === 0 && statusFilter !== "all" ? (
              <div className="mx-auto mt-8 flex max-w-sm flex-col items-center rounded-3xl border border-dashed border-border bg-secondary/40 px-6 py-10 text-center">
                <MeowEmptyCat variant="sleeping" size={62} className="mb-3" />
                <div className="text-sm font-semibold">
                  {t(
                    statusFilter === "failed"
                      ? "knowledge.noFailedTitle"
                      : "knowledge.noUnindexedTitle",
                  )}
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  className="mt-4 rounded-xl text-xs"
                  onClick={() => {
                    setStatusFilter("all");
                    setPage(1);
                  }}
                >
                  {t("knowledge.showAllDocs")}
                </Button>
              </div>
            ) : documents.total === 0 ? (
              <div className="mx-auto mt-8 flex max-w-md flex-col items-center rounded-3xl border border-dashed border-border bg-secondary/40 px-6 py-11 text-center">
                <MeowEmptyCat variant="search" size={68} className="mb-3" />
                <div className="text-sm font-semibold">
                  {t(bases?.length ? "knowledge.emptyTitle" : "knowledge.introTitle")}
                </div>
                <p className="mt-1.5 text-xs leading-5 text-muted-foreground">
                  {t(bases?.length ? "knowledge.emptyDesc" : "knowledge.introDesc")}
                </p>
                <div className="mt-5 flex flex-wrap justify-center gap-2">
                  <Button
                    size="sm"
                    className="rounded-xl px-3.5 text-xs"
                    onClick={() => openNewTextEditor(baseId)}
                  >
                    <FilePenLine className="size-3.5" />
                    {t("knowledge.actionNewDoc")}
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    className="rounded-xl px-3.5 text-xs"
                    onClick={() => triggerFilePicker(baseId)}
                  >
                    <Upload className="size-3.5" />
                    {t("knowledge.actionUpload")}
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    className="rounded-xl px-3.5 text-xs"
                    onClick={() => openWebImport(baseId)}
                  >
                    <Globe className="size-3.5" />
                    {t("knowledge.actionWeb")}
                  </Button>
                </div>
              </div>
            ) : (
              <>
                <ul className="glass-card divide-y divide-border/50 rounded-[18px]">
                  {documents.items.map((document) => {
                    const iconKind = getKnowledgeDocKind(document);
                    const readable =
                      document.passage_count > 0 ||
                      Boolean(document.file) ||
                      Boolean(document.source_url);
                    return (
                      <li key={document.id} className="flex items-center gap-1 pr-2">
                        <div
                          role="button"
                          tabIndex={readable ? 0 : -1}
                          aria-disabled={!readable}
                          onClick={() => {
                            if (readable) void navigate(`/knowledge/${document.id}`);
                          }}
                          onKeyDown={(e) => {
                            if (readable && (e.key === "Enter" || e.key === " ")) {
                              e.preventDefault();
                              void navigate(`/knowledge/${document.id}`);
                            }
                          }}
                          className={`group flex min-w-0 flex-1 items-center gap-3 px-4 py-3 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring/50 ${
                            readable ? "cursor-pointer" : "cursor-default opacity-75"
                          }`}
                        >
                          <KnowledgeDocIcon kind={iconKind} />
                          <span className="min-w-0 flex-1">
                            <span className="flex items-center gap-1.5">
                              <span
                                className={`truncate text-[13.5px] font-medium ${
                                  readable ? "group-hover:text-primary" : ""
                                }`}
                              >
                                {document.title}
                              </span>
                              <DocumentStatus
                                document={document}
                                semantic={semantic}
                                onFailedClick={() => setFailedDetailDoc(document)}
                              />
                            </span>
                            <span className="mt-0.5 block truncate text-[11px] leading-4 text-muted-foreground">
                              {describe(document)}
                            </span>
                            {document.tags.length > 0 && (
                              <span className="mt-1.5 flex flex-wrap gap-1">
                                {document.tags.map((tag) => (
                                  <span
                                    key={tag}
                                    className="max-w-36 truncate rounded-md bg-foreground/[0.045] px-1.5 py-0.5 text-[10.5px] text-muted-foreground"
                                  >
                                    #{tag}
                                  </span>
                                ))}
                              </span>
                            )}
                          </span>
                        </div>
                        <DocumentMenu
                          document={document}
                          semantic={semantic}
                          bases={bases ?? []}
                          onChanged={() => void load()}
                          onDeleted={() => void load()}
                        />
                      </li>
                    );
                  })}
                </ul>
                {documents.total > PAGE_SIZE && (
                  <SettingsPagination
                    page={page}
                    pageSize={PAGE_SIZE}
                    total={documents.total}
                    rangeKey="knowledge.paginationRange"
                    onPageChange={(next) => {
                      setPage(next);
                      scrollRef.current?.scrollTo({ top: 0 });
                    }}
                  />
                )}
              </>
            )}
          </div>
        </div>
      </div>

      {/* Mobile Left Drawer: Knowledge Bases */}
      <Sheet open={drawerOpen} onOpenChange={setDrawerOpen}>
        <SheetContent side="left" className="w-[min(82vw,19rem)] p-0">
          <SheetHeader className="border-b border-border/60 px-4 py-3.5">
            <SheetTitle className="text-sm font-bold">{t("knowledge.basesSection")}</SheetTitle>
          </SheetHeader>
          <div className="min-h-0 flex-1 overflow-y-auto px-3 pb-4">
            {baseList(true)}
            <button
              type="button"
              onClick={() => openDialog({ kind: "base" })}
              className="mt-1 flex h-10 w-full items-center gap-2.5 rounded-xl px-2.5 text-[13.5px] font-medium text-primary active:bg-foreground/[0.06]"
            >
              <Plus className="size-3.5" />
              {t("knowledge.newBase")}
            </button>
          </div>
        </SheetContent>
      </Sheet>

      {/* Mobile Bottom Action Sheet: Add Knowledge */}
      <Sheet open={addSheetOpen} onOpenChange={setAddSheetOpen}>
        <SheetContent
          side="bottom"
          className="gap-0 rounded-t-[24px] p-0 pb-[calc(env(safe-area-inset-bottom)+14px)]"
        >
          <div className="flex justify-center pt-2.5 pb-1">
            <span className="h-1 w-9 rounded-full bg-foreground/15" />
          </div>
          <SheetHeader className="px-5 pt-2 pb-3 text-left">
            <SheetTitle className="text-base font-bold">{t("knowledge.addTitle")}</SheetTitle>
            <SheetDescription className="text-xs">
              {selected
                ? t("knowledge.addingToBase", { name: selected.name })
                : bases && bases.length === 0
                  ? t("knowledge.autoBaseHint", { name: t("knowledge.defaultBaseName") })
                  : t("knowledge.addSheetDesc")}
            </SheetDescription>
          </SheetHeader>

          {!selected && bases && bases.length > 1 && (
            <div className="px-5 pb-3">
              <BaseSelect
                id="knowledge-sheet-target-base"
                bases={bases}
                value={sheetTargetBaseId}
                onChange={(next) => {
                  setSheetTargetBaseId(next);
                  setLastKnowledgeBaseId(next);
                }}
              />
            </div>
          )}

          <div className="space-y-2 px-4 pb-2">
            <button
              type="button"
              onClick={() => openNewTextEditor(selected?.id ?? sheetTargetBaseId)}
              className="flex w-full items-center gap-3.5 rounded-2xl bg-secondary/65 px-4 py-3.5 text-left transition-colors active:bg-secondary"
            >
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-primary/14 text-primary">
                <FilePenLine className="size-5" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-[14px] font-semibold text-foreground">
                  {t("knowledge.actionNewDoc")}
                </span>
                <span className="mt-0.5 block text-xs text-muted-foreground">
                  {t("knowledge.actionNewDocDesc")}
                </span>
              </span>
            </button>

            <button
              type="button"
              onClick={() => triggerFilePicker(selected?.id ?? sheetTargetBaseId)}
              className="flex w-full items-center gap-3.5 rounded-2xl bg-secondary/65 px-4 py-3.5 text-left transition-colors active:bg-secondary"
            >
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-sky-500/14 text-sky-600 dark:text-sky-400">
                <Upload className="size-5" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-[14px] font-semibold text-foreground">
                  {t("knowledge.actionUpload")}
                </span>
                <span className="mt-0.5 block text-xs text-muted-foreground">
                  {t("knowledge.actionUploadDesc")}
                </span>
              </span>
            </button>

            <button
              type="button"
              onClick={() => openWebImport(selected?.id ?? sheetTargetBaseId)}
              className="flex w-full items-center gap-3.5 rounded-2xl bg-secondary/65 px-4 py-3.5 text-left transition-colors active:bg-secondary"
            >
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-emerald-500/14 text-emerald-600 dark:text-emerald-400">
                <Globe className="size-5" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-[14px] font-semibold text-foreground">
                  {t("knowledge.actionWeb")}
                </span>
                <span className="mt-0.5 block text-xs text-muted-foreground">
                  {t("knowledge.actionWebDesc")}
                </span>
              </span>
            </button>
          </div>
        </SheetContent>
      </Sheet>

      <FailedReasonModal
        document={failedDetailDoc}
        retrying={Boolean(failedDetailDoc && retryingFailedId === failedDetailDoc.id)}
        onClose={() => setFailedDetailDoc(null)}
        onRetry={(doc) => void retryFailedDoc(doc)}
        onOpenSource={(doc) => {
          setFailedDetailDoc(null);
          void navigate(`/knowledge/${doc.id}`);
        }}
      />

      <BaseDialog
        key={`base-${dialogKey}`}
        open={dialog?.kind === "base"}
        base={dialog?.kind === "base" ? dialog.base : undefined}
        onClose={() => setDialog(null)}
        onSaved={(saved) => {
          const isNew = dialog?.kind === "base" && !dialog.base;
          setBases((current) =>
            isNew
              ? [...(current ?? []), saved]
              : (current ?? []).map((base) => (base.id === saved.id ? saved : base)),
          );
          if (isNew) selectBase(saved.id);
          else void load(true);
          setDialog(null);
        }}
      />
      <ImportUrlSheet
        key={`url-${dialogKey}`}
        open={dialog?.kind === "url"}
        bases={bases ?? []}
        initialBaseId={dialog?.kind === "url" ? dialog.baseId : null}
        onClose={() => setDialog(null)}
        onBaseCreated={handleBaseCreated}
        onAdded={handleDocumentsAdded}
      />
      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title={t("knowledge.deleteBaseTitle", { name: deleteTarget?.name })}
        description={t("knowledge.deleteBaseDesc", { count: deleteTarget?.document_count ?? 0 })}
        confirmLabel={t("common.delete")}
        destructive
        onConfirm={() => (deleteTarget ? deleteBase(deleteTarget) : undefined)}
      />
    </>
  );
}

function SearchResults({
  result,
  error,
  onOpen,
  onSetUp,
}: {
  result: KnowledgeSearchResponse | null;
  error: string | null;
  onOpen: (documentId: string, passage: number) => void;
  onSetUp: () => void;
}) {
  const { t } = useTranslation();
  if (error) return <p className="py-16 text-center text-xs text-destructive">{error}</p>;
  if (!result) {
    return (
      <p className="py-16 text-center text-xs text-muted-foreground">{t("knowledge.searching")}</p>
    );
  }
  const keywordOnly = result.search_mode === "keyword";
  if (result.hits.length === 0) {
    return (
      <div className="flex flex-col items-center py-14 text-center">
        <MeowEmptyCat variant="sleeping" size={56} className="mb-2 opacity-90" />
        <p className="text-xs text-muted-foreground">
          {t(keywordOnly ? "knowledge.noResultsKeyword" : "knowledge.noResults")}
        </p>
        {keywordOnly && (
          <Button variant="link" size="sm" className="mt-1 text-xs" onClick={onSetUp}>
            {t("knowledge.setUpSemantic")}
          </Button>
        )}
      </div>
    );
  }
  return (
    <div className="space-y-3">
      <div className="flex justify-between px-1 text-[11px] text-muted-foreground">
        <span>{t("knowledge.results", { count: result.hits.length })}</span>
        <span>{t(keywordOnly ? "knowledge.keywordOnly" : "knowledge.semantic")}</span>
      </div>
      {result.hits.map((hit) => (
        <button
          key={`${hit.document_id}-${hit.passage_index}`}
          type="button"
          onClick={() => onOpen(hit.document_id, hit.passage_index)}
          className="glass-card block w-full rounded-[18px] p-4 text-left transition-colors hover:border-primary/40"
        >
          <span className="line-clamp-5 text-[13px] leading-6 whitespace-pre-line">
            <Highlighted text={hit.text} query={result.query} />
          </span>
          <span className="mt-2.5 flex min-w-0 items-center gap-1.5 border-t border-border/50 pt-2.5 text-[11px] text-muted-foreground">
            <BookOpen className="size-3 shrink-0 text-primary/80" />
            <span className="max-w-1/2 shrink-0 truncate font-medium text-foreground/80">
              {hit.title}
            </span>
            {hit.page !== null && (
              <span className="shrink-0">· {t("knowledge.page", { page: hit.page })}</span>
            )}
            {hit.headings && <span className="truncate">· {hit.headings}</span>}
          </span>
        </button>
      ))}
    </div>
  );
}

/** Marks the query where it occurs literally, and starts shortly before the first place. */
function Highlighted({ text, query }: { text: string; query: string }) {
  const needle = query.trim().toLowerCase();
  const plain = text.replace(/^#{1,6}\s+/gm, "").replace(/\n{2,}/g, "\n");
  const first = plain.toLowerCase().indexOf(needle);
  if (first < 0) return plain;
  const start = first > 90 ? first - 60 : 0;
  const parts = [];
  let position = start;
  for (let at = first; at >= 0; at = plain.toLowerCase().indexOf(needle, position)) {
    parts.push(plain.slice(position, at));
    position = at + needle.length;
    parts.push(
      <mark key={at} className="rounded-sm bg-primary/20 text-inherit">
        {plain.slice(at, position)}
      </mark>,
    );
  }
  return (
    <>
      {start > 0 && "…"}
      {parts}
      {plain.slice(position)}
    </>
  );
}
