import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import { ChevronLeft } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkFrontmatter from "remark-frontmatter";
import remarkGfm from "remark-gfm";
import { api, getApiError } from "@/lib/api";
import type {
  KnowledgeBase,
  KnowledgeDocument,
  KnowledgeDocumentPage,
  KnowledgePassage,
  KnowledgePassagePage,
} from "@/types/api";
import { DocumentMenu } from "@/components/knowledge/document-menu";
import { DocumentStatus, isProcessing } from "@/components/knowledge/document-status";
import { SidebarExpandLogoButton } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";

const STEP = 20;
/** Shown before the passage a search result points to. */
const CONTEXT = 3;

interface Block {
  key: number;
  page: number | null;
  text: string;
  isTarget: boolean;
}

/** Put passages together again, so that only the target and page changes interrupt the text. */
function toBlocks(passages: KnowledgePassage[], target: number | null): Block[] {
  const blocks: Block[] = [];
  let page: number | null = null;
  for (const passage of passages) {
    const block = blocks.at(-1);
    const isTarget = passage.index === target;
    // A block that is taken out of a table or code needs its first line to be shown as such.
    const lead = /^(\||```|~~~)/.test(passage.lead) ? `${passage.lead}\n` : "";
    if (
      !block ||
      isTarget ||
      block.isTarget ||
      (!passage.follows_directly && passage.page !== page)
    ) {
      blocks.push({
        key: passage.index,
        page: passage.page === page ? null : passage.page,
        text: lead + passage.text,
        isTarget,
      });
    } else {
      block.text += (passage.follows_directly ? "" : "\n\n") + passage.text;
    }
    page = passage.page;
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
  const passage = Number.parseInt(searchParams.get("passage") ?? "", 10);
  const target = Number.isInteger(passage) && passage >= 0 ? passage : null;
  // Another document or place is a new page.
  return <Reader key={`${documentId}-${target}`} documentId={documentId} target={target} />;
}

function Reader({ documentId, target }: { documentId: string; target: number | null }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [document, setDocument] = useState<KnowledgeDocument | null>(null);
  const [semantic, setSemantic] = useState(false);
  const [bases, setBases] = useState<KnowledgeBase[]>([]);
  const [content, setContent] = useState<KnowledgePassagePage | null>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const targetRef = useRef<HTMLDivElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const moreRef = useRef<HTMLDivElement | null>(null);
  const loadingRef = useRef(false);

  const url = `/knowledge/documents/${documentId}`;

  const loadDocument = useCallback(async () => {
    try {
      const [own, baseList, anyDocument] = await Promise.all([
        api.get<KnowledgeDocument>(url),
        api.get<KnowledgeBase[]>("/knowledge/bases"),
        api.get<KnowledgeDocumentPage>("/knowledge/documents", { params: { limit: 1 } }),
      ]);
      setDocument(own.data);
      setBases(baseList.data);
      setSemantic(anyDocument.data.semantic);
    } catch (err) {
      setFailed(getApiError(err));
    }
  }, [url]);

  const loadPassages = useCallback(
    async (start: number, limit: number) => {
      if (loadingRef.current) return;
      loadingRef.current = true;
      setLoading(true);
      const scroller = scrollRef.current;
      const fromBottom = scroller ? scroller.scrollHeight - scroller.scrollTop : 0;
      let earlier = false;
      try {
        const { data } = await api.get<KnowledgePassagePage>(`${url}/passages`, {
          params: { start, limit },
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
    void loadPassages(target === null ? 0 : Math.max(0, target - CONTEXT), STEP);
  }, [loadDocument, loadPassages, target]);

  const loaded = content !== null;
  useEffect(() => {
    if (loaded) targetRef.current?.scrollIntoView({ block: "start" });
  }, [loaded]);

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
  const back = () => void navigate("/knowledge");

  return (
    <div className="flex h-full flex-col overflow-hidden">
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
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <h1 className="truncate text-sm font-bold tracking-tight">{document?.title}</h1>
            {document && <DocumentStatus document={document} semantic={semantic} />}
          </div>
          <p className="truncate text-[11px] text-muted-foreground">{document?.base_name}</p>
        </div>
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

      <div ref={scrollRef} className="flex-1 overflow-y-auto px-5 py-6 sm:px-8">
        {failed || document?.error ? (
          <p className="py-20 text-center text-xs text-destructive">{failed ?? document?.error}</p>
        ) : (
          <article className="markdown-body mx-auto max-w-3xl pb-24 wrap-anywhere">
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
              <div key={block.key}>
                {block.page !== null && (
                  <div className="my-4 flex items-center gap-3 text-[11px] text-muted-foreground select-none">
                    <span className="h-px flex-1 bg-border/70" />
                    {t("knowledge.page", { page: block.page })}
                    <span className="h-px flex-1 bg-border/70" />
                  </div>
                )}
                <div
                  ref={block.isTarget ? targetRef : undefined}
                  className={
                    block.isTarget
                      ? "my-3 scroll-mt-20 rounded-2xl bg-primary/[0.07] px-4 py-1 ring-1 ring-primary/25"
                      : undefined
                  }
                >
                  {block.isTarget && (
                    <div className="pt-1.5 text-[11px] font-semibold text-primary select-none">
                      {t("knowledge.matched")}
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
    </div>
  );
}
