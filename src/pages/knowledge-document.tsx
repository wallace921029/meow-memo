import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import {
  AlertCircle,
  ChevronLeft,
  Download,
  ExternalLink,
  FileCode2,
  FilePenLine,
  FileText,
  Globe,
  Link2,
  Quote,
  RotateCw,
  Sparkles,
} from "lucide-react";
import { motion } from "motion/react";
import ReactMarkdown from "react-markdown";
import remarkFrontmatter from "remark-frontmatter";
import remarkGfm from "remark-gfm";
import { api, getApiError } from "@/lib/api";
import { findPassage } from "@/lib/excerpt";
import { SPRING_SNAPPY } from "@/lib/motion";
import type {
  KnowledgeBase,
  KnowledgeCitationItem,
  KnowledgeDocument,
  KnowledgeDocumentPage,
  KnowledgePassage,
  KnowledgePassagePage,
} from "@/types/api";
import { ExcerptDialog } from "@/components/knowledge/excerpt-dialog";
import { getKnowledgeDocKind, KnowledgeDocIcon } from "@/components/knowledge/document-icon";
import { PageJump } from "@/components/knowledge/page-jump";
import { DocumentMenu } from "@/components/knowledge/document-menu";
import { DocumentStatus, isProcessing } from "@/components/knowledge/document-status";
import { FailedReasonModal } from "@/components/knowledge/failed-reason-modal";
import { SourceFileViewer } from "@/components/knowledge/source-file-viewer";
import { SourceWebViewer } from "@/components/knowledge/source-web-viewer";
import { WikiWorkbenchDialog } from "@/components/wiki/wiki-workbench-dialog";
import { SidebarExpandLogoButton } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";

const STEP = 20;
/** Shown before the passage a search result points to. */
const CONTEXT = 3;

interface Excerpt {
  passage: number;
  page: number | null;
  text: string;
}

interface Block {
  key: number;
  passage: number;
  /** Pages that begin right before the text. All but the last have no text. */
  pages: number[];
  /** The page the text is on. */
  page: number | null;
  text: string;
  isTarget: boolean;
}

