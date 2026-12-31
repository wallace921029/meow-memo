import { useAbortableLoad } from "@/hooks/use-abortable-load";
import { useCallback, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import {
  AlertTriangle,
  Bot,
  Check,
  CheckCircle2,
  Copy,
  LoaderCircle,
  MessageSquareText,
  MoreHorizontal,
  RefreshCw,
  Save,
  Settings2,
  Sparkles,
  Square,
  Stethoscope,
} from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  ResponsiveModal,
  ResponsiveModalBody,
  ResponsiveModalDescription,
  ResponsiveModalHeader,
  ResponsiveModalTitle,
} from "@/components/ui/responsive-modal";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import { NewConversationButton, WikiAskPanel } from "@/components/wiki/wiki-ask-panel";
import {
  KnowledgeBaseDocPicker,
  NoteTreePicker,
} from "@/components/wiki/wiki-source-picker";
import { useWikiAsk } from "@/hooks/use-wiki-ask";
import type {
  KnowledgeBase,
  KnowledgeDocument,
  KnowledgeDocumentPage,
  Note,
  NoteGroup,
  NoteSummary,
  WikiCompileResult,
  WikiConfig,
  WikiLintReport,
  WikiSourceProgress,
} from "@/types/api";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { optionalText } from "@/lib/validation";

type TabId = "compile" | "query" | "lint" | "config";

/** Of a kind, in one request. */
const MAX_SOURCES = 50;

interface WikiWorkbenchDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialTab?: TabId;
  initialNoteIds?: string[];
  onOpenNote?: (noteId: string) => void;
  onWikiMutated?: () => void;
}

function flattenGroups(groups: NoteGroup[], depth = 0): Array<{ id: string; label: string }> {
  const out: Array<{ id: string; label: string }> = [];
  for (const g of groups) {
    if (g.is_shared_with_me) continue;
    out.push({ id: g.id, label: `${"　".repeat(depth)}${g.name}` });
    if (g.children?.length) out.push(...flattenGroups(g.children, depth + 1));
  }
  return out;
}

const compileSchema = z.object({ instruction: optionalText(2000) });
const configSchema = z.object({ customSchema: optionalText(12_000) });

