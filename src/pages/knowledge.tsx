import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useOutlet } from "react-router";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { motion } from "motion/react";
import {
  BookOpen,
  FileText,
  Globe,
  Layers,
  Library,
  MoreHorizontal,
  PanelLeft,
  Pencil,
  Plus,
  Search,
  Trash2,
  X,
} from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { SPRING_SNAPPY } from "@/lib/motion";
import { formatBytes } from "@/lib/user-levels";
import type {
  KnowledgeBase,
  KnowledgeDocument,
  KnowledgeDocumentPage,
  KnowledgeSearchResponse,
} from "@/types/api";
import { AddDocumentDialog } from "@/components/knowledge/add-document-dialog";
import { BaseDialog } from "@/components/knowledge/base-dialog";
import { DocumentMenu } from "@/components/knowledge/document-menu";
import { DocumentStatus, isProcessing } from "@/components/knowledge/document-status";
import { SidebarExpandLogoButton, SidebarPortal } from "@/components/layout/app-shell";
import { SettingsPagination } from "@/components/settings/settings-pagination";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { MeowEmptyCat } from "@/components/ui/meow-logo";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { toast } from "@/components/ui/toast";
import { TruncatedText } from "@/components/ui/truncated-tooltip";

const PAGE_SIZE = 20;
const POLL_MS = 2000;

type DialogState =
  | { kind: "base"; base?: KnowledgeBase; thenAdd?: boolean }
  | { kind: "add"; baseId: string | null }
  | null;