/** Put passages together again, so that only the target and page changes interrupt the text. */
function toBlocks(passages: KnowledgePassage[], target: number | null): Block[] {
  const blocks: Block[] = [];
  const add = (block: Omit<Block, "key" | "page">) =>
    blocks.push({
      ...block,
      key: blocks.length,
      page: block.pages.at(-1) ?? blocks.at(-1)?.page ?? null,
    });
  for (const passage of passages) {
    const isTarget = passage.index === target;
    const previous = blocks.at(-1);
    const breaks = [...passage.page_breaks];
    const startPages: number[] = [];
    while (breaks[0]?.offset === 0) startPages.push(breaks.shift()!.page);
    // What is shown begins in the middle of a page.
    if (!previous && !startPages.length && passage.page) startPages.push(passage.page);

    const text = passage.text.slice(0, breaks[0]?.offset);
    if (!previous || isTarget || previous.isTarget || startPages.length) {
      // A block that is taken out of a table or code needs its first line to be shown as such.
      const lead = /^(\||```|~~~)/.test(passage.lead) ? `${passage.lead}\n` : "";
      add({ passage: passage.index, pages: startPages, text: lead + text, isTarget });
    } else {
      previous.text += (passage.follows_directly ? "" : "\n\n") + text;
    }
    while (breaks.length) {
      const { offset } = breaks[0];
      const pages: number[] = [];
      while (breaks[0]?.offset === offset) pages.push(breaks.shift()!.page);
      add({
        passage: passage.index,
        pages,
        text: passage.text.slice(offset, breaks[0]?.offset),
        isTarget,
      });
    }
  }
  return blocks;
}

const BlockText = memo(function BlockText({
  text,
  isMarkdown,
}: {
  text: string;
  isMarkdown: boolean;
}) {
  if (isMarkdown) {
    return (
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkFrontmatter]}
        components={{
          a: ({ node: _node, ...props }) => <a target="_blank" rel="noreferrer noopener" {...props} />,
          // Documents come from others: do not load images they point to without being asked.
          img: ({ src, alt }) => (
            <a href={typeof src === "string" ? src : undefined} target="_blank" rel="noreferrer noopener">
              {alt || src}
            </a>
          ),
        }}
      >
        {text}
      </ReactMarkdown>
    );
  }
  return text
    .split(/\n{2,}/)
    .filter((part) => part.trim())
    .map((part, index) => {
      const heading = /^#{1,6}\s+(.*)$/.exec(part.trim());
      return heading ? (
        <h3 key={index}>{heading[1]}</h3>
      ) : (
        <p key={index} className="whitespace-pre-wrap">
          {part}
        </p>
      );
    });
});

export default function KnowledgeDocumentPage() {
  const { documentId = "" } = useParams();
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const numberOf = (name: string, least: number) => {
    const value = Number.parseInt(searchParams.get(name) ?? "", 10);
    return value >= least ? value : null;
  };
  // Every navigation starts over, also one to the page that is open already.
  return (
    <Reader
      key={`${documentId}-${location.key}`}
      documentId={documentId}
      target={numberOf("passage", 0)}
      startPage={numberOf("page", 1)}
    />
  );
}

function Reader({
  documentId,
  target,
  startPage,
}: {
  documentId: string;
  target: number | null;
  startPage: number | null;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [document, setDocument] = useState<KnowledgeDocument | null>(null);
  const [semantic, setSemantic] = useState(false);
  const [bases, setBases] = useState<KnowledgeBase[]>([]);
  const [content, setContent] = useState<KnowledgePassagePage | null>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const [currentPage, setCurrentPage] = useState(startPage ?? 1);
  const [viewMode, setViewMode] = useState<"text" | "source">("text");
  const [viewChosen, setViewChosen] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [failedSheetOpen, setFailedSheetOpen] = useState(false);
  const [citations, setCitations] = useState<KnowledgeCitationItem[]>([]);
  const [wikiOpen, setWikiOpen] = useState(false);
  const [selection, setSelection] = useState<Excerpt | null>(null);
  const [excerpt, setExcerpt] = useState<Excerpt | null>(null);
  const articleRef = useRef<HTMLElement | null>(null);
  const targetRef = useRef<HTMLDivElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const moreRef = useRef<HTMLDivElement | null>(null);
  const loadingRef = useRef(false);

  const url = `/knowledge/documents/${documentId}`;

  const loadDocument = useCallback(async () => {
    try {
      const [own, baseList, anyDocument, citeRes] = await Promise.all([
        api.get<KnowledgeDocument>(url),
        api.get<KnowledgeBase[]>("/knowledge/bases"),
        api.get<KnowledgeDocumentPage>("/knowledge/documents", { params: { limit: 1 } }),
        api.get<KnowledgeCitationItem[]>(`${url}/citations`).catch(() => ({ data: [] })),
      ]);
      setDocument(own.data);
      setBases(baseList.data);
      setSemantic(anyDocument.data.semantic);
      setCitations(citeRes.data);
      if (
        !viewChosen &&
        own.data.passage_count === 0 &&
        (own.data.file || own.data.source_url)
      ) {
        setViewMode("source");
      }
    } catch (err) {
      setFailed(getApiError(err));
    }
  }, [url, viewChosen]);

  const handleRetry = async () => {
    if (!document || retrying) return;
    setRetrying(true);
    try {
      await api.post(`/knowledge/documents/${document.id}/retry`);
      await loadDocument();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setRetrying(false);
    }
  };

  const loadPassages = useCallback(
    async (start: number, limit: number, page?: number) => {
      if (loadingRef.current) return;
      loadingRef.current = true;
      setLoading(true);
      const scroller = scrollRef.current;
      const fromBottom = scroller ? scroller.scrollHeight - scroller.scrollTop : 0;
      let earlier = false;
      try {
        const { data } = await api.get<KnowledgePassagePage>(`${url}/passages`, {
          params: page ? { page, limit } : { start, limit },
        });
        setContent((current) => {
          if (!current?.items.length) return data;
          earlier = start < current.items[0].index;
          return {
            ...data,
            items: earlier ? [...data.items, ...current.items] : [...current.items, ...data.items],
          };
        });
        // Keep the text the reader is looking at in place.
        requestAnimationFrame(() => {
          if (earlier && scroller) scroller.scrollTop = scroller.scrollHeight - fromBottom;
        });
      } catch (err) {
        toast.add({ title: getApiError(err), type: "error" });
      } finally {
        loadingRef.current = false;
        setLoading(false);
      }
    },
    [url],
  );

  useEffect(() => {
    void loadDocument();
    if (startPage && target === null) void loadPassages(0, STEP, startPage);
    else void loadPassages(target === null ? 0 : Math.max(0, target - CONTEXT), STEP);
  }, [loadDocument, loadPassages, target, startPage]);

  const loaded = content !== null;
  useEffect(() => {
    if (!loaded) return;
    const page = articleRef.current?.querySelector(`[data-page="${startPage}"]`);
    (targetRef.current ?? page)?.scrollIntoView({ block: "start" });
  }, [loaded, startPage]);

  const first = content?.items[0]?.index ?? 0;
  const next = (content?.items.at(-1)?.index ?? -1) + 1;
  const hasMore = content !== null && next < content.total;

  useEffect(() => {
    const sentinel = moreRef.current;
    if (!hasMore || loading || !sentinel) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) void loadPassages(next, STEP);
      },
      { root: scrollRef.current, rootMargin: "600px" },
    );
    observer.observe(sentinel);
    return () => observer.disconnect();
  }, [hasMore, loading, loadPassages, next]);

  const blocks = useMemo(() => toBlocks(content?.items ?? [], target), [content, target]);
  const isFirstOfTarget = (block: Block) =>
    block.isTarget && blocks.find((other) => other.isTarget) === block;
  const back = () => void navigate("/knowledge");
  const passages = content?.items;

  // The page at the top is the last one that begins above it.
  const followPage = () => {
    const top = (scrollRef.current?.getBoundingClientRect().top ?? 0) + 100;
    let page: number | null = null;
    for (const mark of articleRef.current?.querySelectorAll<HTMLElement>("[data-page]") ?? []) {
      if (page !== null && mark.getBoundingClientRect().top > top) break;
      page = Number(mark.dataset.page);
    }
    if (page !== null) setCurrentPage(page);
  };

  useEffect(() => {
    let timer: number | undefined;
    const update = () => {
      window.clearTimeout(timer);
      const selected = window.getSelection();
      const text = selected?.toString().trim() ?? "";
      const range = text ? selected!.getRangeAt(0) : null;
      if (!range || !passages || !articleRef.current?.contains(range.commonAncestorContainer)) {
        // On a phone the selection is gone before a tap on the button arrives.
        timer = window.setTimeout(() => setSelection(null), 300);
        return;
      }
      const start = range.startContainer;
      const element = start instanceof Element ? start : start.parentElement;
      const block = element?.closest<HTMLElement>("[data-passage]")?.dataset;
      setSelection({
        text,
        passage: findPassage(passages, text, Number(block?.passage ?? 0)),
        page: Number(block?.onPage) || null,
      });
    };
    window.document.addEventListener("selectionchange", update);
    return () => {
      window.clearTimeout(timer);
      window.document.removeEventListener("selectionchange", update);
    };
  }, [passages]);

  return (
    <div className="relative flex h-full flex-col overflow-hidden">
      <div className="flex h-12.5 shrink-0 items-center gap-1.5 border-b border-border/60 px-2 sm:px-4">
        <SidebarExpandLogoButton />
        <button
          type="button"
          aria-label={t("knowledge.backToList")}
          onClick={back}
          className="grid size-9 shrink-0 place-items-center rounded-xl text-primary hover:bg-foreground/[0.05]"
        >
          <ChevronLeft className="size-5" />
        </button>
        {document && (
          <KnowledgeDocIcon
            kind={getKnowledgeDocKind(document)}
            size="sm"
            className="hidden sm:inline-flex"
          />
        )}
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <h1 className="truncate text-sm font-bold tracking-tight">{document?.title}</h1>
            {document && (
              <DocumentStatus
                document={document}
                semantic={semantic}
                onFailedClick={() => setFailedSheetOpen(true)}
              />
            )}
          </div>
          <p className="truncate text-[11px] text-muted-foreground">{document?.base_name}</p>
        </div>
        {viewMode === "text" && document?.page_count && document.page_count > 1 && (
          <PageJump
            page={Math.min(currentPage, document.page_count)}
            total={document.page_count}
            onJump={(page) => void navigate(`/knowledge/${documentId}?page=${page}`, { replace: true })}
          />
        )}
        {document && (document.file || document.source_url) && (
          <div className="glass-pill flex shrink-0 rounded-[10px] p-0.5">
            {(
              [
                {
                  id: "text",
                  label: t("knowledge.viewExtracted"),
                  icon: FileText,
                  disabled: document.passage_count === 0,
                },
                {
                  id: "source",
                  label: t(document.file ? "knowledge.viewSource" : "knowledge.viewWebPage"),
                  icon: document.file ? FileCode2 : Globe,
                  disabled: false,
                },
              ] as const
            ).map(({ id, label, icon: Icon, disabled }) => {
              const active = viewMode === id;
              return (
                <button
                  key={id}
                  type="button"
                  disabled={disabled}
                  onClick={() => {
                    setViewChosen(true);
                    setViewMode(id);
                  }}
                  className={`relative inline-flex items-center gap-1 rounded-[7px] px-2 py-1 text-[11.5px] font-medium transition-colors disabled:opacity-40 sm:px-2.5 ${
                    active ? "text-foreground" : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="knowledge-doc-view-pill"
                      transition={SPRING_SNAPPY}
                      className="glass-active-row absolute inset-0 rounded-[7px]"
                    />
                  )}
                  <Icon className="relative z-10 size-3" />
                  <span className="relative z-10">{label}</span>
                </button>
              );
            })}
          </div>
        )}
        {document?.source_url && (
          <SimpleTooltip content={t("knowledge.openSource")} side="bottom">
            <Button
              variant="ghost"
              size="sm"
              aria-label={t("knowledge.openSource")}
              className="size-8 shrink-0 rounded-[10px] p-0 text-xs text-muted-foreground hover:text-foreground sm:w-auto sm:px-2.5"
              onClick={() => window.open(document.source_url!, "_blank", "noopener,noreferrer")}
            >
              <ExternalLink className="size-4 sm:size-3.5" />
              <span className="hidden lg:inline">{t("knowledge.openSource")}</span>
            </Button>
          </SimpleTooltip>
        )}
        {document?.file && viewMode === "source" && (
          <>
            {(document.file.mime_type === "application/pdf" ||
              document.file.filename.toLowerCase().endsWith(".pdf")) && (
              <SimpleTooltip content={t("knowledge.openInNewTab")} side="bottom">
                <Button
                  variant="ghost"
                  size="icon-sm"
                  aria-label={t("knowledge.openInNewTab")}
                  className="size-8 shrink-0 rounded-[10px] text-muted-foreground hover:text-foreground"
                  onClick={() =>
                    window.open(document.file!.signed_url, "_blank", "noopener,noreferrer")
                  }
                >
                  <ExternalLink className="size-3.5" />
                </Button>
              </SimpleTooltip>
            )}
            <SimpleTooltip content={t("knowledge.download")} side="bottom">
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={t("knowledge.download")}
                className="size-8 shrink-0 rounded-[10px] text-muted-foreground hover:text-foreground"
                onClick={() => window.location.assign(document.file!.download_url)}
              >
                <Download className="size-3.5" />
              </Button>
            </SimpleTooltip>
          </>
        )}
        {document?.status === "ready" && (
          <SimpleTooltip content={t("wiki.compileToWiki")} side="bottom">
            <Button
              variant="ghost"
              size="sm"
              aria-label={t("wiki.compileToWiki")}
              className="size-8 shrink-0 rounded-[10px] p-0 text-xs text-primary hover:bg-primary/10 sm:w-auto sm:px-2.5"
              onClick={() => setWikiOpen(true)}
            >
              <Sparkles className="size-4 sm:size-3.5" />
              <span className="hidden lg:inline">{t("wiki.compileToWiki")}</span>
            </Button>
          </SimpleTooltip>
        )}
        {document?.kind === "text" && (
          <Button
            variant="ghost"
            size="sm"
            aria-label={t("knowledge.editContent")}
            className="size-8 shrink-0 rounded-[10px] p-0 text-xs sm:w-auto sm:px-2.5"
            onClick={() => void navigate(`/knowledge/${document.id}/edit`)}
          >
            <FilePenLine className="size-4 sm:size-3.5" />
            <span className="hidden sm:inline">{t("common.edit")}</span>
          </Button>
        )}
        {document && (
          <DocumentMenu
            document={document}
            semantic={semantic}
            bases={bases}
            onChanged={() => void loadDocument()}
            onDeleted={back}
          />
        )}
      </div>

      {viewMode === "source" && document?.file ? (
        <SourceFileViewer
          file={document.file}
          page={currentPage}
          hasExtractedText={document.passage_count > 0}
          onSwitchToText={() => {
            setViewChosen(true);
            setViewMode("text");
          }}
        />
      ) : viewMode === "source" && document?.source_url ? (
        <SourceWebViewer url={document.source_url} title={document.title} />
      ) : (
        <div
          ref={scrollRef}
          onScroll={document?.page_count ? followPage : undefined}
          className="flex-1 overflow-y-auto px-5 py-6 sm:px-8"
        >
          {failed ? (
            <p className="py-20 text-center text-xs text-destructive">{failed}</p>
          ) : document?.error && document.passage_count === 0 ? (
            <div className="mx-auto mt-12 flex max-w-md flex-col items-center rounded-3xl border border-dashed border-border bg-secondary/40 px-6 py-10 text-center">
              <AlertCircle className="mb-3 size-8 text-destructive/80" />
              <p className="text-xs leading-5 text-muted-foreground">{document.error}</p>
              <div className="mt-5 flex flex-wrap justify-center gap-2">
                <Button
                  size="sm"
                  className="rounded-xl"
                  disabled={retrying}
                  onClick={() => void handleRetry()}
                >
                  <RotateCw className={`size-3.5 ${retrying ? "animate-spin" : ""}`} />
                  {t("knowledge.retry")}
                </Button>
                {document.source_url && (
                  <Button
                    size="sm"
                    variant="outline"
                    className="rounded-xl"
                    onClick={() =>
                      window.open(document.source_url!, "_blank", "noopener,noreferrer")
                    }
                  >
                    <ExternalLink className="size-3.5" />
                    {t("knowledge.openSource")}
                  </Button>
                )}
              </div>
            </div>
          ) : (
            <article
              ref={articleRef}
              className="markdown-body mx-auto max-w-3xl pb-24 wrap-anywhere"
            >
              {citations.length > 0 && (
                <div className="not-prose mb-5 flex flex-wrap items-center gap-1.5 rounded-2xl border border-violet-500/20 bg-violet-500/[0.04] px-3.5 py-2.5 text-xs">
                  <span className="inline-flex items-center gap-1 font-semibold text-violet-700 dark:text-violet-300">
                    <Link2 className="size-3.5" />
                    {t("wiki.citedByNotes")} ({citations.length})：
                  </span>
                  {citations.map((c) => (
                    <button
                      key={c.note_id}
                      type="button"
                      onClick={() =>
                        void navigate(c.is_wiki ? `/wiki?id=${c.note_id}` : `/notes?id=${c.note_id}`)
                      }
                      className="rounded-full border border-violet-500/30 bg-background/85 px-2.5 py-0.5 text-[11.5px] font-medium text-violet-700 transition-colors hover:bg-violet-500/15 dark:text-violet-300"
                    >
                      [[{c.title}]]
                    </button>
                  ))}
                </div>
              )}
              {first > 0 && (
                <div className="mb-4 flex justify-center gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    className="rounded-xl text-xs"
                    disabled={loading}
                    onClick={() => {
                      const start = Math.max(0, first - STEP);
                      void loadPassages(start, first - start);
                    }}
                  >
                    {t("knowledge.loadEarlier")}
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="rounded-xl text-xs"
                    onClick={() => void navigate(`/knowledge/${documentId}`, { replace: true })}
                  >
                    {t("knowledge.fromStart")}
                  </Button>
                </div>
              )}
              {blocks.map((block) => (
                <div key={block.key} data-passage={block.passage} data-on-page={block.page}>
                  {block.pages.map((page, index) => (
                    <div
                      key={page}
                      data-page={page}
                      className="my-4 flex scroll-mt-2 items-center gap-3 text-[11px] text-muted-foreground select-none"
                    >
                      <span className="h-px flex-1 bg-border/70" />
                      {t("knowledge.page", { page })}
                      {(index < block.pages.length - 1 || !block.text.trim()) &&
                        ` · ${t("knowledge.pageWithoutText")}`}
                      <span className="h-px flex-1 bg-border/70" />
                    </div>
                  ))}
                  <div
                    ref={isFirstOfTarget(block) ? targetRef : undefined}
                    className={
                      block.isTarget
                        ? "my-3 scroll-mt-20 rounded-2xl bg-primary/[0.07] px-4 py-1 ring-1 ring-primary/25"
                        : undefined
                    }
                  >
                    {isFirstOfTarget(block) && (
                      <div className="flex items-center justify-between pt-1.5 text-[11px] font-semibold text-primary select-none">
                        {t("knowledge.matched")}
                        <button
                          type="button"
                          onClick={() => {
                            const matched = passages?.find((p) => p.index === target);
                            if (matched) {
                              const { index, page, text } = matched;
                              setExcerpt({ passage: index, page, text });
                            }
                          }}
                          className="-mr-1.5 flex items-center gap-1 rounded-md px-1.5 py-1 hover:bg-primary/10"
                        >
                          <Quote className="size-3" />
                          {t("knowledge.excerpt")}
                        </button>
                      </div>
                    )}
                    <BlockText text={block.text} isMarkdown={content?.is_markdown ?? false} />
                  </div>
                </div>
              ))}
              <div ref={moreRef} className="flex min-h-12 items-center justify-center text-xs text-muted-foreground">
                {loading ? (
                  <Spinner className="size-4" />
                ) : hasMore ? (
                  <Button
                    variant="ghost"
                    size="sm"
                    className="rounded-xl text-xs"
                    onClick={() => void loadPassages(next, STEP)}
                  >
                    {t("knowledge.loadMore")}
                  </Button>
                ) : content?.total ? (
                  t("knowledge.endOfDocument")
                ) : document && isProcessing(document) ? (
                  t("knowledge.notReady")
                ) : null}
              </div>
            </article>
          )}
        </div>
      )}

      {selection && !excerpt && (
        <div className="pointer-events-none absolute inset-x-0 bottom-6 z-20 flex justify-center">
          <Button
            size="sm"
            className="pointer-events-auto rounded-full px-4 shadow-lg"
            // Keep the text selected.
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => setExcerpt(selection)}
          >
            <Quote className="size-3.5" />
            {t("knowledge.excerptSelection")}
          </Button>
        </div>
      )}
      {excerpt && document && (
        <ExcerptDialog
          text={excerpt.text}
          source={{
            documentId,
            title: document.title,
            passage: excerpt.passage,
            page: excerpt.page,
            tags: document.tags,
          }}
          onClose={() => setExcerpt(null)}
        />
      )}
      <FailedReasonModal
        document={failedSheetOpen ? document : null}
        retrying={retrying}
        onClose={() => setFailedSheetOpen(false)}
        onRetry={() => {
          setFailedSheetOpen(false);
          void handleRetry();
        }}
      />
      {document && (
        <WikiWorkbenchDialog
          open={wikiOpen}
          onOpenChange={setWikiOpen}
          initialTab="compile"
          initialDocIds={[document.id]}
          onWikiMutated={() => void loadDocument()}
        />
      )}
    </div>
  );
}
