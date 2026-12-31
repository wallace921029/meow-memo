import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import ReactMarkdown from "react-markdown";
import remarkFrontmatter from "remark-frontmatter";
import remarkGfm from "remark-gfm";
import {
  ArrowLeft,
  BookOpen,
  Bot,
  Download,
  FilePenLine,
  FilePlus2,
  FolderInput,
  History,
  List,
  LoaderCircle,
  MessageSquareText,
  MoreHorizontal,
  Plus,
  Save,
  ScrollText,
  Search,
  Settings2,
  Share2,
  Sparkles,
  Stethoscope,
  Trash2,
  X,
  Zap,
} from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { downloadNote } from "@/lib/export-note";
import { parseFrontmatter, replaceFrontmatterBody } from "@/lib/frontmatter";
import { preprocessWikilinks, WIKI_KB_SCHEME, WIKI_NOTE_SCHEME } from "@/lib/wikilinks";
import {
  isWikiSystemPage,
  NO_TOPICS,
  readTopics,
  topicOf,
  type WikiTopic,
  type WikiTopics,
} from "@/lib/wiki-topics";
import { useIsMobile } from "@/hooks/use-mobile";
import { markIndexed, useEmbeddingProgress } from "@/hooks/use-embedding-progress";
import { useUnsavedChanges } from "@/hooks/use-unsaved-changes";
import { SidebarExpandLogoButton, SidebarPortal } from "@/components/layout/app-shell";
import { useHideMobileDock } from "@/components/layout/shell-sidebar-context";
import { MarkdownSlashEditor } from "@/components/notes/markdown-slash-editor";
import { NoteShareDialog } from "@/components/notes/note-share-dialog";
import { NoteLinksPanel } from "@/components/wiki/note-links-panel";
import { NoteRevisionsDialog } from "@/components/wiki/note-revisions-dialog";
import {
  detectWikilinkQuery,
  WikilinkAutocomplete,
  type WikiAutocompleteMatch,
} from "@/components/wiki/wikilink-autocomplete";
import { WikiPageList } from "@/components/wiki/wiki-page-list";
import {
  MoveToTopicDialog,
  OrganizeTopicsDialog,
  RenameTopicDialog,
} from "@/components/wiki/wiki-topic-dialogs";
import { WikiWorkbenchDialog } from "@/components/wiki/wiki-workbench-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { EmbeddingBadge } from "@/components/ui/embedding-badge";
import { Input } from "@/components/ui/input";
import { MeowEmptyCat } from "@/components/ui/meow-logo";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { toast } from "@/components/ui/toast";
import type {
  AutomationStatus,
  Note,
  NoteGroup,
  NoteLinksResponse,
  NoteSummary,
  WikiConfig,
  WikiQueryResult,
} from "@/types/api";

type WikiPageRef = Pick<Note, "id" | "title" | "is_shared" | "group_id">;
type WorkbenchTab = "compile" | "lint" | "config" | "query";

/** The most the server returns in one request. */
const PAGE_SIZE = 500;

/** All pages of the Wiki, or all that match. */
async function fetchWikiPages(
  params: { q?: string } = {},
  signal?: AbortSignal,
): Promise<NoteSummary[]> {
  const byId = new Map<string, NoteSummary>();
  for (let offset = 0; ; offset += PAGE_SIZE) {
    const { data } = await api.get<NoteSummary[]>("/notes", {
      params: { ...params, wiki_only: true, limit: PAGE_SIZE, offset },
      signal,
    });
    for (const note of data) byId.set(note.id, note);
    if (data.length < PAGE_SIZE) return [...byId.values()];
  }
}