export default function KnowledgePage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const reader = useOutlet();
  const reading = Boolean(reader);

  const [bases, setBases] = useState<KnowledgeBase[] | null>(null);
  const [baseId, setBaseId] = useState<string | null>(null);
  const [documents, setDocuments] = useState<KnowledgeDocumentPage | null>(null);
  const [page, setPage] = useState(1);
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<KnowledgeSearchResponse | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [dialog, setDialog] = useState<DialogState>(null);
  const [dialogKey, setDialogKey] = useState(0);
  const [deleteTarget, setDeleteTarget] = useState<KnowledgeBase | null>(null);
  const requestSeq = useRef(0);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const openDialog = (next: DialogState) => {
    setDialogKey((key) => key + 1);
    setDialog(next);
  };

  /** Quiet reloads happen in the background and keep what is shown when they fail. */
  const load = useCallback(
    async (quiet = false) => {
      const seq = ++requestSeq.current;
      try {
        const [baseList, documentPage] = await Promise.all([
          api.get<KnowledgeBase[]>("/knowledge/bases"),
          api.get<KnowledgeDocumentPage>("/knowledge/documents", {
            params: {
              base_id: baseId ?? undefined,
              limit: PAGE_SIZE,
              offset: (page - 1) * PAGE_SIZE,
            },
          }),
        ]);
        if (seq !== requestSeq.current) return;
        setBases(baseList.data);
        setDocuments(documentPage.data);
        // The last document of the last page was removed.
        if (page > 1 && documentPage.data.items.length === 0) setPage(page - 1);
      } catch (err) {
        if (seq === requestSeq.current && !quiet) {
          toast.add({ title: getApiError(err, t("knowledge.loadFailed")), type: "error" });
        }
      }
    },
    [baseId, page, t],
  );

  useEffect(() => {
    // Also after reading, because the document may have changed.
    void load(reading);
  }, [load, reading]);

  const processing = !reading && Boolean(documents?.items.some(isProcessing));
  useEffect(() => {
    if (!processing) return;
    // Wait for each answer, so slow ones do not pile up.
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
  useEffect(() => {
    setSearchError(null);
    if (!trimmedQuery) {
      setResult(null);
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const { data } = await api.get<KnowledgeSearchResponse>("/knowledge/search", {
          params: { q: trimmedQuery, base_id: baseId ?? undefined, limit: 20 },
          signal: controller.signal,
        });
        setResult(data);
      } catch (err) {
        if (!controller.signal.aborted) setSearchError(getApiError(err));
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

  const selectBase = (id: string | null) => {
    setDrawerOpen(false);
    if (reading) void navigate("/knowledge");
    if (id === baseId) return;
    setBaseId(id);
    setPage(1);
    setDocuments(null);
  };

  const add = () => {
    // Without a base there is nowhere to put a document.
    if (bases?.length) openDialog({ kind: "add", baseId });
    else openDialog({ kind: "base", thenAdd: true });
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

  const describe = (document: KnowledgeDocument) =>
    [
      baseId ? null : document.base_name,
      document.file
        ? `${document.file.filename.split(".").pop()?.toUpperCase()} · ${formatBytes(document.file.size_bytes)}`
        : document.source_url
          ? new URL(document.source_url).hostname.replace(/^www\./, "")
          : t("knowledge.pastedText"),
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
        const Icon = base ? Library : Layers;
        return (
          <div
            key={base?.id ?? "all"}
            className={`group relative flex w-full items-center gap-2 border border-transparent px-2.5 transition-colors ${
              inDrawer ? "h-10 rounded-xl text-[13.5px]" : "h-8.5 rounded-[11px] text-[13px]"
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
              className="relative z-10 flex h-full min-w-0 flex-1 items-center gap-2.5 text-left"
            >
              <Icon className={`size-3.5 shrink-0 ${active ? "text-primary" : ""}`} />
              <TruncatedText
                text={base?.name ?? t("knowledge.all")}
                side="right"
                className="min-w-0 flex-1"
              />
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

  return (
    <>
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

      {/* Kept while reading, so going back returns to the same place in the results. */}
      <div className={reading ? "hidden" : "relative flex h-full flex-col overflow-hidden"}>
        <div className="flex h-12.5 shrink-0 items-center justify-between gap-2 border-b border-border/60 px-3 sm:px-5">
          <button
            type="button"
            aria-label={t("knowledge.openDrawer")}
            onClick={() => setDrawerOpen(true)}
            className="-ml-1 flex min-w-0 items-center gap-2 rounded-xl px-2 py-1.5 text-left transition-colors active:bg-foreground/[0.06] md:hidden"
          >
            <PanelLeft className="size-4 shrink-0 text-muted-foreground" />
            <span className="truncate text-[15px] font-bold tracking-tight">{title}</span>
            {documents && (
              <span className="shrink-0 rounded-full bg-secondary px-1.5 py-0.5 text-[11px] font-medium text-muted-foreground tabular-nums">
                {documents.total}
              </span>
            )}
          </button>
          <div className="hidden min-w-0 items-center gap-2 md:flex">
            <SidebarExpandLogoButton />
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
          <Button
            size="sm"
            aria-label={t("knowledge.add")}
            disabled={bases === null}
            className="size-8 shrink-0 rounded-[10px] p-0 text-xs md:w-auto md:px-3"
            onClick={add}
          >
            <Plus className="size-4 md:size-3.5" />
            <span className="hidden md:inline">{t("knowledge.add")}</span>
          </Button>
        </div>

        <div
          ref={scrollRef}
          className="flex-1 overflow-y-auto px-4 py-4 pb-28 sm:px-7 sm:py-6 md:pb-8"
        >
          <div className="mx-auto max-w-4xl">
            {(documents?.total || query) && (
              <div className="glass-pill mb-4 flex h-11 items-center gap-2.5 rounded-2xl px-3.5 transition-colors focus-within:border-primary/60">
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
            )}

            {trimmedQuery ? (
              <SearchResults
                result={result}
                error={searchError}
                onOpen={(id, passage) => void navigate(`/knowledge/${id}?passage=${passage}`)}
                onSetUp={() => void navigate("/settings/embedding")}
              />
            ) : !documents ? (
              <div className="py-20 text-center text-xs text-muted-foreground">
                {t("common.loading")}
              </div>
            ) : documents.total === 0 ? (
              <div className="mx-auto mt-8 flex max-w-sm flex-col items-center rounded-3xl border border-dashed border-border bg-secondary/40 px-6 py-12 text-center">
                <MeowEmptyCat variant="search" size={68} className="mb-3" />
                <div className="text-sm font-semibold">
                  {t(bases?.length ? "knowledge.emptyTitle" : "knowledge.introTitle")}
                </div>
                <p className="mt-1.5 text-xs leading-5 text-muted-foreground">
                  {t(bases?.length ? "knowledge.emptyDesc" : "knowledge.introDesc")}
                </p>
                <Button size="sm" className="mt-5 rounded-xl px-4" onClick={add}>
                  <Plus className="size-3.5" />
                  {t(bases?.length ? "knowledge.add" : "knowledge.newBase")}
                </Button>
              </div>
            ) : (
              <>
                <ul className="glass-card divide-y divide-border/50 rounded-[18px]">
                  {documents.items.map((document) => {
                  const Icon = document.kind === "web" ? Globe : FileText;
                    const readable = document.passage_count > 0;
                    return (
                      <li key={document.id} className="flex items-center gap-1 pr-2">
                        <button
                          type="button"
                          disabled={!readable}
                          onClick={() => void navigate(`/knowledge/${document.id}`)}
                          className="group flex min-w-0 flex-1 items-center gap-3 px-4 py-3 text-left"
                        >
                          <Icon className="size-4.5 shrink-0 text-primary/80" />
                          <span className="min-w-0 flex-1">
                            <span className="flex items-center gap-2">
                              <span className="truncate text-[13.5px] font-medium group-enabled:group-hover:text-primary">
                                {document.title}
                              </span>
                              <DocumentStatus document={document} semantic={semantic} />
                            </span>
                            <span
                              className={`mt-0.5 block text-[11px] leading-4 ${
                                document.error ? "text-destructive" : "truncate text-muted-foreground"
                              }`}
                            >
                              {document.error ?? describe(document)}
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
                        </button>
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

      <BaseDialog
        key={`base-${dialogKey}`}
        open={dialog?.kind === "base"}
        base={dialog?.kind === "base" ? dialog.base : undefined}
        onClose={() => setDialog(null)}
        onSaved={(saved) => {
          const isNew = dialog?.kind === "base" && !dialog.base;
          const thenAdd = dialog?.kind === "base" && dialog.thenAdd;
          setBases((current) =>
            isNew
              ? [...(current ?? []), saved]
              : (current ?? []).map((base) => (base.id === saved.id ? saved : base)),
          );
          if (isNew) selectBase(saved.id);
          else void load(true);
          if (thenAdd) openDialog({ kind: "add", baseId: saved.id });
          else setDialog(null);
        }}
      />
      <AddDocumentDialog
        key={`add-${dialogKey}`}
        open={dialog?.kind === "add"}
        bases={bases ?? []}
        initialBaseId={dialog?.kind === "add" ? dialog.baseId : null}
        onClose={() => setDialog(null)}
        onAdded={(target) => {
          // Show where the documents went.
          if (baseId !== null && baseId !== target) selectBase(target);
          else if (page > 1) setPage(1);
          else void load();
        }}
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