export function WikiWorkbenchDialog({
  open,
  onOpenChange,
  initialTab = "query",
  initialNoteIds,
  onOpenNote,
  onWikiMutated,
}: WikiWorkbenchDialogProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [tab, setTab] = useState<TabId>(initialTab);
  const [config, setConfig] = useState<WikiConfig | null>(null);
  const [groups, setGroups] = useState<NoteGroup[]>([]);
  const [bases, setBases] = useState<KnowledgeBase[]>([]);
  const [docs, setDocs] = useState<KnowledgeDocument[]>([]);
  const [notes, setNotes] = useState<NoteSummary[]>([]);

  // Compile state
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [selectedNoteIds, setSelectedNoteIds] = useState<string[]>([]);
  const [instruction, setInstruction] = useState("");
  const [compiling, setCompiling] = useState(false);
  const [compileProgress, setCompileProgress] = useState<{
    done: number;
    total: number;
    /** A long source with more parts to come. */
    current: WikiSourceProgress | null;
  } | null>(null);
  const [compileResult, setCompileResult] = useState<WikiCompileResult | null>(null);
  const compileAbortRef = useRef<AbortController | null>(null);

  // Query state
  const wikiAsk = useWikiAsk();

  // Lint state
  const [lintReport, setLintReport] = useState<WikiLintReport | null>(null);
  const [linting, setLinting] = useState(false);
  const [lintProgress, setLintProgress] = useState<{ done: number; total: number } | null>(null);
  const lintAbortRef = useRef<AbortController | null>(null);

  // Config form state
  const [cfgGroupId, setCfgGroupId] = useState<string>("__auto__");
  const [cfgSchema, setCfgSchema] = useState("");
  const compileForm = useValidation(compileSchema, { instruction });
  const configForm = useValidation(configSchema, { customSchema: cfgSchema });
  const [savingCfg, setSavingCfg] = useState(false);

  const loadBasics = useCallback(async (signal?: AbortSignal) => {
    try {
      const [cfgRes, grpRes, baseRes, docRes, noteRes] = await Promise.all([
        api.get<WikiConfig>("/wiki/config", { signal }),
        api.get<NoteGroup[]>("/note-groups", { signal }),
        api.get<KnowledgeBase[]>("/knowledge/bases", { signal }),
        api.get<KnowledgeDocumentPage>("/knowledge/documents", { signal, params: { limit: 100 } }),
        api.get<NoteSummary[]>("/notes", { signal, params: { limit: 300, exclude_wiki: true } }),
      ]);
      setConfig(cfgRes.data);
      setCfgGroupId(cfgRes.data.wiki_group_id ?? "__auto__");
      setCfgSchema(cfgRes.data.custom_schema);
      setGroups(grpRes.data);
      setBases(baseRes.data);
      setDocs(docRes.data.items.filter((d) => d.status === "ready"));
      setNotes(noteRes.data);
    } catch (err) {
      if (signal?.aborted) return;
      toast.add({ title: getApiError(err), type: "error" });
    }
  }, []);

  const runLint = useCallback(async (useLlm = false, signal?: AbortSignal) => {
    const controller = new AbortController();
    lintAbortRef.current?.abort();
    lintAbortRef.current = controller;
    const cancel = () => controller.abort();
    signal?.addEventListener("abort", cancel);
    setLinting(true);
    setLintProgress(null);
    const issues: WikiLintReport["semantic_issues"] = [];
    let cursor: string | null = null;
    try {
      do {
        const { data }: { data: WikiLintReport } = await api.post<WikiLintReport>(
          "/wiki/lint",
          { use_llm: useLlm, cursor },
          { signal: controller.signal },
        );
        issues.push(...data.semantic_issues);
        setLintReport({ ...data, semantic_issues: [...issues] });
        cursor = data.next_cursor;
        if (cursor) setLintProgress({ done: data.checked_entries, total: data.total_entries });
      } while (cursor);
    } catch (err) {
      if (!signal?.aborted && !controller.signal.aborted) toast.add({ title: getApiError(err), type: "error" });
    } finally {
      signal?.removeEventListener("abort", cancel);
      if (lintAbortRef.current === controller) {
        lintAbortRef.current = null;
        setLinting(false);
        setLintProgress(null);
      }
    }
  }, []);

  const [wasOpen, setWasOpen] = useState(false);
  if (wasOpen !== open) {
    setWasOpen(open);
    if (open) {
      setTab(initialTab);
      if (initialNoteIds?.length) setSelectedNoteIds(initialNoteIds);
      setCompileResult(null);
    }
  }
  useAbortableLoad(loadBasics, open);
  const loadLint = useCallback((signal: AbortSignal) => runLint(false, signal), [runLint]);
  useAbortableLoad(loadLint, open && initialTab === "lint");

  const refusedSources = compileResult?.progress.filter((s) => s.refused_parts > 0) ?? [];
  const flatGroups = useMemo(() => flattenGroups(groups), [groups]);

  const jumpToNote = (noteId: string) => {
    onOpenChange(false);
    if (onOpenNote) {
      onOpenNote(noteId);
    } else {
      navigate(`/wiki?id=${noteId}`);
    }
  };

  const jumpToKb = (docId: string) => {
    onOpenChange(false);
    navigate(`/knowledge/${docId}`);
  };

  const handleCompile = async () => {
    let documentIds = selectedDocIds;
    let noteIds = selectedNoteIds;
    const total = documentIds.length + noteIds.length;
    if (!total) return;

    if (!compileForm.validate()) return;
    const controller = new AbortController();
    compileAbortRef.current = controller;
    setCompiling(true);
    setCompileResult(null);
    setCompileProgress({ done: 0, total, current: null });

    const mergedNotesMap = new Map<string, WikiCompileResult["notes"][number]>();
    const sources = new Map<string, WikiSourceProgress>();
    const skipped = new Set<string>();

    try {
      // Every request is one step: as many sources as fit, or one part of a long one.
      while (documentIds.length || noteIds.length) {
        const { data } = await api.post<WikiCompileResult>(
          "/wiki/compile",
          {
            document_ids: documentIds.slice(0, MAX_SOURCES),
            note_ids: noteIds.slice(0, MAX_SOURCES),
            instruction: instruction.trim() || null,
          },
          { signal: controller.signal },
        );
        documentIds = [...data.pending_document_ids, ...documentIds.slice(MAX_SOURCES)];
        noteIds = [...data.pending_note_ids, ...noteIds.slice(MAX_SOURCES)];
        // Whatever ends this run, the next one goes on with the rest.
        setSelectedDocIds(documentIds);
        setSelectedNoteIds(noteIds);
        for (const cn of data.notes) {
          // A later step without news must not hide what an earlier one did.
          if (cn.action === "unchanged" && mergedNotesMap.has(cn.note_id)) continue;
          mergedNotesMap.set(cn.note_id, cn);
        }
        for (const source of data.progress) sources.set(source.id, source);
        for (const title of data.skipped_titles) skipped.add(title);
        const current = data.progress.find((source) => source.parts_done < source.parts_total);
        setCompileProgress({
          done: total - documentIds.length - noteIds.length,
          total,
          current: current ?? null,
        });
        setCompileResult({
          ...data,
          notes: Array.from(mergedNotesMap.values()),
          progress: Array.from(sources.values()),
          skipped_titles: Array.from(skipped),
        });
        onWikiMutated?.();
      }
      toast.add({
        title: t("wiki.compileSuccess", { count: mergedNotesMap.size }),
        type: "success",
      });
      void loadBasics();
    } catch (err) {
      if (controller.signal.aborted) {
        toast.add({
          title: t("wiki.compileStopped", { count: mergedNotesMap.size }),
          type: "info",
        });
      } else {
        toast.add({
          title: getApiError(err),
          description: sources.size ? t("wiki.compileResumable") : undefined,
          type: "error",
        });
      }
    } finally {
      compileAbortRef.current = null;
      setCompiling(false);
      setCompileProgress(null);
    }
  };

  const handleCreateMissing = async (title: string) => {
    try {
      const { data } = await api.post<Note>("/notes", {
        title,
        group_id: config?.wiki_group_id ?? null,
        content: `---\ntags:\n  - wiki\nstatus: wiki\n---\n\n# ${title}\n\n`,
      });
      toast.add({ title: t("wiki.missingNoteCreated", { title }), type: "success" });
      onWikiMutated?.();
      void runLint(false);
      jumpToNote(data.id);
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    }
  };

  const handleSaveConfig = async () => {
    if (!configForm.validate()) return;
    setSavingCfg(true);
    try {
      const { data } = await api.put<WikiConfig>("/wiki/config", {
        wiki_group_id: cfgGroupId === "__auto__" ? null : cfgGroupId,
        custom_schema: cfgSchema,
      });
      setConfig(data);
      toast.add({ title: t("wiki.configSaved"), type: "success" });
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setSavingCfg(false);
    }
  };

  const tabs: Array<{ id: TabId; label: string; icon: typeof Sparkles }> = [
    { id: "query", label: t("wiki.tabQuery"), icon: MessageSquareText },
    { id: "compile", label: t("wiki.tabCompile"), icon: Sparkles },
    { id: "lint", label: t("wiki.tabLint"), icon: Stethoscope },
    { id: "config", label: t("wiki.tabConfig"), icon: Settings2 },
  ];
  const activeTabMeta = tabs.find((item) => item.id === tab) ?? tabs[0];
  const ActiveIcon = activeTabMeta.icon;

  return (
    <ResponsiveModal
      open={open}
      onOpenChange={onOpenChange}
      mobileVariant="fullscreen"
      desktopClassName="sm:max-w-3xl"
    >
      <ResponsiveModalHeader>
        <div className="flex items-center justify-between gap-2">
          <div className="min-w-0 flex-1">
            <ResponsiveModalTitle className="flex items-center gap-2">
              <ActiveIcon className="size-4 shrink-0 text-primary" />
              <span className="truncate">{activeTabMeta.label}</span>
              {config?.has_active_llm && config.active_llm_model && (
                <Badge
                  variant="secondary"
                  className="hidden rounded-lg font-mono text-[10.5px] sm:inline-flex"
                >
                  <Bot className="mr-1 size-3 text-primary" />
                  {config.active_llm_model}
                </Badge>
              )}
            </ResponsiveModalTitle>
            <ResponsiveModalDescription className="truncate">
              {t("wiki.subtitle")}
            </ResponsiveModalDescription>
          </div>

          {tab === "query" && <NewConversationButton ask={wikiAsk} />}
          <DropdownMenu>
            <DropdownMenuTrigger
              aria-label={t("notes.moreActions")}
              className="flex size-8 shrink-0 items-center justify-center rounded-xl text-muted-foreground transition-colors outline-none hover:bg-muted/80 hover:text-foreground"
            >
              <MoreHorizontal className="size-4" />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-44">
              {tabs.map(({ id, label, icon: Icon }) => (
                <DropdownMenuItem
                  key={id}
                  onClick={() => {
                    setTab(id);
                    if (id === "lint" && !lintReport) void runLint(false);
                  }}
                >
                  <Icon className="size-3.5" />
                  <span className="flex-1">{label}</span>
                  {tab === id && <Check className="size-3.5 text-primary" />}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </ResponsiveModalHeader>

      <ResponsiveModalBody className="space-y-4 pb-[calc(1.25rem+env(safe-area-inset-bottom))] sm:max-h-[68dvh] sm:pb-5">
          {config && !config.has_active_llm && (tab === "compile" || tab === "query") && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-500/30 bg-amber-500/[0.06] px-4 py-3 text-xs text-amber-800 dark:text-amber-200">
              <span className="flex-1 leading-5">{t("wiki.noLlmNotice")}</span>
              <Button
                size="sm"
                variant="outline"
                className="h-8 shrink-0 rounded-xl text-xs"
                onClick={() => {
                  onOpenChange(false);
                  navigate("/settings/ai");
                }}
              >
                <Bot className="size-3.5" />
                {t("llm.goConfigure")}
              </Button>
            </div>
          )}

          {/* TAB 1: COMPILE / INGEST */}
          {tab === "compile" && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                <KnowledgeBaseDocPicker
                  bases={bases}
                  docs={docs}
                  selectedIds={selectedDocIds}
                  onChange={setSelectedDocIds}
                />
                <NoteTreePicker
                  key={config?.wiki_group_id ?? "no-wiki-group"}
                  groups={groups}
                  notes={notes}
                  wikiGroupId={config?.wiki_group_id ?? null}
                  selectedIds={selectedNoteIds}
                  onChange={setSelectedNoteIds}
                />
              </div>

              <Field {...compileForm.group("instruction")} className="gap-1.5">
                <FieldLabel className="text-xs">{t("wiki.compileInstruction")}</FieldLabel>
                <Input
                  className="h-9.5 rounded-xl bg-secondary"
                  placeholder={t("wiki.compileInstructionPlaceholder")}
                  value={instruction}
                  onChange={(e) => setInstruction(e.target.value)}
                  {...compileForm.field("instruction")}
                />
                <FieldError {...compileForm.error("instruction")} />
              </Field>

              {compiling && compileProgress && (
                <div className="space-y-2 rounded-2xl border border-primary/25 bg-primary/[0.04] p-3.5">
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="inline-flex items-center gap-1.5 font-medium text-primary">
                      <LoaderCircle className="size-3.5 animate-spin" />
                      {compileProgress.current
                        ? t("wiki.compilingPart", {
                            title: compileProgress.current.title,
                            part: compileProgress.current.parts_done + 1,
                            parts: compileProgress.current.parts_total,
                            done: compileProgress.done,
                            total: compileProgress.total,
                          })
                        : compileProgress.total > 1
                          ? t("wiki.compilingSources", {
                              done: compileProgress.done,
                              total: compileProgress.total,
                            })
                          : t("wiki.compiling")}
                    </span>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-7 rounded-lg px-2 text-xs text-destructive hover:bg-destructive/10 hover:text-destructive"
                      onClick={() => compileAbortRef.current?.abort()}
                    >
                      <Square className="size-3 fill-current" />
                      {t("wiki.stopCompile")}
                    </Button>
                  </div>
                  <Progress
                    value={Math.max(
                      8,
                      Math.round(
                        ((compileProgress.done +
                          (compileProgress.current
                            ? compileProgress.current.parts_done /
                              compileProgress.current.parts_total
                            : 0)) /
                          Math.max(1, compileProgress.total)) *
                          100,
                      ),
                    )}
                    className="h-1.5"
                  />
                </div>
              )}

              <div className="flex justify-end">
                <Button
                  className="rounded-xl"
                  disabled={
                    compiling ||
                    !config?.has_active_llm ||
                    (selectedDocIds.length === 0 && selectedNoteIds.length === 0)
                  }
                  onClick={() => void handleCompile()}
                >
                  {compiling ? (
                    <LoaderCircle className="size-4 animate-spin" />
                  ) : (
                    <Sparkles className="size-4" />
                  )}
                  {compiling ? t("wiki.compiling") : t("wiki.compileAction")}
                </Button>
              </div>

              {compileResult && (
                <div className="space-y-3 rounded-2xl border border-emerald-500/30 bg-emerald-500/[0.05] p-4">
                  <div className="flex items-start gap-2 text-xs font-medium text-emerald-800 dark:text-emerald-200">
                    <CheckCircle2 className="mt-0.5 size-4 shrink-0" />
                    <span>{compileResult.summary}</span>
                  </div>
                  {(compileResult.skipped_titles.length > 0 || refusedSources.length > 0) && (
                    <div className="space-y-1 text-[11.5px] leading-5 text-amber-700 dark:text-amber-300">
                      {compileResult.skipped_titles.length > 0 && (
                        <p>
                          {t("wiki.compileSkipped", {
                            titles: compileResult.skipped_titles.join("、"),
                          })}
                        </p>
                      )}
                      {refusedSources.map((source) => (
                        <p key={source.id}>
                          {t("wiki.compileRefused", {
                            title: source.title,
                            count: source.refused_parts,
                          })}
                        </p>
                      ))}
                    </div>
                  )}
                  <div className="space-y-1.5">
                    {compileResult.notes.map((cn) => (
                      <button
                        key={cn.note_id}
                        type="button"
                        onClick={() => jumpToNote(cn.note_id)}
                        className="flex w-full items-center justify-between gap-2 rounded-xl border border-border/60 bg-background/85 px-3 py-2 text-left text-xs transition-colors hover:border-primary/40"
                      >
                        <div className="min-w-0">
                          <div className="truncate font-semibold text-primary">[[{cn.title}]]</div>
                          {cn.summary && (
                            <div className="truncate text-[11px] text-muted-foreground">
                              {cn.summary}
                            </div>
                          )}
                        </div>
                        <Badge variant="secondary" className="shrink-0 rounded-md text-[10px]">
                          {cn.action === "created"
                            ? t("wiki.compiledCreated")
                            : cn.action === "updated"
                              ? t("wiki.compiledUpdated")
                              : t("wiki.compiledUnchanged")}
                        </Badge>
                      </button>
                    ))}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {compileResult.index_note_id && (
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-7 rounded-lg text-[11px]"
                        onClick={() => jumpToNote(compileResult.index_note_id!)}
                      >
                        {t("wiki.openIndex")}
                      </Button>
                    )}
                    {compileResult.log_note_id && (
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-7 rounded-lg text-[11px]"
                        onClick={() => jumpToNote(compileResult.log_note_id!)}
                      >
                        {t("wiki.openLog")}
                      </Button>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 2: QUERY & FILE BACK */}
          {tab === "query" && (
            <WikiAskPanel
              autoFocus
              ask={wikiAsk}
              config={config}
              openNote={jumpToNote}
              openDocument={jumpToKb}
              saved={(note) => {
                onWikiMutated?.();
                jumpToNote(note.id);
              }}
            />
          )}

          {/* TAB 3: LINT */}
          {tab === "lint" && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  className="h-8 rounded-xl text-xs"
                  disabled={linting}
                  onClick={() => void runLint(false)}
                >
                  <RefreshCw className={`size-3.5 ${linting ? "animate-spin" : ""}`} />
                  {linting ? t("wiki.linting") : t("wiki.lintRefresh")}
                </Button>
                <Button
                  size="sm"
                  className="h-8 rounded-xl text-xs"
                  disabled={linting || !config?.has_active_llm}
                  onClick={() => void runLint(true)}
                >
                  <Sparkles className="size-3.5" />
                  {t("wiki.lintWithAi")}
                </Button>
                {lintProgress && (
                  <>
                    <span className="text-xs text-muted-foreground">
                      {t("wiki.lintProgress", lintProgress)}
                    </span>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-8 rounded-xl px-2 text-xs text-destructive hover:bg-destructive/10 hover:text-destructive"
                      onClick={() => lintAbortRef.current?.abort()}
                    >
                      <Square className="size-3 fill-current" />
                      {t("wiki.stopCompile")}
                    </Button>
                  </>
                )}
              </div>

              {lintReport && (
                <>
                  <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
                    {[
                      { label: t("wiki.statNotes"), val: lintReport.stats.total_notes },
                      { label: t("wiki.statLinks"), val: lintReport.stats.total_links },
                      {
                        label: t("wiki.statBroken"),
                        val: lintReport.stats.broken_link_count,
                        warn: lintReport.stats.broken_link_count > 0,
                      },
                      {
                        label: t("wiki.statOrphans"),
                        val: lintReport.stats.orphan_note_count,
                        warn: lintReport.stats.orphan_note_count > 0,
                      },
                      { label: t("wiki.statCitedDocs"), val: lintReport.stats.cited_document_count },
                      {
                        label: t("wiki.statUncompiledDocs"),
                        val: lintReport.stats.uncompiled_document_count,
                      },
                    ].map((s) => (
                      <div
                        key={s.label}
                        className="rounded-xl border border-border/60 bg-card/70 p-2.5 text-center"
                      >
                        <div
                          className={`font-mono text-base font-bold ${
                            s.warn ? "text-rose-600 dark:text-rose-400" : "text-foreground"
                          }`}
                        >
                          {s.val}
                        </div>
                        <div className="text-[10.5px] text-muted-foreground">{s.label}</div>
                      </div>
                    ))}
                  </div>

                  {lintReport.semantic_issues.length > 0 && (
                    <div className="space-y-2 rounded-2xl border border-amber-500/30 bg-amber-500/[0.05] p-3.5">
                      <div className="text-xs font-semibold text-amber-800 dark:text-amber-200">
                        {t("wiki.semanticIssuesTitle")}
                      </div>
                      {lintReport.semantic_issues.map((issue, idx) => (
                        <div
                          key={idx}
                          className="rounded-xl border border-border/60 bg-background/80 p-2.5 text-xs"
                        >
                          <div className="flex items-center gap-2 font-semibold">
                            <AlertTriangle className="size-3.5 text-amber-600" />
                            <span>{issue.title}</span>
                            <Badge variant="secondary" className="rounded text-[10px]">
                              {issue.kind}
                            </Badge>
                          </div>
                          <p className="mt-1 text-[11.5px] text-muted-foreground">{issue.detail}</p>
                        </div>
                      ))}
                    </div>
                  )}

                  <div className="space-y-2">
                    <h4 className="text-xs font-semibold">{t("wiki.brokenLinksTitle")}</h4>
                    {lintReport.broken_links.length === 0 ? (
                      <p className="text-xs text-muted-foreground">{t("wiki.lintClean")}</p>
                    ) : (
                      <div className="space-y-1.5">
                        {lintReport.broken_links.map((bl, idx) => (
                          <div
                            key={idx}
                            className="flex items-center justify-between gap-2 rounded-xl border border-rose-500/25 bg-rose-500/[0.04] px-3 py-2 text-xs"
                          >
                            <div className="min-w-0">
                              <span className="font-semibold text-rose-700 dark:text-rose-300">
                                [[{bl.target_ref}]]
                              </span>
                              <span className="ml-2 text-[11px] text-muted-foreground">
                                ← {bl.source_note_title}
                              </span>
                            </div>
                            {bl.target_type === "note" && (
                              <Button
                                size="sm"
                                variant="outline"
                                className="h-7 shrink-0 rounded-lg text-[11px]"
                                onClick={() => void handleCreateMissing(bl.target_ref)}
                              >
                                {t("wiki.createMissingNote")}
                              </Button>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="space-y-2">
                    <h4 className="text-xs font-semibold">{t("wiki.uncompiledDocsTitle")}</h4>
                    {lintReport.uncompiled_documents.length === 0 ? (
                      <p className="text-xs text-muted-foreground">{t("wiki.lintClean")}</p>
                    ) : (
                      <div className="space-y-1.5">
                        {lintReport.uncompiled_documents.slice(0, 10).map((doc) => (
                          <div
                            key={doc.document_id}
                            className="flex items-center justify-between gap-2 rounded-xl border border-border/60 bg-card/60 px-3 py-2 text-xs"
                          >
                            <button
                              type="button"
                              onClick={() => jumpToKb(doc.document_id)}
                              className="min-w-0 flex-1 truncate text-left font-medium hover:text-primary"
                            >
                              {doc.title}
                            </button>
                            <Button
                              size="sm"
                              variant="secondary"
                              className="h-7 shrink-0 rounded-lg text-[11px]"
                              onClick={() => {
                                setSelectedDocIds([doc.document_id]);
                                setTab("compile");
                              }}
                            >
                              {t("wiki.sendToCompile")}
                            </Button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="space-y-2">
                    <h4 className="text-xs font-semibold">{t("wiki.orphanNotesTitle")}</h4>
                    {lintReport.orphan_notes.length === 0 ? (
                      <p className="text-xs text-muted-foreground">{t("wiki.lintClean")}</p>
                    ) : (
                      <div className="flex flex-wrap gap-1.5">
                        {lintReport.orphan_notes.slice(0, 20).map((on) => (
                          <button
                            key={on.note_id}
                            type="button"
                            onClick={() => jumpToNote(on.note_id)}
                            className="rounded-lg border border-border/70 bg-card/70 px-2.5 py-1 text-xs hover:border-primary/40 hover:text-primary"
                          >
                            {on.title}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </>
              )}
            </div>
          )}

          {/* TAB 4: CONFIG & SCHEMA */}
          {tab === "config" && (
            <div className="space-y-4">
              <div className="space-y-1.5">
                <Label className="text-xs">{t("wiki.configGroup")}</Label>
                <Select value={cfgGroupId} onValueChange={(v) => v && setCfgGroupId(v)}>
                  <SelectTrigger className="h-9.5 rounded-xl bg-secondary">
                    <SelectValue>
                      {cfgGroupId === "__auto__"
                        ? t("wiki.configGroupAuto")
                        : (flatGroups.find((g) => g.id === cfgGroupId)?.label ??
                          t("wiki.configGroupAuto"))}
                    </SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="__auto__">{t("wiki.configGroupAuto")}</SelectItem>
                    {flatGroups.map((g) => (
                      <SelectItem key={g.id} value={g.id}>
                        {g.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <Field {...configForm.group("customSchema")} className="gap-1.5">
                <FieldLabel className="text-xs">{t("wiki.configCustomSchema")}</FieldLabel>
                <Textarea
                  rows={5}
                  className="rounded-xl bg-secondary text-xs"
                  placeholder={t("wiki.configCustomSchemaPlaceholder")}
                  value={cfgSchema}
                  onChange={(e) => setCfgSchema(e.target.value)}
                  {...configForm.field("customSchema")}
                />
                <FieldError {...configForm.error("customSchema")} />
              </Field>

              <div className="flex justify-end">
                <Button
                  size="sm"
                  className="rounded-xl"
                  disabled={savingCfg}
                  onClick={() => void handleSaveConfig()}
                >
                  <Save className="size-3.5" />
                  {t("wiki.configSave")}
                </Button>
              </div>

              {config && (
                <div className="space-y-1.5 rounded-2xl border border-border/60 bg-muted/30 p-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11.5px] font-semibold text-muted-foreground">
                      {t("wiki.configEffectivePreview")}
                    </span>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-7 rounded-lg text-[11px]"
                      onClick={() => {
                        void navigator.clipboard?.writeText(config.effective_schema);
                        toast.add({ title: t("wiki.schemaCopied"), type: "success" });
                      }}
                    >
                      <Copy className="size-3" />
                      {t("wiki.copySchema")}
                    </Button>
                  </div>
                  <pre className="max-h-48 overflow-y-auto whitespace-pre-wrap font-mono text-[11px] leading-5 text-muted-foreground">
                    {config.effective_schema}
                  </pre>
                </div>
              )}
            </div>
          )}
      </ResponsiveModalBody>
    </ResponsiveModal>
  );
}