export default function WikiPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const isMobile = useIsMobile();
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedId = searchParams.get("id");

  useHideMobileDock(Boolean(isMobile && selectedId));

  const [config, setConfig] = useState<WikiConfig | null>(null);
  const [automation, setAutomation] = useState<AutomationStatus | null>(null);
  const [pages, setPages] = useState<NoteSummary[]>([]);
  const [topics, setTopics] = useState<WikiTopics>(NO_TOPICS);
  const [allNotes, setAllNotes] = useState<NoteSummary[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [filterQuery, setFilterQuery] = useState("");
  const [drawerOpen, setDrawerOpen] = useState(false);

  // Active Wiki page state
  const [activeNote, setActiveNote] = useState<Note | null>(null);
  const [noteLinks, setNoteLinks] = useState<NoteLinksResponse | null>(null);
  const [loadingNote, setLoadingNote] = useState(false);
  const [editing, setEditing] = useState(false);
  const [creating, setCreating] = useState(false);
  // The new entry to open in the editor once it is loaded.
  const editOnLoadId = useRef<string | null>(null);
  const [draftTitle, setDraftTitle] = useState("");
  const [draftContent, setDraftContent] = useState("");
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [wikiAutoMatch, setWikiAutoMatch] = useState<WikiAutocompleteMatch | null>(null);
  const bodyInput = useRef<HTMLTextAreaElement>(null);

  // Inline Q&A home state
  const [question, setQuestion] = useState("");
  const [querying, setQuerying] = useState(false);
  const [queryResult, setQueryResult] = useState<WikiQueryResult | null>(null);
  const [saveTitle, setSaveTitle] = useState("");
  const [savingAnswer, setSavingAnswer] = useState(false);

  // Modals
  const [workbenchOpen, setWorkbenchOpen] = useState(false);
  const [workbenchTab, setWorkbenchTab] = useState<WorkbenchTab>("compile");
  const [revisionsOpen, setRevisionsOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<WikiPageRef | null>(null);
  const [shareTarget, setShareTarget] = useState<WikiPageRef | null>(null);
  const [moveTarget, setMoveTarget] = useState<WikiPageRef | null>(null);
  const [renameTarget, setRenameTarget] = useState<WikiTopic | null>(null);
  const [deleteTopicTarget, setDeleteTopicTarget] = useState<WikiTopic | null>(null);
  const [organizeOpen, setOrganizeOpen] = useState(false);

  const openWorkbench = (nextTab: WorkbenchTab) => {
    setWorkbenchTab(nextTab);
    setWorkbenchOpen(true);
  };

  const loadWorkspace = useCallback(async () => {
    try {
      const [cfgRes, autoRes, wikiPages, groupsRes, notesRes] = await Promise.all([
        api.get<WikiConfig>("/wiki/config"),
        api.get<AutomationStatus>("/wiki/automation"),
        fetchWikiPages(),
        api.get<NoteGroup[]>("/note-groups", { params: { wiki_only: true } }),
        api.get<NoteSummary[]>("/notes", { params: { limit: 300 } }),
      ]);
      setConfig(cfgRes.data);
      setAutomation(autoRes.data);
      setPages(wikiPages);
      setTopics(readTopics(groupsRes.data));
      setAllNotes(notesRes.data);
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  // Poll automation status while background auto-wiki is actively running
  useEffect(() => {
    if (!automation?.wiki_running) return;
    const timer = window.setInterval(() => {
      void loadWorkspace();
    }, 4000);
    return () => window.clearInterval(timer);
  }, [automation?.wiki_running, loadWorkspace]);

  const embeddingItems = useMemo(() => [...pages, activeNote], [pages, activeNote]);
  useEmbeddingProgress("note", embeddingItems, (ids) => {
    setPages((prev) => markIndexed(prev, ids));
    setActiveNote((prev) => prev && markIndexed([prev], ids)[0]);
  });

  const loadNoteDetail = useCallback(async (id: string) => {
    setLoadingNote(true);
    try {
      const [noteRes, linksRes] = await Promise.all([
        api.get<Note>(`/notes/${id}`),
        api.get<NoteLinksResponse>(`/notes/${id}/links`).catch(() => ({ data: null })),
      ]);
      setActiveNote(noteRes.data);
      setNoteLinks(linksRes.data);
      setDraftTitle(noteRes.data.title);
      setDraftContent(noteRes.data.content);
      setDirty(false);
      setEditing(editOnLoadId.current === id);
      if (editOnLoadId.current === id) editOnLoadId.current = null;
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
      setActiveNote(null);
    } finally {
      setLoadingNote(false);
    }
  }, []);

  useEffect(() => {
    if (selectedId) {
      void loadNoteDetail(selectedId);
    } else {
      setActiveNote(null);
      setNoteLinks(null);
      setEditing(false);
      setDirty(false);
    }
  }, [selectedId, loadNoteDetail]);

  const leaveEditor = () => {
    if (activeNote) {
      setDraftTitle(activeNote.title);
      setDraftContent(activeNote.content);
    }
    setDirty(false);
    setWikiAutoMatch(null);
    setEditing(false);
  };

  const unsavedChanges = useUnsavedChanges(dirty, leaveEditor);

  const selectPage = (id: string | null) => {
    setDrawerOpen(false);
    if (id) setSearchParams({ id });
    else setSearchParams({});
  };

  const wikiIdSet = useMemo(() => new Set(pages.map((p) => p.id)), [pages]);

  const indexPage = useMemo(
    () => pages.find((p) => ["index", "index.md"].includes(p.title.trim().toLowerCase())) ?? null,
    [pages],
  );
  const logPage = useMemo(
    () => pages.find((p) => ["log", "log.md"].includes(p.title.trim().toLowerCase())) ?? null,
    [pages],
  );

  const entries = useMemo(
    () =>
      pages
        .filter((p) => !isWikiSystemPage(p))
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at)),
    [pages],
  );

  /** Those with entries. A topic that was emptied is used again when its name is entered. */
  const usedTopics = useMemo(() => {
    const used = new Set(entries.map((p) => topicOf(topics, p)?.id));
    return topics.list.filter((topic) => used.has(topic.id));
  }, [entries, topics]);
  const topicCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const page of entries) {
      const name = topicOf(topics, page)?.name;
      if (name) counts.set(name, (counts.get(name) ?? 0) + 1);
    }
    return counts;
  }, [entries, topics]);

  // The titles match at once, the server adds the entries with a match in their text or tags.
  const query = filterQuery.trim();
  const [found, setFound] = useState<{ query: string; ids: Set<string> } | null>(null);
  useEffect(() => {
    if (!query) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const notes = await fetchWikiPages({ q: query }, controller.signal);
        setFound({ query, ids: new Set(notes.map((n) => n.id)) });
      } catch (err) {
        if (!controller.signal.aborted) toast.add({ title: getApiError(err), type: "error" });
      }
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [query]);
  const searching = Boolean(query) && found?.query !== query;
  const matches = useMemo(() => {
    if (!query) return null;
    const low = query.toLowerCase();
    const byTitle = entries.filter((p) => p.title.toLowerCase().includes(low));
    if (found?.query !== query) return byTitle;
    return [...byTitle, ...entries.filter((p) => found.ids.has(p.id) && !byTitle.includes(p))];
  }, [query, found, entries]);

  const frontmatter = useMemo(() => parseFrontmatter(draftContent), [draftContent]);
  const editorBody = useMemo(
    () => (frontmatter.hasFrontmatter ? frontmatter.body.replace(/^\r?\n+/, "") : draftContent),
    [frontmatter, draftContent],
  );

  const ensureWikiGroupId = async (): Promise<string | null> => {
    if (config?.wiki_group_id) return config.wiki_group_id;
    try {
      const created = await api.post<{ id: string }>("/note-groups", { name: "Wiki" });
      await api.put("/wiki/config", { wiki_group_id: created.data.id });
      await loadWorkspace();
      return created.data.id;
    } catch {
      return null;
    }
  };

  /** Asks before creating, so that no new entry is left behind if the user keeps editing. */
  const handleCreateWikiPage = (title = "") =>
    unsavedChanges.guard(() => void createWikiPage(title));

  const createWikiPage = async (title: string) => {
    if (creating) return;
    setCreating(true);
    try {
      const gid = await ensureWikiGroupId();
      const finalTitle = title.trim() || t("wiki.newPageTitle");
      const res = await api.post<Note>("/notes", {
        title: finalTitle,
        note_type: "md",
        content: `---\ntags:\n  - wiki\nstatus: wiki\n---\n\n# ${finalTitle}\n\n`,
        group_id: gid,
        tags: ["wiki"],
      });
      editOnLoadId.current = res.data.id;
      selectPage(res.data.id);
      // The lists follow, the new entry does not have to wait for them.
      void loadWorkspace();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setCreating(false);
    }
  };

  const handleSaveNote = async () => {
    if (!activeNote || saving) return;
    setSaving(true);
    try {
      const { data } = await api.patch<Note>(`/notes/${activeNote.id}`, {
        title: draftTitle.trim() || activeNote.title,
        content: draftContent,
        expected_version: activeNote.version,
      });
      setActiveNote(data);
      setDraftTitle(data.title);
      setDraftContent(data.content);
      setDirty(false);
      setWikiAutoMatch(null);
      setEditing(false);
      toast.add({ title: t("common.saved"), type: "success" });
      const linksRes = await api
        .get<NoteLinksResponse>(`/notes/${data.id}/links`)
        .catch(() => ({ data: null }));
      setNoteLinks(linksRes.data);
      void loadWorkspace();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteNote = async () => {
    if (!deleteTarget) return;
    try {
      await api.delete(`/notes/${deleteTarget.id}`);
      toast.add({ title: t("wiki.pageDeleted"), type: "success" });
      setDeleteTarget(null);
      if (selectedId === deleteTarget.id) {
        unsavedChanges.release();
        selectPage(null);
      }
      await loadWorkspace();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    }
  };

  const jumpToTargetNote = (noteId: string) => {
    if (wikiIdSet.has(noteId)) {
      selectPage(noteId);
    } else {
      navigate(`/notes?id=${noteId}`);
    }
  };

  const openWikilinkNote = (ref: string) => {
    const outlink = noteLinks?.outlinks.find(
      (l) =>
        l.target_type === "note" &&
        (l.target_ref.toLowerCase() === ref.toLowerCase() || l.target_note_id === ref),
    );
    if (outlink?.target_note_id) {
      jumpToTargetNote(outlink.target_note_id);
      return;
    }
    const local = [...pages, ...allNotes].find(
      (n) => n.id === ref || n.title.trim().toLowerCase() === ref.trim().toLowerCase(),
    );
    if (local) {
      jumpToTargetNote(local.id);
      return;
    }
    handleCreateWikiPage(ref);
  };

  const openWikilinkKb = (ref: string) => {
    const outlink = noteLinks?.outlinks.find(
      (l) =>
        l.target_type === "knowledge" &&
        (l.target_ref.toLowerCase() === ref.toLowerCase() || l.target_knowledge_doc_id === ref),
    );
    navigate(`/knowledge/${outlink?.target_knowledge_doc_id ?? ref}`);
  };

  const handleInsertWikilink = (insertion: string) => {
    if (!wikiAutoMatch) return;
    const nextBody =
      editorBody.slice(0, wikiAutoMatch.startIndex) +
      insertion +
      editorBody.slice(wikiAutoMatch.endIndex);
    setDraftContent(replaceFrontmatterBody(draftContent, nextBody));
    setDirty(true);
    setWikiAutoMatch(null);
    const nextCaret = wikiAutoMatch.startIndex + insertion.length;
    requestAnimationFrame(() => {
      const el = bodyInput.current;
      if (el) {
        el.focus();
        el.setSelectionRange(nextCaret, nextCaret);
      }
    });
  };

  const handleQuery = async () => {
    if (!question.trim() || querying) return;
    setQuerying(true);
    setQueryResult(null);
    try {
      const { data } = await api.post<WikiQueryResult>("/wiki/query", {
        question: question.trim(),
      });
      setQueryResult(data);
      setSaveTitle(data.suggested_title);
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setQuerying(false);
    }
  };

  const handleSaveAnswer = async () => {
    if (!queryResult || !saveTitle.trim() || savingAnswer) return;
    setSavingAnswer(true);
    try {
      const { data } = await api.post<Note>("/wiki/save-answer", {
        title: saveTitle.trim(),
        content: queryResult.answer,
      });
      toast.add({ title: t("wiki.savedToWiki"), type: "success" });
      await loadWorkspace();
      selectPage(data.id);
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setSavingAnswer(false);
    }
  };

  const editPage = (id: string) => {
    if (activeNote?.id === id) {
      setDrawerOpen(false);
      setEditing(true);
      return;
    }
    unsavedChanges.guard(() => {
      editOnLoadId.current = id;
      selectPage(id);
    });
  };

  const handleExportPage = async (page: WikiPageRef) => {
    try {
      await downloadNote(page.id, page.title);
    } catch (err) {
      toast.add({ title: getApiError(err, t("notes.exportFailed")), type: "error" });
    }
  };

  const setPageShared = (id: string, shared: boolean) => {
    setPages((prev) => prev.map((p) => (p.id === id ? { ...p, is_shared: shared } : p)));
    setActiveNote((prev) => (prev?.id === id ? { ...prev, is_shared: shared } : prev));
  };

  /** The entries keep their version, only the table of contents is written. */
  const handleTopicsChanged = () => {
    void loadWorkspace();
    if (indexPage && selectedId === indexPage.id && !dirty) void loadNoteDetail(indexPage.id);
  };

  const handleDeleteTopic = async () => {
    if (!deleteTopicTarget) return;
    try {
      await api.delete(`/wiki/topics/${deleteTopicTarget.id}`);
      setDeleteTopicTarget(null);
      handleTopicsChanged();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    }
  };

  /** The same for a row of the list and for the open entry. */
  const pageMenuItems = (page: WikiPageRef) => (
    <>
      <DropdownMenuItem
        onClick={() => {
          setDrawerOpen(false);
          setShareTarget(page);
        }}
      >
        <Share2 className={`size-3.5 ${page.is_shared ? "text-primary" : ""}`} />
        {t("notes.shareNote")}
      </DropdownMenuItem>
      <DropdownMenuItem onClick={() => void handleExportPage(page)}>
        <Download className="size-3.5" />
        {t("notes.exportMd")}
      </DropdownMenuItem>
      {!isWikiSystemPage(page) && (
        <DropdownMenuItem
          onClick={() => {
            setDrawerOpen(false);
            setMoveTarget(page);
          }}
        >
          <FolderInput className="size-3.5" />
          {t("wiki.moveToTopic")}
        </DropdownMenuItem>
      )}
      <DropdownMenuSeparator />
      <DropdownMenuItem
        variant="destructive"
        onClick={() => {
          setDrawerOpen(false);
          setDeleteTarget(page);
        }}
      >
        <Trash2 className="size-3.5" />
        {t("notes.moveToTrash")}
      </DropdownMenuItem>
    </>
  );

  const moreMenu = (
    <DropdownMenu>
      <SimpleTooltip content={t("notes.moreActions")} side="bottom">
        <DropdownMenuTrigger className="flex size-8.5 shrink-0 items-center justify-center rounded-[11px] text-muted-foreground transition-colors outline-none hover:bg-foreground/[0.06] hover:text-foreground">
          <MoreHorizontal className="size-4" />
        </DropdownMenuTrigger>
      </SimpleTooltip>
      <DropdownMenuContent align="end" className="w-48">
        <DropdownMenuItem onClick={() => openWorkbench("compile")}>
          <Sparkles className="size-3.5 text-primary" />
          {t("wiki.compileToWiki")}
        </DropdownMenuItem>
        <DropdownMenuItem onClick={() => openWorkbench("lint")}>
          <Stethoscope className="size-3.5" />
          {t("wiki.tabLint")}
        </DropdownMenuItem>
        <DropdownMenuItem onClick={() => openWorkbench("config")}>
          <Settings2 className="size-3.5" />
          {t("wiki.tabConfig")}
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={() => navigate("/settings/automation")}>
          <Zap className="size-3.5" />
          {t("wiki.openAutomation")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );

  const sidebarBody = (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <div className="flex items-center gap-1.5 px-1 pb-2.5 md:px-0">
        <div className="glass-pill flex h-8.5 min-w-0 flex-1 items-center gap-2 rounded-[11px] px-2.5 transition-colors focus-within:border-primary/60">
          {searching ? (
            <LoaderCircle className="size-3.5 shrink-0 animate-spin text-muted-foreground/75" />
          ) : (
            <Search className="size-3.5 shrink-0 text-muted-foreground/75" />
          )}
          <input
            placeholder={t("wiki.filterPagesPlaceholder")}
            value={filterQuery}
            onChange={(e) => setFilterQuery(e.target.value)}
            className="min-w-0 flex-1 bg-transparent text-xs text-foreground outline-none placeholder:text-muted-foreground/70"
          />
          {filterQuery && (
            <button
              type="button"
              onClick={() => setFilterQuery("")}
              className="text-muted-foreground hover:text-foreground"
            >
              <X className="size-3.5" />
            </button>
          )}
        </div>

        <SimpleTooltip content={t("wiki.newPage")} side="bottom">
          <Button
            size="icon-sm"
            className="size-8.5 shrink-0 rounded-[11px] shadow-2xs"
            onClick={() => handleCreateWikiPage()}
            disabled={creating}
          >
            <Plus className="size-4" />
          </Button>
        </SimpleTooltip>

        {moreMenu}
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto pr-0.5 pb-16 md:pb-4">
        {/* Quick Pinned Wiki Views */}
        <div className="space-y-0.5">
          <button
            type="button"
            onClick={() => selectPage(null)}
            className={`flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left text-[13px] font-medium transition-colors ${
              !selectedId
                ? "glass-active-row text-primary"
                : "text-foreground/85 hover:bg-foreground/[0.045]"
            }`}
          >
            <MessageSquareText className="size-4 shrink-0 text-primary" />
            <span className="flex-1 truncate">{t("wiki.pageHome")}</span>
          </button>

          {indexPage && (
            <button
              type="button"
              onClick={() => selectPage(indexPage.id)}
              className={`flex w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-left text-[13px] font-medium transition-colors ${
                selectedId === indexPage.id
                  ? "glass-active-row text-primary"
                  : "text-foreground/80 hover:bg-foreground/[0.045]"
              }`}
            >
              <BookOpen className="size-3.5 shrink-0 text-cyan-600 dark:text-cyan-400" />
              <span className="flex-1 truncate">{t("wiki.openIndex")}</span>
            </button>
          )}

          {logPage && (
            <button
              type="button"
              onClick={() => selectPage(logPage.id)}
              className={`flex w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-left text-[13px] font-medium transition-colors ${
                selectedId === logPage.id
                  ? "glass-active-row text-primary"
                  : "text-foreground/80 hover:bg-foreground/[0.045]"
              }`}
            >
              <ScrollText className="size-3.5 shrink-0 text-muted-foreground" />
              <span className="flex-1 truncate">{t("wiki.openLog")}</span>
            </button>
          )}
        </div>

        <WikiPageList
          pages={entries}
          topics={topics}
          matches={matches}
          loading={loadingList}
          selectedId={selectedId}
          onSelect={selectPage}
          onRenameTopic={(topic) => {
            setDrawerOpen(false);
            setRenameTarget(topic);
          }}
          onDeleteTopic={(topic) => {
            setDrawerOpen(false);
            setDeleteTopicTarget(topic);
          }}
          onOrganize={
            config?.has_active_llm
              ? () => {
                  setDrawerOpen(false);
                  setOrganizeOpen(true);
                }
              : undefined
          }
          renderMenu={(p) => (
            <>
              <DropdownMenuItem onClick={() => editPage(p.id)}>
                <FilePenLine className="size-3.5" />
                {t("common.edit")}
              </DropdownMenuItem>
              {pageMenuItems(p)}
            </>
          )}
        />
      </div>
    </div>
  );

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col overflow-hidden bg-transparent">
      <SidebarPortal>{sidebarBody}</SidebarPortal>

      {/* Mobile Drawer for Wiki Pages */}
      <Sheet open={drawerOpen} onOpenChange={setDrawerOpen}>
        <SheetContent side="left" className="glass-popover flex w-80 flex-col p-4">
          <SheetHeader className="px-0 pt-0 pb-2 text-left">
            <SheetTitle className="flex items-center gap-2 text-base">
              <Sparkles className="size-4 text-primary" />
              {t("nav.wiki")}
            </SheetTitle>
          </SheetHeader>
          {sidebarBody}
        </SheetContent>
      </Sheet>

      {/* Main Content Area */}
      {!selectedId ? (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
          {/* Header Bar */}
          <div className="flex h-12.5 shrink-0 items-center gap-2 border-b border-border/60 px-4">
            <SidebarExpandLogoButton />
            <Button
              variant="ghost"
              size="icon-sm"
              className="rounded-xl md:hidden"
              onClick={() => setDrawerOpen(true)}
              aria-label={t("wiki.pagesList")}
            >
              <List className="size-4" />
            </Button>
            <div className="flex min-w-0 flex-1 items-center gap-2">
              <Sparkles className="size-4 shrink-0 text-primary" />
              <h1 className="truncate text-sm font-semibold">{t("wiki.pageHome")}</h1>
              {config?.has_active_llm && config.active_llm_model && (
                <Badge
                  variant="secondary"
                  className="hidden rounded-lg font-mono text-[10.5px] sm:inline-flex"
                >
                  <Bot className="mr-1 size-3 text-primary" />
                  {config.active_llm_model}
                </Badge>
              )}
            </div>
            <div className="flex items-center gap-1 md:hidden">{moreMenu}</div>
          </div>

          {/* Q&A Home + Overview */}
          <div className="flex-1 overflow-y-auto px-4 py-6 pb-[calc(6rem+env(safe-area-inset-bottom))] sm:px-8 md:pb-10">
            <div className="mx-auto max-w-3xl space-y-6">
              {/* Auto-Wiki live banner */}
              {automation?.wiki_running && (
                <div className="flex items-center gap-2.5 rounded-2xl border border-primary/30 bg-primary/[0.06] px-4 py-2.5 text-xs text-primary">
                  <LoaderCircle className="size-4 shrink-0 animate-spin" />
                  <span className="min-w-0 flex-1 truncate font-medium">
                    {automation.wiki_current_item
                      ? t("automation.wikiRunningItem", {
                          title: automation.wiki_current_item,
                          remaining: automation.wiki_queue_pending,
                        })
                      : t("automation.wikiRunningGeneric", {
                          remaining: automation.wiki_queue_pending,
                        })}
                  </span>
                </div>
              )}

              {/* No active LLM banner */}
              {config && !config.has_active_llm && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-500/30 bg-amber-500/[0.06] px-4 py-3 text-xs text-amber-800 dark:text-amber-200">
                  <span className="flex-1 leading-5">{t("wiki.noLlmNotice")}</span>
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-8 shrink-0 rounded-xl text-xs"
                    onClick={() => navigate("/settings/llm")}
                  >
                    <Bot className="size-3.5" />
                    {t("llm.goConfigure")}
                  </Button>
                </div>
              )}

              {/* Main Q&A Input Card */}
              <div className="glass-card space-y-3 rounded-3xl p-5 sm:p-6">
                <div>
                  <h2 className="text-base font-semibold tracking-tight">{t("wiki.title")}</h2>
                  <p className="mt-0.5 text-xs text-muted-foreground">{t("wiki.subtitle")}</p>
                </div>
                <div className="flex gap-2">
                  <Input
                    className="h-10.5 flex-1 rounded-2xl bg-background/85 text-sm"
                    placeholder={t("wiki.queryPlaceholder")}
                    value={question}
                    onChange={(e) => setQuestion(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        void handleQuery();
                      }
                    }}
                  />
                  <Button
                    className="h-10.5 shrink-0 rounded-2xl px-4"
                    disabled={querying || !question.trim() || !config?.has_active_llm}
                    onClick={() => void handleQuery()}
                  >
                    {querying ? (
                      <LoaderCircle className="size-4 animate-spin" />
                    ) : (
                      <Sparkles className="size-4" />
                    )}
                    <span className="hidden sm:inline">
                      {querying ? t("wiki.querying") : t("wiki.queryAction")}
                    </span>
                  </Button>
                </div>

                {queryResult && (
                  <div className="space-y-4 rounded-2xl border border-border/70 bg-background/80 p-4">
                    <div className="prose prose-sm dark:prose-invert max-w-none text-xs leading-relaxed">
                      <ReactMarkdown
                        remarkPlugins={[remarkGfm]}
                        components={{
                          a: ({ href, children }) => {
                            if (href?.startsWith(WIKI_KB_SCHEME)) {
                              const ref = decodeURIComponent(href.slice(WIKI_KB_SCHEME.length));
                              const matched = queryResult.cited_documents.find(
                                (d) => d.document_id === ref || d.title === ref,
                              );
                              return (
                                <button
                                  type="button"
                                  onClick={() =>
                                    navigate(`/knowledge/${matched?.document_id ?? ref}`)
                                  }
                                  className="mx-0.5 inline-flex items-center rounded-md border border-cyan-500/35 bg-cyan-500/10 px-1.5 py-0.5 text-[11px] font-medium text-cyan-700 hover:bg-cyan-500/20 dark:text-cyan-300"
                                >
                                  {children}
                                </button>
                              );
                            }
                            if (href?.startsWith(WIKI_NOTE_SCHEME)) {
                              const ref = decodeURIComponent(href.slice(WIKI_NOTE_SCHEME.length));
                              const matched = queryResult.cited_notes.find(
                                (n) => n.note_id === ref || n.title === ref,
                              );
                              return (
                                <button
                                  type="button"
                                  onClick={() =>
                                    matched ? jumpToTargetNote(matched.note_id) : openWikilinkNote(ref)
                                  }
                                  className="mx-0.5 inline-flex items-center rounded-md border border-violet-500/35 bg-violet-500/10 px-1.5 py-0.5 text-[11px] font-medium text-violet-700 hover:bg-violet-500/20 dark:text-violet-300"
                                >
                                  {children}
                                </button>
                              );
                            }
                            return (
                              <a href={href} target="_blank" rel="noreferrer">
                                {children}
                              </a>
                            );
                          },
                        }}
                      >
                        {preprocessWikilinks(queryResult.answer)}
                      </ReactMarkdown>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 border-t border-border/60 pt-3">
                      <Input
                        className="h-8.5 min-w-44 flex-1 rounded-xl bg-secondary text-xs"
                        value={saveTitle}
                        onChange={(e) => setSaveTitle(e.target.value)}
                        placeholder={t("wiki.suggestedTitle")}
                      />
                      <Button
                        size="sm"
                        className="h-8.5 rounded-xl text-xs"
                        disabled={savingAnswer || !saveTitle.trim()}
                        onClick={() => void handleSaveAnswer()}
                      >
                        <FilePlus2 className="size-3.5" />
                        {savingAnswer ? t("wiki.savingToWiki") : t("wiki.saveToWiki")}
                      </Button>
                    </div>
                  </div>
                )}
              </div>

              {/* Stats & Quick Actions Strip */}
              {automation && (
                <div className="grid grid-cols-3 gap-2.5">
                  <button
                    type="button"
                    onClick={() => setDrawerOpen(true)}
                    className="glass-card rounded-2xl p-3.5 text-left transition-colors hover:border-primary/40"
                  >
                    <div className="font-mono text-lg font-bold">{entries.length}</div>
                    <div className="text-[11px] text-muted-foreground">{t("wiki.pagesList")}</div>
                  </button>
                  <button
                    type="button"
                    onClick={() => openWorkbench("compile")}
                    className="glass-card rounded-2xl p-3.5 text-left transition-colors hover:border-primary/40"
                  >
                    <div className="font-mono text-lg font-bold text-cyan-600 dark:text-cyan-400">
                      {automation.wiki_compiled_docs}
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      {t("wiki.statCitedDocs")}
                    </div>
                  </button>
                  <button
                    type="button"
                    onClick={() => openWorkbench("compile")}
                    className="glass-card rounded-2xl p-3.5 text-left transition-colors hover:border-primary/40"
                  >
                    <div className="font-mono text-lg font-bold text-amber-600 dark:text-amber-400">
                      {automation.wiki_uncompiled_docs}
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      {t("wiki.statUncompiledDocs")}
                    </div>
                  </button>
                </div>
              )}

              {/* Recent Wiki Pages or Empty State */}
              {entries.length === 0 ? (
                <div className="flex flex-col items-center rounded-3xl border border-dashed border-border/80 bg-card/50 px-6 py-10 text-center">
                  <MeowEmptyCat variant="sleeping" size={64} className="mb-3 opacity-90" />
                  <h3 className="text-sm font-semibold">{t("wiki.pagesEmptyTitle")}</h3>
                  <p className="mt-1.5 max-w-md text-xs leading-5 text-muted-foreground">
                    {t("wiki.pagesEmptyDesc")}
                  </p>
                  <div className="mt-4 flex flex-wrap justify-center gap-2">
                    <Button
                      size="sm"
                      className="rounded-xl"
                      onClick={() => openWorkbench("compile")}
                    >
                      <Sparkles className="size-3.5" />
                      {t("wiki.compileToWiki")}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      className="rounded-xl"
                      onClick={() => handleCreateWikiPage()}
                      disabled={creating}
                    >
                      <Plus className="size-3.5" />
                      {t("wiki.newPage")}
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between px-1">
                    <h3 className="text-xs font-semibold text-muted-foreground">
                      {t("wiki.recentPages")}
                    </h3>
                    {indexPage && (
                      <button
                        type="button"
                        onClick={() => selectPage(indexPage.id)}
                        className="text-xs font-medium text-primary hover:underline"
                      >
                        {t("wiki.openIndex")}
                      </button>
                    )}
                  </div>
                  <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                    {entries.slice(0, 8).map((p) => (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => selectPage(p.id)}
                        className="glass-card flex flex-col gap-1.5 rounded-2xl p-3.5 text-left transition-colors hover:border-primary/40"
                      >
                        <div className="flex items-center gap-2">
                          <span className="min-w-0 flex-1 truncate text-sm font-semibold">
                            {p.title}
                          </span>
                          <EmbeddingBadge status={p.embedding_status} side="top" />
                        </div>
                        {p.excerpt && (
                          <p className="line-clamp-2 text-xs leading-5 text-muted-foreground">
                            {p.excerpt}
                          </p>
                        )}
                        <div className="mt-auto pt-1 text-[10.5px] text-muted-foreground/80">
                          {dayjs(p.updated_at).format("YYYY-MM-DD HH:mm")}
                        </div>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      ) : (
        /* Wiki Page Reader & Editor */
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
          <div className="flex h-12.5 shrink-0 items-center gap-1.5 border-b border-border/60 px-3 sm:px-4">
            <SidebarExpandLogoButton />
            <Button
              variant="ghost"
              size="icon-sm"
              className="rounded-xl md:hidden"
              onClick={() => selectPage(null)}
              aria-label={t("wiki.backToHome")}
            >
              <ArrowLeft className="size-4" />
            </Button>

            {editing ? (
              <Input
                value={draftTitle}
                onChange={(e) => {
                  setDraftTitle(e.target.value);
                  setDirty(true);
                }}
                className="h-8 min-w-0 flex-1 rounded-xl bg-secondary/80 text-sm font-semibold"
              />
            ) : (
              <h1 className="min-w-0 flex-1 truncate text-sm font-semibold">
                {activeNote?.title ?? t("common.loading")}
              </h1>
            )}

            <EmbeddingBadge status={activeNote?.embedding_status} side="bottom" />

            {editing ? (
              <>
                <Button
                  variant="outline"
                  size="sm"
                  className="h-8 shrink-0 rounded-[10px] px-3 text-xs"
                  disabled={saving}
                  onClick={() => unsavedChanges.guard(leaveEditor)}
                >
                  {t("common.cancel")}
                </Button>
                <Button
                  size="sm"
                  className="h-8 shrink-0 rounded-[10px] px-3 text-xs"
                  disabled={saving || !dirty}
                  onClick={() => void handleSaveNote()}
                >
                  <Save className="size-3.5" />
                  {saving ? t("common.saving") : t("common.save")}
                </Button>
              </>
            ) : (
              <>
                <SimpleTooltip content={t("wiki.revisionsTitle")} side="bottom">
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    className="rounded-xl text-muted-foreground"
                    onClick={() => setRevisionsOpen(true)}
                    aria-label={t("wiki.revisionsTitle")}
                  >
                    <History className="size-4" />
                  </Button>
                </SimpleTooltip>
                <DropdownMenu>
                  <DropdownMenuTrigger
                    aria-label={t("notes.moreActions")}
                    className="flex size-8 shrink-0 items-center justify-center rounded-xl text-muted-foreground transition-colors outline-none hover:bg-foreground/[0.06] hover:text-foreground"
                  >
                    <MoreHorizontal className="size-4" />
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end" className="w-44">
                    {activeNote && pageMenuItems(activeNote)}
                  </DropdownMenuContent>
                </DropdownMenu>
                <Button
                  variant="outline"
                  size="sm"
                  aria-label={t("common.edit")}
                  className="h-8 shrink-0 rounded-[10px] px-2 text-xs sm:px-3"
                  disabled={!activeNote}
                  onClick={() => setEditing(true)}
                >
                  <FilePenLine className="size-3.5" />
                  <span className="hidden sm:inline">{t("common.edit")}</span>
                </Button>
              </>
            )}
          </div>

          {loadingNote ? (
            <div className="flex flex-1 items-center justify-center text-xs text-muted-foreground">
              {t("common.loading")}
            </div>
          ) : editing ? (
            <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden">
              <MarkdownSlashEditor
                inputRef={bodyInput}
                value={editorBody}
                onChange={(nextBody) => {
                  setDraftContent(replaceFrontmatterBody(draftContent, nextBody));
                  setDirty(true);
                  const caret = bodyInput.current?.selectionStart ?? nextBody.length;
                  setWikiAutoMatch(detectWikilinkQuery(nextBody, caret));
                }}
                className="h-full w-full"
              />
              <WikilinkAutocomplete
                match={wikiAutoMatch}
                notes={allNotes}
                currentNoteId={activeNote?.id}
                onSelect={handleInsertWikilink}
                onClose={() => setWikiAutoMatch(null)}
              />
            </div>
          ) : (
            <div className="markdown-body flex-1 overflow-y-auto px-5 py-6 pb-[calc(env(safe-area-inset-bottom)+28px)] sm:px-8">
              <div className="mx-auto max-w-3xl">
                <ReactMarkdown
                  remarkPlugins={[remarkGfm, remarkFrontmatter]}
                  components={{
                    a: ({ href, children, ...props }) => {
                      if (href?.startsWith(WIKI_NOTE_SCHEME)) {
                        const ref = decodeURIComponent(href.slice(WIKI_NOTE_SCHEME.length));
                        const outlink = noteLinks?.outlinks.find(
                          (l) =>
                            l.target_type === "note" &&
                            (l.target_ref.toLowerCase() === ref.toLowerCase() ||
                              l.target_note_id === ref),
                        );
                        const exists =
                          Boolean(outlink && !outlink.is_broken) ||
                          [...pages, ...allNotes].some(
                            (n) =>
                              n.id === ref ||
                              n.title.trim().toLowerCase() === ref.trim().toLowerCase(),
                          );
                        return (
                          <button
                            type="button"
                            onClick={() => openWikilinkNote(ref)}
                            className={`mx-0.5 inline-flex items-center rounded-md border px-1.5 py-0.5 text-[12.5px] font-medium align-baseline transition-colors ${
                              exists
                                ? "border-violet-500/35 bg-violet-500/10 text-violet-700 hover:bg-violet-500/20 dark:text-violet-300"
                                : "border-dashed border-rose-500/45 bg-rose-500/8 text-rose-700 hover:bg-rose-500/15 dark:text-rose-300"
                            }`}
                          >
                            {children}
                          </button>
                        );
                      }
                      if (href?.startsWith(WIKI_KB_SCHEME)) {
                        const ref = decodeURIComponent(href.slice(WIKI_KB_SCHEME.length));
                        return (
                          <button
                            type="button"
                            onClick={() => openWikilinkKb(ref)}
                            className="mx-0.5 inline-flex items-center rounded-md border border-cyan-500/35 bg-cyan-500/10 px-1.5 py-0.5 text-[12.5px] font-medium text-cyan-700 align-baseline transition-colors hover:bg-cyan-500/20 dark:text-cyan-300"
                          >
                            {children}
                          </button>
                        );
                      }
                      return (
                        <a href={href} target="_blank" rel="noreferrer" {...props}>
                          {children}
                        </a>
                      );
                    },
                  }}
                >
                  {preprocessWikilinks(editorBody)}
                </ReactMarkdown>

                <NoteLinksPanel
                  links={noteLinks}
                  onOpenNote={jumpToTargetNote}
                  onOpenKnowledgeDoc={(docId) => navigate(`/knowledge/${docId}`)}
                  onCreateMissingNote={(missingTitle) => handleCreateWikiPage(missingTitle)}
                />
              </div>
            </div>
          )}
        </div>
      )}

      <WikiWorkbenchDialog
        open={workbenchOpen}
        onOpenChange={setWorkbenchOpen}
        initialTab={workbenchTab}
        onOpenNote={jumpToTargetNote}
        onWikiMutated={() => {
          void loadWorkspace();
          if (selectedId && !dirty) void loadNoteDetail(selectedId);
        }}
      />

      <NoteRevisionsDialog
        open={revisionsOpen}
        onOpenChange={setRevisionsOpen}
        note={activeNote}
        onRestored={(updated) => {
          setActiveNote(updated);
          setDraftTitle(updated.title);
          setDraftContent(updated.content);
          setDirty(false);
          void loadWorkspace();
        }}
      />

      <NoteShareDialog
        open={Boolean(shareTarget)}
        onOpenChange={(open) => !open && setShareTarget(null)}
        noteId={shareTarget?.id ?? null}
        noteTitle={shareTarget?.title ?? ""}
        onShareStatusChanged={setPageShared}
      />

      <MoveToTopicDialog
        target={
          moveTarget && {
            id: moveTarget.id,
            title: moveTarget.title,
            topic: topicOf(topics, moveTarget),
          }
        }
        topics={usedTopics}
        onClose={() => setMoveTarget(null)}
        onChanged={handleTopicsChanged}
      />

      <RenameTopicDialog
        topic={renameTarget}
        onClose={() => setRenameTarget(null)}
        onChanged={handleTopicsChanged}
      />

      <OrganizeTopicsDialog
        open={organizeOpen}
        counts={topicCounts}
        onClose={() => setOrganizeOpen(false)}
        onChanged={handleTopicsChanged}
      />

      {unsavedChanges.dialog}

      <ConfirmDialog
        open={Boolean(deleteTopicTarget)}
        onOpenChange={(open) => !open && setDeleteTopicTarget(null)}
        title={t("wiki.deleteTopicTitle")}
        description={t("wiki.deleteTopicDesc", { topic: deleteTopicTarget?.name ?? "" })}
        confirmLabel={t("common.delete")}
        destructive
        onConfirm={() => void handleDeleteTopic()}
      />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title={t("wiki.deletePageTitle")}
        description={t("wiki.deletePageDesc", { title: deleteTarget?.title ?? "" })}
        confirmLabel={t("common.delete")}
        destructive
        onConfirm={() => void handleDeleteNote()}
      />
    </div>
  );
}
