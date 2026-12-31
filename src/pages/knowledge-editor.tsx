import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { AnimatePresence, motion } from "motion/react";
import {
  ArrowLeft,
  Columns2,
  Edit3,
  Eye,
  Hash,
  Library,
  Save,
  SlidersHorizontal,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkFrontmatter from "remark-frontmatter";
import remarkGfm from "remark-gfm";
import { api, getApiError } from "@/lib/api";
import { parseFrontmatter } from "@/lib/frontmatter";
import {
  ensureKnowledgeBase,
  parseKnowledgeTags,
  resolvePreferredBaseId,
  setLastKnowledgeBaseId,
} from "@/lib/knowledge";
import { SPRING_GENTLE, SPRING_SNAPPY } from "@/lib/motion";
import type {
  KnowledgeBase,
  KnowledgeDocument,
  KnowledgeDocumentContent,
} from "@/types/api";
import { BaseSelect } from "@/components/knowledge/base-select";
import { SidebarExpandLogoButton } from "@/components/layout/app-shell";
import { MarkdownSlashEditor } from "@/components/notes/markdown-slash-editor";
import { useUnsavedChanges } from "@/hooks/use-unsaved-changes";
import { Button } from "@/components/ui/button";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";
import { TruncatedText } from "@/components/ui/truncated-tooltip";

type EditorViewMode = "edit" | "split" | "preview";

function deriveTitleFromContent(content: string): string {
  const fm = parseFrontmatter(content);
  if (fm.title) return fm.title.slice(0, 80);
  for (const rawLine of fm.body.split("\n")) {
    let line = rawLine.trim();
    if (!line) continue;
    line = line
      .replace(/^#{1,6}\s+/, "")
      .replace(/^>\s+/, "")
      .replace(/^-\s+\[[ xX]\]\s+/, "")
      .replace(/^(?:[-*+]|\d+\.)\s+/, "")
      .replace(/[*_`~]+/g, "")
      .trim();
    if (line) return line.slice(0, 80);
  }
  return "";
}

export default function KnowledgeEditorPage() {
  const { documentId } = useParams();
  // Keep editor mounted without flicker when first save transitions /knowledge/new -> /knowledge/:id/edit.
  const [createdId, setCreatedId] = useState<string | null>(null);
  const editorKey = documentId && documentId !== createdId ? documentId : "session";
  return (
    <Editor
      key={editorKey}
      initialDocumentId={documentId}
      onCreated={(id) => setCreatedId(id)}
    />
  );
}

function Editor({
  initialDocumentId,
  onCreated,
}: {
  initialDocumentId?: string;
  onCreated: (id: string) => void;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const initialBaseParam = searchParams.get("base_id");

  const [docId, setDocId] = useState<string | undefined>(initialDocumentId);
  const [bases, setBases] = useState<KnowledgeBase[]>([]);
  const [baseId, setBaseId] = useState<string | null>(initialBaseParam);
  const [title, setTitle] = useState("");
  const [tags, setTags] = useState("");
  const [text, setText] = useState("");
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [metaExpanded, setMetaExpanded] = useState(false);
  const [viewMode, setViewMode] = useState<EditorViewMode>(() =>
    typeof window !== "undefined" && window.innerWidth < 768 ? "edit" : "split",
  );
  const [loading, setLoading] = useState(Boolean(initialDocumentId));
  const [loadError, setLoadError] = useState<string | null>(null);

  const bodyInputRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const run = async () => {
      if (initialDocumentId) setLoading(true);
      setLoadError(null);
      try {
        const [baseRes, contentRes] = await Promise.all([
          api.get<KnowledgeBase[]>("/knowledge/bases", { signal: controller.signal }),
          initialDocumentId
            ? api.get<KnowledgeDocumentContent>(
                `/knowledge/documents/${initialDocumentId}/text`,
                { signal: controller.signal },
              )
            : Promise.resolve(null),
        ]);
        const list = baseRes.data;
        setBases(list);
        if (contentRes) {
          setBaseId(contentRes.data.base_id);
          setTitle(contentRes.data.title);
          setTags(contentRes.data.tags.join(", "));
          setText(contentRes.data.text);
          setDirty(false);
        } else {
          setBaseId(resolvePreferredBaseId(list, initialBaseParam));
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setLoadError(getApiError(err, t("knowledge.loadFailed")));
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    };
    void run();
    return () => controller.abort();
  }, [initialDocumentId, initialBaseParam, t]);

  const currentBase = useMemo(
    () => bases.find((b) => b.id === baseId) ?? null,
    [bases, baseId],
  );
  const derivedTitle = useMemo(() => deriveTitleFromContent(text), [text]);
  const titlePlaceholder = derivedTitle || t("notes.untitledPlaceholder");
  const baseLabel = currentBase?.name ?? t("knowledge.defaultBaseName");

  const goBack = useCallback(() => {
    if (docId) void navigate(`/knowledge/${docId}`, { replace: true });
    else void navigate("/knowledge", { replace: true });
  }, [docId, navigate]);

  // Leaving unmounts the editor, so there is nothing to put back.
  const { release, dialog: unsavedDialog } = useUnsavedChanges(dirty, () => setDirty(false));

  const canSave = Boolean(text.trim()) && dirty && !saving && !loading;

  const handleSave = useCallback(async () => {
    if (!text.trim() || saving || loading) return;
    setSaving(true);
    try {
      const resolvedTitle = title.trim() || deriveTitleFromContent(text) || t("notes.untitled");
      const parsedTags = parseKnowledgeTags(tags);

      if (docId) {
        const targetBase = baseId ?? bases[0]?.id;
        await api.patch<KnowledgeDocument>(`/knowledge/documents/${docId}`, {
          base_id: targetBase,
          title: resolvedTitle,
          tags: parsedTags,
          text,
        });
        if (targetBase) setLastKnowledgeBaseId(targetBase);
        if (!title.trim()) setTitle(resolvedTitle);
        setDirty(false);
        setStatusMsg(t("notes.savedAt", { time: dayjs().format("HH:mm") }));
      } else {
        const { base, created } = await ensureKnowledgeBase(
          bases,
          baseId,
          t("knowledge.defaultBaseName"),
        );
        if (created) {
          setBases((prev) => (prev.some((b) => b.id === base.id) ? prev : [...prev, base]));
          setBaseId(base.id);
        }
        setLastKnowledgeBaseId(base.id);
        const { data } = await api.post<KnowledgeDocument>("/knowledge/documents/text", {
          base_id: base.id,
          title: resolvedTitle,
          text,
          tags: parsedTags,
        });
        setDocId(data.id);
        onCreated(data.id);
        if (!title.trim()) setTitle(resolvedTitle);
        setDirty(false);
        setStatusMsg(t("notes.savedAt", { time: dayjs().format("HH:mm") }));
        toast.add({ title: t("knowledge.textAdded", { title: data.title }), type: "success" });
        release();
        void navigate(`/knowledge/${data.id}/edit`, { replace: true });
      }
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setSaving(false);
    }
  }, [baseId, bases, docId, loading, navigate, onCreated, release, saving, t, tags, text, title]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        void handleSave();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handleSave]);

  if (loading) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 text-xs text-muted-foreground">
        <Spinner className="size-4" />
        <span>{t("common.loading")}</span>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 px-4 text-center">
        <p className="text-xs text-destructive">{loadError}</p>
        <Button variant="outline" size="sm" className="rounded-xl" onClick={goBack}>
          {t("knowledge.backToList")}
        </Button>
      </div>
    );
  }

  const parsedTagList = parseKnowledgeTags(tags);

  return (
    <div className="relative flex h-full flex-col overflow-hidden">
      {/* Mobile Dedicated Two-Row Header (Matches Notes Layout) */}
      <div className="flex shrink-0 flex-col border-b border-border/60 md:hidden">
        {/* Mobile Row 1: Navigation + Mode Switcher + Meta + Save */}
        <div className="flex h-11 items-center justify-between gap-1.5 px-3">
          <Button
            variant="ghost"
            size="sm"
            className="-ml-1.5 h-8 shrink-0 gap-1 rounded-xl px-2 text-xs font-medium text-muted-foreground hover:text-foreground"
            onClick={goBack}
          >
            <ArrowLeft className="size-4" />
            <span>{t("knowledge.backToList")}</span>
          </Button>

          <div className="flex shrink-0 items-center gap-1">
            {/* Mobile Edit / Preview Switcher */}
            <div className="glass-pill flex rounded-[10px] p-0.5">
              {(
                [
                  { id: "edit", label: t("notes.viewEdit"), icon: Edit3 },
                  { id: "preview", label: t("notes.viewPreview"), icon: Eye },
                ] as const
              ).map(({ id, label, icon: Icon }) => {
                const active =
                  id === "edit" ? viewMode === "edit" || viewMode === "split" : viewMode === id;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setViewMode(id)}
                    className={`relative inline-flex items-center gap-1 rounded-[7px] px-2 py-1 text-[11.5px] font-medium transition-colors ${
                      active ? "text-foreground" : "text-muted-foreground"
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="knowledge-view-mode-pill-mobile"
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

            {/* Mobile Meta Toggle */}
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={metaExpanded ? t("notes.metaHide") : t("notes.metaShow")}
              className={`size-8 shrink-0 rounded-xl transition-colors ${
                metaExpanded
                  ? "bg-accent text-accent-foreground hover:bg-accent/80"
                  : "text-muted-foreground hover:text-foreground"
              }`}
              onClick={() => setMetaExpanded((prev) => !prev)}
            >
              <SlidersHorizontal className="size-3.5" />
            </Button>

            {/* Mobile Primary Save Action */}
            <Button
              size="sm"
              className="h-8 shrink-0 rounded-[10px] px-2.5 text-xs"
              disabled={!canSave}
              onClick={() => void handleSave()}
            >
              {saving ? <Spinner className="size-3.5" /> : <Save className="size-3.5" />}
              <span>
                {saving
                  ? t("common.saving")
                  : dirty || !docId
                    ? t("common.save")
                    : t("common.saved")}
              </span>
            </Button>
          </div>
        </div>

        {/* Mobile Row 2: Library Pill + Status Dot + Full-Width Inline Editable Title */}
        <div className="flex flex-col gap-0.5 px-3.5 pt-0.5 pb-2.5">
          <button
            type="button"
            onClick={() => setMetaExpanded((prev) => !prev)}
            className="inline-flex max-w-full items-center gap-1 self-start rounded-md px-1 py-0.5 text-[11px] text-muted-foreground transition-colors hover:bg-foreground/[0.045] hover:text-foreground"
          >
            <Library className="size-3 shrink-0 text-primary/75" />
            <span className="truncate">{baseLabel}</span>
            {parsedTagList.length > 0 && (
              <span className="truncate text-muted-foreground/75">
                · {parsedTagList.map((tag) => `#${tag}`).join(" ")}
              </span>
            )}
          </button>

          <div className="flex min-w-0 items-center gap-2">
            <span
              className={`size-2 shrink-0 rounded-full ${
                saving ? "animate-pulse bg-primary" : dirty ? "bg-amber-400" : "bg-emerald-500"
              }`}
            />
            <input
              aria-label={t("knowledge.titleLabel")}
              value={title}
              maxLength={255}
              onChange={(e) => {
                setTitle(e.target.value);
                setDirty(true);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  bodyInputRef.current?.focus();
                }
              }}
              placeholder={titlePlaceholder}
              className="min-w-0 flex-1 rounded-lg bg-transparent py-0.5 text-[15px] leading-snug font-semibold text-foreground transition-colors outline-none placeholder:font-normal placeholder:text-muted-foreground/55 focus:bg-secondary/80 focus:px-2"
            />
          </div>
        </div>
      </div>

      {/* Desktop Ultra-Clean Single-Row Sheet Top Bar (Matches Notes Layout) */}
      <div className="@container/toolbar hidden h-12.5 shrink-0 items-center justify-between gap-2 border-b border-border/60 px-3 md:flex lg:px-5">
        <div className="flex min-w-0 flex-1 items-center gap-1.5">
          <SidebarExpandLogoButton />

          <SimpleTooltip content={t("knowledge.backToList")} side="bottom">
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={t("knowledge.backToList")}
              className="size-7.5 shrink-0 rounded-lg text-muted-foreground hover:text-foreground"
              onClick={goBack}
            >
              <ArrowLeft className="size-4" />
            </Button>
          </SimpleTooltip>

          {/* Editable File Breadcrumb Path: Library / [Editable Title] */}
          <div className="flex min-w-0 flex-1 items-center gap-1.5 text-xs">
            <SimpleTooltip
              content={
                saving
                  ? t("common.saving")
                  : dirty
                    ? t("notes.unsavedHint")
                    : statusMsg || t("common.saved")
              }
              side="bottom"
            >
              <span
                className={`size-1.75 shrink-0 rounded-full ${
                  saving ? "animate-pulse bg-primary" : dirty ? "bg-amber-400" : "bg-emerald-500"
                }`}
              />
            </SimpleTooltip>

            <div className="flex min-w-0 flex-1 items-center gap-1">
              <button
                type="button"
                onClick={() => setMetaExpanded((prev) => !prev)}
                className="hidden min-w-0 items-center gap-1 rounded-md px-1 py-0.5 text-muted-foreground transition-colors hover:bg-foreground/[0.045] hover:text-foreground @2xl/toolbar:inline-flex"
              >
                <TruncatedText text={baseLabel} side="bottom" className="max-w-32" />
              </button>
              <span className="hidden text-muted-foreground/45 @2xl/toolbar:inline">/</span>
              <input
                aria-label={t("knowledge.titleLabel")}
                value={title}
                maxLength={255}
                onChange={(e) => {
                  setTitle(e.target.value);
                  setDirty(true);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    bodyInputRef.current?.focus();
                  }
                }}
                placeholder={titlePlaceholder}
                className="min-w-16 flex-1 truncate rounded-lg bg-transparent px-1.5 py-0.5 text-sm font-semibold text-foreground transition-colors outline-none placeholder:font-normal placeholder:text-muted-foreground/55 hover:bg-foreground/[0.045] focus:bg-secondary"
              />
            </div>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-1 @xl/toolbar:gap-1.5">
          {/* Markdown View Mode Switcher (Edit / Split / Preview) */}
          <div className="glass-pill flex rounded-[11px] p-0.5">
            {(
              [
                { id: "edit", label: t("notes.viewEdit"), icon: Edit3 },
                { id: "split", label: t("notes.viewSplit"), icon: Columns2 },
                { id: "preview", label: t("notes.viewPreview"), icon: Eye },
              ] as const
            ).map(({ id, label, icon: Icon }) => {
              const active = viewMode === id;
              return (
                <button
                  key={id}
                  type="button"
                  aria-label={label}
                  title={label}
                  aria-pressed={active}
                  onClick={() => setViewMode(id)}
                  className={`relative inline-flex items-center gap-1 rounded-[8px] px-2 py-1 text-[11.5px] font-medium transition-colors @2xl/toolbar:px-2.5 ${
                    active ? "text-foreground" : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="knowledge-view-mode-pill-desktop"
                      transition={SPRING_SNAPPY}
                      className="glass-active-row absolute inset-0 rounded-[8px]"
                    />
                  )}
                  <Icon className="relative z-10 size-3" />
                  <span className="relative z-10 hidden @2xl/toolbar:inline">{label}</span>
                </button>
              );
            })}
          </div>

          <SimpleTooltip
            content={metaExpanded ? t("notes.metaHide") : t("notes.metaShow")}
            side="bottom"
          >
            <Button
              variant="ghost"
              size="sm"
              aria-label={metaExpanded ? t("notes.metaHide") : t("notes.metaShow")}
              className={`h-7.5 rounded-[9px] px-2 text-xs transition-colors ${
                metaExpanded
                  ? "bg-accent text-accent-foreground hover:bg-accent/80"
                  : "text-muted-foreground hover:text-foreground"
              }`}
              onClick={() => setMetaExpanded((prev) => !prev)}
            >
              <SlidersHorizontal className="size-3.5" />
            </Button>
          </SimpleTooltip>

          <Button
            size="sm"
            className="h-8 shrink-0 rounded-[10px] px-3 text-xs"
            disabled={!canSave}
            onClick={() => void handleSave()}
          >
            {saving ? <Spinner className="size-3.5" /> : <Save className="size-3.5" />}
            <span>
              {saving
                ? t("common.saving")
                : dirty || !docId
                  ? t("common.save")
                  : t("common.saved")}
            </span>
          </Button>
        </div>
      </div>

      {/* Collapsible Meta Properties Strip (0px when collapsed, matches Notes) */}
      <AnimatePresence initial={false}>
        {metaExpanded && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={SPRING_GENTLE}
            className="shrink-0 overflow-hidden border-b border-border/50 bg-secondary/40 backdrop-blur-sm"
          >
            <div className="flex flex-wrap items-center gap-2.5 px-4 py-3 sm:px-6">
              <div className="inline-flex items-center gap-2 rounded-xl border border-border bg-card/85 px-3 py-1 text-[13px]">
                <span className="inline-flex shrink-0 items-center gap-1 font-mono text-xs font-medium text-muted-foreground">
                  <Library className="size-3.5" />
                  {t("knowledge.basesSection")}
                </span>
                <span className="h-3.5 w-px shrink-0 bg-border/80" />
                {bases.length > 0 ? (
                  <div className="min-w-28">
                    <BaseSelect
                      id="knowledge-editor-base"
                      bases={bases}
                      value={baseId}
                      onChange={(next) => {
                        setBaseId(next);
                        setLastKnowledgeBaseId(next);
                        setDirty(true);
                      }}
                      disabled={saving}
                      className="h-6.5 border-0 bg-transparent px-1 text-xs font-medium shadow-none focus-visible:ring-0"
                    />
                  </div>
                ) : (
                  <span className="text-xs text-muted-foreground">
                    {t("knowledge.autoBaseHint", { name: t("knowledge.defaultBaseName") })}
                  </span>
                )}
              </div>

              <div className="inline-flex min-w-[200px] flex-1 items-center gap-2 rounded-xl border border-border bg-card/85 px-3 py-1.5 text-[13px] focus-within:border-primary/60 sm:max-w-md">
                <span className="inline-flex shrink-0 items-center gap-1 font-mono text-xs font-medium text-muted-foreground">
                  <Hash className="size-3.5" />
                  tags
                </span>
                <span className="h-3.5 w-px shrink-0 bg-border/80" />
                <input
                  aria-label={t("knowledge.tagsLabel")}
                  value={tags}
                  onChange={(e) => {
                    setTags(e.target.value);
                    setDirty(true);
                  }}
                  placeholder={t("knowledge.tagsPlaceholder")}
                  className="min-w-0 flex-1 bg-transparent text-xs outline-none placeholder:text-muted-foreground/60"
                />
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Full-Bleed Edge-to-Edge Body Writing / Split / Preview Surface (Matches Notes) */}
      <motion.div
        key={`${docId || "new"}-${viewMode}`}
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={SPRING_GENTLE}
        className="flex min-h-0 flex-1 overflow-hidden"
      >
        {(viewMode === "edit" || viewMode === "split") && (
          <MarkdownSlashEditor
            inputRef={bodyInputRef}
            value={text}
            onChange={(nextValue) => {
              setText(nextValue);
              setDirty(true);
            }}
            placeholder={t("knowledge.editorBodyPlaceholder")}
            className={
              viewMode === "split"
                ? "w-full md:w-1/2 md:border-r md:border-border/60"
                : "w-full"
            }
          />
        )}
        {(viewMode === "preview" || viewMode === "split") && (
          <div
            className={`markdown-body h-full overflow-y-auto ${
              viewMode === "split"
                ? "hidden px-5 py-5 sm:px-8 sm:py-6 md:block md:w-1/2"
                : "min-w-0 flex-1"
            }`}
          >
            <div
              className={
                viewMode === "preview"
                  ? "mx-auto w-full max-w-4xl px-5 py-5 pb-[calc(env(safe-area-inset-bottom)+24px)] sm:px-8 sm:py-6 md:pb-6"
                  : ""
              }
            >
              {text.trim() ? (
                <ReactMarkdown
                  remarkPlugins={[remarkGfm, remarkFrontmatter]}
                  components={{
                    a: ({ node: _node, ...props }) => (
                      <a target="_blank" rel="noreferrer noopener" {...props} />
                    ),
                  }}
                >
                  {text}
                </ReactMarkdown>
              ) : (
                <p className="py-12 text-center text-xs text-muted-foreground">
                  {t("knowledge.editorPreviewEmpty")}
                </p>
              )}
            </div>
          </div>
        )}
      </motion.div>
      {unsavedDialog}
    </div>
  );
}
