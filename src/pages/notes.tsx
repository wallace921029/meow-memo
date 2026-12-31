import { useAbortableLoad } from "@/hooks/use-abortable-load";
import { NotePlans } from "@/components/notes/note-plans";
import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { AnimatePresence, motion } from "motion/react";
import { ExternalLink, FolderPlus, ListTree, Plus, X } from "lucide-react";
import axios from "axios";
import { useAuth } from "@/context/auth-context";
import { SPRING_GENTLE, SPRING_SNAPPY } from "@/lib/motion";
import { api, getApiError } from "@/lib/api";
import { downloadNote } from "@/lib/export-note";
import { formatFileSizeLimit, getUserLevelMeta, MIB } from "@/lib/user-levels";
import {
  coerceMetaInputValue,
  deriveTitleFromContent,
  parseFrontmatter,
  removeFrontmatterProperty,
  replaceFrontmatterBody,
  upsertFrontmatterProperty,
  type FrontmatterEntry,
} from "@/lib/frontmatter";
import type {
  AccessRole,
  FileAsset,
  Note,
  NoteGroup,
  NoteLinksResponse,
  NoteSummary,
  UserBrief,
} from "@/types/api";
import { WikilinkAutocomplete } from "@/components/wiki/wikilink-autocomplete";
import { detectWikilinkQuery, type WikiAutocompleteMatch } from "@/components/wiki/wikilink-query";
import { Button } from "@/components/ui/button";
import { MeowEmptyCat } from "@/components/ui/meow-logo";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { toast } from "@/components/ui/toast";
import { TruncatedText } from "@/components/ui/truncated-tooltip";
import { SidebarExpandLogoButton } from "@/components/layout/app-shell";
import { useHideMobileDock } from "@/components/layout/shell-sidebar-context";
import {
  MarkdownSlashEditor,
  type EditorScrollSyncPayload,
} from "@/components/notes/markdown-slash-editor";
import {
  NoteDialogs,
  type NoteConflict,
  type NoteDialogsActions,
} from "@/components/notes/note-dialogs";
import {
  NoteHeader,
  type EditorViewMode,
  type NoteHeaderActions,
} from "@/components/notes/note-header";
import { NotePreview, type NotePreviewActions } from "@/components/notes/note-preview";
import { NotesSidebar, type NotesSidebarActions } from "@/components/notes/notes-sidebar";
import { markIndexed, useEmbeddingProgress } from "@/hooks/use-embedding-progress";
import { useStableHandlers } from "@/hooks/use-stable-handlers";
import { useUnsavedChanges } from "@/hooks/use-unsaved-changes";
import { useAttachments } from "@/components/files/use-attachments";
import { markdownFiles } from "@/components/files/markdown-files";
import { buildMarkdownReference } from "@/lib/files";

interface OutlineHeading {
  line: number;
  level: number;
  text: string;
}

function extractMarkdownHeadings(markdown: string): OutlineHeading[] {
  const headings: OutlineHeading[] = [];
  const lines = markdown.split("\n");
  let inFence = false;
  let fenceChar = "";

  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i];
    const fenceMatch = raw.match(/^\s*(```+|~~~+)/);
    if (fenceMatch) {
      const ch = fenceMatch[1][0];
      if (!inFence) {
        inFence = true;
        fenceChar = ch;
      } else if (ch === fenceChar) {
        inFence = false;
        fenceChar = "";
      }
      continue;
    }
    if (inFence) continue;

    const match = raw.match(/^(#{1,4})\s+(.+?)\s*#*\s*$/);
    if (!match) continue;

    const level = match[1].length;
    const text = match[2]
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
      .replace(/[*_`~]+/g, "")
      .trim();
    if (text) {
      headings.push({ line: i + 1, level, text });
    }
  }
  return headings;
}

const DEFAULT_META_KEYS = new Set(["tags", "status", "created"]);

function isUntitledPlaceholder(t: string): boolean {
  const s = t.trim();
  return s === "" || s === "未命名笔记" || s === "无标题笔记" || s === "Untitled Note";
}

function collectAncestorGroupIds(
  groups: NoteGroup[],
  targetId: string,
  trail: string[] = [],
): string[] | null {
  for (const g of groups) {
    const nextTrail = [...trail, g.id];
    if (g.id === targetId) return nextTrail;
    const found = collectAncestorGroupIds(g.children, targetId, nextTrail);
    if (found) return found;
  }
  return null;
}

function buildGroupBreadcrumb(
  groups: NoteGroup[],
  targetId: string,
  trail: string[] = [],
): string[] | null {
  for (const g of groups) {
    const nextTrail = [...trail, g.name];
    if (g.id === targetId) return nextTrail;
    const found = buildGroupBreadcrumb(g.children, targetId, nextTrail);
    if (found) return found;
  }
  return null;
}

function buildGroupNameMap(groups: NoteGroup[], map = new Map<string, string>()): Map<string, string> {
  for (const g of groups) {
    map.set(g.id, g.name);
    if (g.children.length > 0) buildGroupNameMap(g.children, map);
  }
  return map;
}

export default function NotesPage() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const { user, refreshMe } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedNoteId = searchParams.get("id");

  const [groups, setGroups] = useState<NoteGroup[]>([]);
  const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set());

  const [notes, setNotes] = useState<NoteSummary[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  useHideMobileDock(Boolean(selectedNoteId));
  const [activeNote, setActiveNote] = useState<Note | null>(null);
  const [loadingNote, setLoadingNote] = useState(!!selectedNoteId);

  // Draft editor fields
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [groupId, setGroupId] = useState<string>("");
  const [dirty, setDirty] = useState(false);
  const [insertedImages, setInsertedImages] = useState<Set<string>>(() => new Set());
  const [saving, setSaving] = useState(false);
  const [viewMode, setViewMode] = useState<EditorViewMode>(() =>
    typeof window !== "undefined" && window.innerWidth < 768 ? "edit" : "split",
  );
  const [metaExpanded, setMetaExpanded] = useState(false);
  const [outlineOpen, setOutlineOpen] = useState(true);
  const [activeHeadingLine, setActiveHeadingLine] = useState<number | null>(null);
  const [editingMetaKey, setEditingMetaKey] = useState<string | null>(null);
  const [editingMetaValue, setEditingMetaValue] = useState("");
  const [addingMeta, setAddingMeta] = useState(false);
  const [newMetaKey, setNewMetaKey] = useState("");
  const [newMetaValue, setNewMetaValue] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [noteLinks, setNoteLinks] = useState<NoteLinksResponse | null>(null);
  const [revisionsOpen, setRevisionsOpen] = useState(false);
  const [wikiAutoMatch, setWikiAutoMatch] = useState<WikiAutocompleteMatch | null>(null);

  const frontmatter = useMemo(() => parseFrontmatter(content), [content]);
  const editorBody = useMemo(
    () => (frontmatter.hasFrontmatter ? frontmatter.body.replace(/^\r?\n+/, "") : content),
    [frontmatter, content],
  );
  const derivedTitle = useMemo(() => deriveTitleFromContent(content), [content]);
  const outlineHeadings = useMemo(() => extractMarkdownHeadings(editorBody), [editorBody]);
  const minOutlineLevel = useMemo(
    () =>
      outlineHeadings.length > 0 ? Math.min(...outlineHeadings.map((h) => h.level)) : 1,
    [outlineHeadings],
  );

  // Default keys (tags, status, created) always exist alongside any custom frontmatter keys
  const createdAt = activeNote?.created_at;
  const displayMetaEntries = useMemo<FrontmatterEntry[]>(() => {
    const existingMap = new Map(frontmatter.entries.map((e) => [e.key, e]));
    const fallbackCreated = createdAt
      ? dayjs(createdAt).format("YYYY-MM-DD")
      : dayjs().format("YYYY-MM-DD");

    const tagsEntry: FrontmatterEntry = existingMap.get("tags") ?? {
      key: "tags",
      rawValue: [],
      kind: "array",
      displayValue: "",
      items: [],
    };
    const statusEntry: FrontmatterEntry = existingMap.get("status") ?? {
      key: "status",
      rawValue: "",
      kind: "text",
      displayValue: "",
    };
    const createdEntry: FrontmatterEntry = existingMap.get("created") ?? {
      key: "created",
      rawValue: fallbackCreated,
      kind: "date",
      displayValue: fallbackCreated,
    };

    const customEntries = frontmatter.entries.filter((e) => !DEFAULT_META_KEYS.has(e.key));
    return [tagsEntry, statusEntry, createdEntry, ...customEntries];
  }, [frontmatter.entries, createdAt]);

  const applyFrontmatterMutation = (nextContent: string, changedKey?: string, nextVal?: unknown) => {
    setContent(nextContent);
    setDirty(true);
    if (changedKey === "title" && typeof nextVal === "string" && nextVal.trim()) {
      setTitle(nextVal.trim());
    }
  };

  const startEditMeta = (entry: FrontmatterEntry) => {
    if (entry.kind === "boolean") {
      const toggled = !entry.rawValue;
      applyFrontmatterMutation(
        upsertFrontmatterProperty(content, entry.key, toggled),
        entry.key,
        toggled,
      );
      return;
    }
    setAddingMeta(false);
    setEditingMetaKey(entry.key);
    setEditingMetaValue(
      entry.kind === "array" && entry.items ? entry.items.join(", ") : entry.displayValue,
    );
  };

  const commitEditMeta = (entry: FrontmatterEntry) => {
    const coerced = coerceMetaInputValue(editingMetaValue, entry.kind);
    applyFrontmatterMutation(
      upsertFrontmatterProperty(content, entry.key, coerced),
      entry.key,
      coerced,
    );
    setEditingMetaKey(null);
    setEditingMetaValue("");
  };

  const handleDeleteMeta = (key: string) => {
    if (editingMetaKey === key) {
      setEditingMetaKey(null);
    }
    applyFrontmatterMutation(removeFrontmatterProperty(content, key));
  };

  const handleCommitNewMeta = () => {
    const k = newMetaKey.trim();
    if (!k) {
      setAddingMeta(false);
      return;
    }
    const coerced = coerceMetaInputValue(newMetaValue, k === "tags" ? "array" : undefined);
    applyFrontmatterMutation(upsertFrontmatterProperty(content, k, coerced), k, coerced);
    setNewMetaKey("");
    setNewMetaValue("");
    setAddingMeta(false);
    setMetaExpanded(true);
  };
  const currentGroupTrail = useMemo(
    () => (groupId ? buildGroupBreadcrumb(groups, groupId) || [] : []),
    [groups, groupId],
  );

  // Group dialog state
  const [groupDialogOpen, setGroupDialogOpen] = useState(false);
  const [groupDialogMode, setGroupDialogMode] = useState<"create" | "rename">("create");
  const [groupDialogParentId, setGroupDialogParentId] = useState<string | null>(null);
  const [groupDialogTargetId, setGroupDialogTargetId] = useState<string | null>(null);
  const [groupDialogName, setGroupDialogName] = useState("");
  const [deleteGroupTarget, setDeleteGroupTarget] = useState<NoteGroup | null>(null);
  const [shareDialogNote, setShareDialogNote] = useState<{
    id: string;
    title: string;
    myRole?: AccessRole;
  } | null>(null);
  const [collabGroupTarget, setCollabGroupTarget] = useState<NoteGroup | null>(null);
  const [conflictState, setConflictState] = useState<NoteConflict | null>(null);

  // Note quick-action dialogs (Move & Rename from sidebar ... menu)
  const [moveNoteTarget, setMoveNoteTarget] = useState<NoteSummary | null>(null);
  const [moveDestGroupId, setMoveDestGroupId] = useState<string>("");
  const [renameNoteTarget, setRenameNoteTarget] = useState<NoteSummary | null>(null);
  const [renameNoteTitle, setRenameNoteTitle] = useState("");

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const importTargetGroupRef = useRef<string | null>(null);
  const previewContainerRef = useRef<HTMLDivElement | null>(null);
  const editorScrollToLineRef = useRef<((payload: EditorScrollSyncPayload) => void) | null>(null);
  const groupsRef = useRef<NoteGroup[]>(groups);
  const outlineScrollLockRef = useRef<number | null>(null);
  const scrollSyncLockRef = useRef<{
    source: "editor" | "preview" | null;
    timer: number | null;
  }>({ source: null, timer: null });

  useEffect(() => {
    groupsRef.current = groups;
  }, [groups]);

  const acquireSyncLock = useCallback((source: "editor" | "preview") => {
    if (scrollSyncLockRef.current.timer !== null) {
      window.clearTimeout(scrollSyncLockRef.current.timer);
    }
    scrollSyncLockRef.current.source = source;
    scrollSyncLockRef.current.timer = window.setTimeout(() => {
      scrollSyncLockRef.current.source = null;
      scrollSyncLockRef.current.timer = null;
    }, 100);
  }, []);

  const getPreviewLineAnchors = useCallback((container: HTMLDivElement) => {
    const containerRect = container.getBoundingClientRect();
    const nodes = container.querySelectorAll<HTMLElement>("[data-source-line]");
    const anchors: Array<{ line: number; top: number }> = [];
    let lastLine = -1;

    nodes.forEach((el) => {
      const lineNum = Number(el.dataset.sourceLine);
      if (!Number.isFinite(lineNum) || lineNum <= lastLine) return;
      const top = el.getBoundingClientRect().top - containerRect.top + container.scrollTop;
      anchors.push({ line: lineNum, top: Math.max(0, top) });
      lastLine = lineNum;
    });
    return anchors;
  }, []);

  const handleEditorScrollSync = useCallback(
    ({ line, ratio, atTop, atBottom }: EditorScrollSyncPayload) => {
      if (viewMode !== "split") return;
      if (scrollSyncLockRef.current.source === "preview") return;
      const preview = previewContainerRef.current;
      if (!preview) return;

      const maxScroll = Math.max(0, preview.scrollHeight - preview.clientHeight);
      if (maxScroll <= 0) return;

      acquireSyncLock("editor");

      if (atTop) {
        preview.scrollTop = 0;
        return;
      }
      if (atBottom) {
        preview.scrollTop = maxScroll;
        return;
      }

      const anchors = getPreviewLineAnchors(preview);
      if (anchors.length === 0) {
        preview.scrollTop = ratio * maxScroll;
        return;
      }

      const totalLines = Math.max(1, editorBody.split("\n").length);
      const points = [
        { line: 1, top: 0 },
        ...anchors.filter((a) => a.line > 1),
        { line: totalLines + 1, top: preview.scrollHeight },
      ];

      let targetTop = ratio * maxScroll;
      for (let i = 0; i < points.length - 1; i++) {
        const cur = points[i];
        const next = points[i + 1];
        if (line >= cur.line && line <= next.line) {
          const span = Math.max(0.0001, next.line - cur.line);
          const frac = (line - cur.line) / span;
          targetTop = cur.top + frac * (next.top - cur.top);
          break;
        }
      }

      preview.scrollTop = Math.max(0, Math.min(maxScroll, targetTop));
    },
    [viewMode, editorBody, acquireSyncLock, getPreviewLineAnchors],
  );

  const scrollToOutlineHeading = useCallback((line: number) => {
    const container = previewContainerRef.current;
    if (!container) return;
    const target = container.querySelector<HTMLElement>(`[data-source-line="${line}"]`);
    if (!target) return;
    if (outlineScrollLockRef.current !== null) {
      window.clearTimeout(outlineScrollLockRef.current);
    }
    outlineScrollLockRef.current = window.setTimeout(() => {
      outlineScrollLockRef.current = null;
    }, 650);
    setActiveHeadingLine(line);
    const containerRect = container.getBoundingClientRect();
    const targetRect = target.getBoundingClientRect();
    const nextTop = Math.max(0, targetRect.top - containerRect.top + container.scrollTop - 16);
    container.scrollTo({ top: nextTop, behavior: "smooth" });
  }, []);

  const handlePreviewScroll = useCallback(() => {
    const preview = previewContainerRef.current;
    if (!preview) return;

    if (viewMode === "preview") {
      if (outlineScrollLockRef.current !== null) return;
      const containerTop = preview.getBoundingClientRect().top;
      const headingEls = preview.querySelectorAll<HTMLElement>(
        "h1[data-source-line], h2[data-source-line], h3[data-source-line], h4[data-source-line]",
      );
      let currentLine: number | null = null;
      headingEls.forEach((el) => {
        const lineNum = Number(el.dataset.sourceLine);
        if (!Number.isFinite(lineNum)) return;
        if (el.getBoundingClientRect().top - containerTop <= 72) {
          currentLine = lineNum;
        }
      });
      if (currentLine === null && headingEls.length > 0) {
        const firstLine = Number(headingEls[0].dataset.sourceLine);
        if (Number.isFinite(firstLine)) currentLine = firstLine;
      }
      setActiveHeadingLine((prev) => (prev === currentLine ? prev : currentLine));
      return;
    }

    if (viewMode !== "split") return;
    if (scrollSyncLockRef.current.source === "editor") return;
    const scrollEditor = editorScrollToLineRef.current;
    if (!scrollEditor) return;

    const maxScroll = Math.max(0, preview.scrollHeight - preview.clientHeight);
    const curTop = preview.scrollTop;
    const atTop = curTop <= 1;
    const atBottom = maxScroll > 0 && curTop >= maxScroll - 2;
    const ratio = maxScroll > 0 ? curTop / maxScroll : 0;

    acquireSyncLock("preview");

    if (atTop || atBottom || maxScroll <= 0) {
      scrollEditor({ line: atTop ? 1 : editorBody.split("\n").length, ratio, atTop, atBottom });
      return;
    }

    const anchors = getPreviewLineAnchors(preview);
    if (anchors.length === 0) {
      scrollEditor({ line: 1, ratio, atTop: false, atBottom: false });
      return;
    }

    const totalLines = Math.max(1, editorBody.split("\n").length);
    const points = [
      { line: 1, top: 0 },
      ...anchors.filter((a) => a.line > 1),
      { line: totalLines + 1, top: preview.scrollHeight },
    ];

    let mappedLine = 1;
    for (let i = 0; i < points.length - 1; i++) {
      const cur = points[i];
      const next = points[i + 1];
      if (curTop >= cur.top && curTop <= next.top) {
        const span = Math.max(1, next.top - cur.top);
        const frac = (curTop - cur.top) / span;
        mappedLine = cur.line + frac * (next.line - cur.line);
        break;
      }
    }

    scrollEditor({ line: mappedLine, ratio, atTop: false, atBottom: false });
  }, [viewMode, editorBody, acquireSyncLock, getPreviewLineAnchors]);

  const groupNameMap = useMemo(() => buildGroupNameMap(groups), [groups]);

  const isReadOnlyNote = activeNote?.my_role === "viewer";
  const attachments = useAttachments("note", activeNote?.id);
  const fileRenderers = useMemo(
    () =>
      markdownFiles([...(attachments.data?.items ?? []), ...(attachments.data?.inline_images ?? [])]),
    [attachments.data],
  );
  const reloadFiles = attachments.reload;
  const bodyInput = useRef<HTMLTextAreaElement>(null);

  function insertAttachments(files: FileAsset[], input = bodyInput.current) {
    if (!files.length || isReadOnlyNote || (input && !input.isConnected)) return;
    const promoted = files.filter((file) => file.is_image && file.placement === "attachment");
    if (promoted.length) {
      setInsertedImages((ids) => new Set([...ids, ...promoted.map((file) => file.id)]));
    }
    const markup = files.map(buildMarkdownReference).join("\n");
    const body = input?.value ?? editorBody;
    const start = input?.selectionStart ?? body.length;
    const end = input?.selectionEnd ?? start;
    const before = body.slice(0, start);
    const after = body.slice(end);
    // Keep an existing Markdown block intact when inserting at the start of a line.
    const atLineStart = !before || before.endsWith("\n");
    const separator = atLineStart && /^(?:#{1,6}|>|[-*+]|\d+\.)\s/.test(after) ? "\n" : "";
    const next = before + markup + separator + after;
    setContent((current) => replaceFrontmatterBody(current, next));
    setDirty(true);
    if (input) {
      requestAnimationFrame(() => {
        input.focus();
        input.setSelectionRange(start + markup.length, start + markup.length);
      });
    }
  }

  async function uploadToEditor(files: FileList) {
    const input = bodyInput.current;
    if (!input || !activeNote || isReadOnlyNote) return;
    const uploaded = await attachments.add(files, true);
    // A navigation or mode switch unmounts the original editor.
    if (input.isConnected) insertAttachments(uploaded, input);
  }

  // Reflect an image inserted from the panel while the draft is still unsaved.
  const hiddenAttachmentIds = attachments.files
    .filter(
      (file) => insertedImages.has(file.id) && editorBody.includes(buildMarkdownReference(file)),
    )
    .map((file) => file.id)
    .join();
  const visibleAttachments = useMemo(() => {
    const hidden = new Set(hiddenAttachmentIds.split(","));
    return { ...attachments, files: attachments.files.filter((file) => !hidden.has(file.id)) };
  }, [attachments, hiddenAttachmentIds]);

  const loadGroups = useCallback(async (signal?: AbortSignal) => {
    try {
      const res = await api.get<NoteGroup[]>("/note-groups", {
        params: { exclude_wiki: true },
        signal,
      });
      setGroups(res.data);
    } catch (err) {
      if (!signal?.aborted) setStatusMsg(getApiError(err, t("notes.loadListFailed")));
    }
  }, [t]);

  const loadNotes = useCallback(async (signal?: AbortSignal) => {
    if (!signal) setLoadingList(true);
    try {
      const res = await api.get<NoteSummary[]>("/notes", {
        signal,
        params: { limit: 500, exclude_wiki: true },
      });
      setNotes(res.data);
    } catch (err) {
      if (!signal?.aborted) setStatusMsg(getApiError(err, t("notes.loadListFailed")));
    } finally {
      if (!signal?.aborted) setLoadingList(false);
    }
  }, [t]);

  const embeddingItems = useMemo(() => [...notes, activeNote], [notes, activeNote]);
  useEmbeddingProgress("note", embeddingItems, (ids) => {
    setNotes((prev) => markIndexed(prev, ids));
    setActiveNote((prev) => prev && markIndexed([prev], ids)[0]);
  });

  const fillEditor = useCallback((n: Note) => {
    const parsed = parseFrontmatter(n.content);
    const hydratedContent =
      n.tags.length > 0 && parsed.tags.length === 0
        ? upsertFrontmatterProperty(n.content, "tags", n.tags)
        : n.content;
    setTitle(isUntitledPlaceholder(n.title) && !n.content.trim() ? "" : n.title);
    setContent(hydratedContent);
    setGroupId(n.group_id || "");
    setDirty(false);
    setInsertedImages(new Set());
  }, []);

  const unsavedChanges = useUnsavedChanges(dirty, () => {
    if (activeNote) fillEditor(activeNote);
    else setDirty(false);
  });

  /** Closes a note that is gone, so there is nothing left to save. */
  const closeMissingNote = () => {
    unsavedChanges.release();
    setDirty(false);
    setActiveNote(null);
    setSearchParams({});
  };

  const loadNoteDetail = useCallback(
    async (id: string, signal: AbortSignal) => {
      try {
        const [res, linksRes] = await Promise.all([
          api.get<Note>(`/notes/${id}`, { signal }),
          api.get<NoteLinksResponse>(`/notes/${id}/links`, { signal }).catch(() => ({ data: null })),
        ]);
        if (signal.aborted) return;
        const n = res.data;
        setNoteLinks(linksRes.data);
        setActiveNote(n);
        fillEditor(n);
        setActiveHeadingLine(null);
        if (n.my_role === "viewer") {
          setViewMode("preview");
        }
        if (n.group_id) {
          const ancestors = collectAncestorGroupIds(groupsRef.current, n.group_id);
          if (ancestors) {
            setExpandedIds((prev) => {
              const next = new Set(prev);
              ancestors.forEach((gid) => next.add(gid));
              return next;
            });
          }
        }
      } catch (err) {
        if (signal.aborted) return;
        setStatusMsg(getApiError(err, i18n.t("notes.loadNoteFailed")));
        setActiveNote(null);
      } finally {
        if (!signal.aborted) setLoadingNote(false);
      }
    },
    [i18n, fillEditor],
  );

  useAbortableLoad(loadGroups);
  useAbortableLoad(loadNotes);

  // Silent auto-refresh on window focus when there are no unsaved edits
  useEffect(() => {
    let pending: AbortController | undefined;
    const onFocus = () => {
      pending?.abort();
      pending = new AbortController();
      void loadGroups(pending.signal);
      void loadNotes(pending.signal);
      if (selectedNoteId && !dirty && !loadingNote) {
        void loadNoteDetail(selectedNoteId, pending.signal);
      }
    };
    window.addEventListener("focus", onFocus);
    return () => {
      pending?.abort();
      window.removeEventListener("focus", onFocus);
    };
  }, [loadGroups, loadNotes, loadNoteDetail, selectedNoteId, dirty, loadingNote]);

  const [previousId, setPreviousId] = useState(selectedNoteId);
  if (previousId !== selectedNoteId) {
    setPreviousId(selectedNoteId);
    setActiveNote(null);
    setNoteLinks(null);
    setDirty(false);
    setLoadingNote(!!selectedNoteId);
  }

  const loadSelection = useCallback(async (signal: AbortSignal) => {
    if (selectedNoteId) await loadNoteDetail(selectedNoteId, signal);
  }, [selectedNoteId, loadNoteDetail]);
  useAbortableLoad(loadSelection);

  const handleSave = useCallback(
    async (forceOverwrite = false) => {
      if (!activeNote || saving || attachments.progress !== null || activeNote.my_role === "viewer") return;
      setSaving(true);
      try {
        const fm = parseFrontmatter(content);
        const resolvedTitle = isUntitledPlaceholder(title)
          ? deriveTitleFromContent(content) || t("notes.untitled")
          : title.trim();
        const payload: Record<string, unknown> = {
          title: resolvedTitle,
          content,
          note_type: "md",
          tags: fm.tags,
        };
        if (activeNote.my_role === "owner") {
          payload.group_id = groupId || null;
        }
        if (!forceOverwrite && activeNote.version) {
          payload.expected_version = activeNote.version;
        }
        const res = await api.patch<Note>(`/notes/${activeNote.id}`, payload);
        setActiveNote(res.data);
        reloadFiles();
        api
          .get<NoteLinksResponse>(`/notes/${activeNote.id}/links`)
          .then(({ data }) => setNoteLinks(data))
          .catch(() => {});
        setTitle(
          isUntitledPlaceholder(res.data.title) && !res.data.content.trim() ? "" : res.data.title,
        );
        setDirty(false);
        setInsertedImages(new Set());
        setConflictState(null);
        setStatusMsg(t("notes.savedAt", { time: dayjs().format("HH:mm") }));
        await Promise.all([loadNotes(), loadGroups()]);
      } catch (err) {
        if (axios.isAxiosError(err) && err.response?.status === 409) {
          const detail = err.response.data?.detail as
            | {
                code?: string;
                current_version?: number;
                updated_at?: string;
                last_edited_by?: UserBrief | null;
                latest_note?: Note;
              }
            | undefined;
          if (detail?.code === "NOTE_VERSION_CONFLICT" && detail.latest_note) {
            setConflictState({
              currentVersion: detail.current_version ?? detail.latest_note.version ?? 1,
              updatedAt: detail.updated_at ?? detail.latest_note.updated_at,
              lastEditedBy: detail.last_edited_by ?? detail.latest_note.last_edited_by ?? null,
              latestNote: detail.latest_note,
            });
            return;
          }
        }
        setStatusMsg(getApiError(err, t("notes.saveFailed")));
      } finally {
        setSaving(false);
      }
    },
    [activeNote, saving, attachments.progress, reloadFiles, title, content, groupId, loadNotes, loadGroups, t],
  );

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void handleSave();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handleSave]);

  const createNote = async (
    newTitle: string,
    targetGroupId: string | null = null,
  ) => {
    try {
      const res = await api.post<Note>("/notes", {
        title: newTitle,
        note_type: "md",
        content: newTitle ? `# ${newTitle}\n\n` : "",
        group_id: targetGroupId,
        tags: [],
      });
      if (targetGroupId) {
        setExpandedIds((prev) => new Set(prev).add(targetGroupId));
      }
      setSearchParams({ id: res.data.id });
      setStatusMsg(t("notes.created"));
      await Promise.all([loadNotes(), loadGroups()]);
    } catch (err) {
      setStatusMsg(getApiError(err, t("notes.createFailed")));
    }
  };

  const openWikilinkNote = (ref: string) => {
    const matchedOutlink = noteLinks?.outlinks.find(
      (l) =>
        l.target_type === "note" &&
        (l.target_ref.toLowerCase() === ref.toLowerCase() || l.target_note_id === ref),
    );
    if (matchedOutlink?.target_note_id) {
      if (notes.length > 0 && !notes.some((n) => n.id === matchedOutlink.target_note_id)) {
        navigate(`/wiki?id=${matchedOutlink.target_note_id}`);
      } else {
        selectNote(matchedOutlink.target_note_id);
      }
      return;
    }
    const localMatch = notes.find(
      (n) => n.id === ref || n.title.trim().toLowerCase() === ref.trim().toLowerCase(),
    );
    if (localMatch) {
      selectNote(localMatch.id);
      return;
    }
    if (!isReadOnlyNote) {
      handleCreateNote(groupId || null, ref);
    }
  };

  const openWikilinkKb = (ref: string) => {
    const matchedOutlink = noteLinks?.outlinks.find(
      (l) =>
        l.target_type === "knowledge" &&
        (l.target_ref.toLowerCase() === ref.toLowerCase() || l.target_knowledge_doc_id === ref),
    );
    const targetId = matchedOutlink?.target_knowledge_doc_id ?? ref;
    navigate(`/knowledge/${targetId}`);
  };

  const handleInsertWikilink = (insertion: string) => {
    if (!wikiAutoMatch) return;
    const nextBody =
      editorBody.slice(0, wikiAutoMatch.startIndex) +
      insertion +
      editorBody.slice(wikiAutoMatch.endIndex);
    setContent(replaceFrontmatterBody(content, nextBody));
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

  /** Asks before creating, so that no empty note is left behind if the user keeps editing. */
  const handleCreateNote = (targetGroupId: string | null = null, newTitle = "") =>
    unsavedChanges.guard(() => void createNote(newTitle, targetGroupId));

  const handleDeleteNoteById = async (noteId: string) => {
    try {
      await api.delete(`/notes/${noteId}`);
      if (selectedNoteId === noteId) closeMissingNote();
      setStatusMsg(t("notes.movedToTrash"));
      await Promise.all([loadNotes(), loadGroups()]);
    } catch (err) {
      setStatusMsg(getApiError(err, t("notes.deleteFailed")));
    }
  };

  const handleDeleteNote = async () => {
    if (!activeNote) return;
    await handleDeleteNoteById(activeNote.id);
  };

  /** Something other than the text was changed at once. Unsaved text in the editor stays. */
  const updateOpenNote = (saved: Note, change: Partial<Note>) => {
    setActiveNote((prev) => {
      if (prev?.id !== saved.id) return prev;
      // Every change counts the version up. Taking more than one step would hide that someone
      // else edited the note meanwhile, and saving would overwrite their text.
      const onlyOurs = saved.version === (prev.version ?? 0) + 1;
      return { ...prev, ...change, version: onlyOurs ? saved.version : prev.version };
    });
  };

  const handleMoveNoteToGroup = async (noteId: string, targetGroupId: string | null) => {
    const existing = notes.find((n) => n.id === noteId);
    if (existing && (existing.group_id || null) === targetGroupId) return;
    try {
      const { data } = await api.patch<Note>(`/notes/${noteId}`, { group_id: targetGroupId });
      if (targetGroupId) {
        setExpandedIds((prev) => new Set(prev).add(targetGroupId));
      }
      if (activeNote?.id === noteId) {
        setGroupId(targetGroupId || "");
        updateOpenNote(data, { group_id: targetGroupId });
      }
      setStatusMsg(
        targetGroupId
          ? t("notes.movedToGroup", {
              group: groupNameMap.get(targetGroupId) || t("notes.groupFallback"),
            })
          : t("notes.movedToRoot"),
      );
      await Promise.all([loadNotes(), loadGroups()]);
    } catch (err) {
      setStatusMsg(getApiError(err, t("notes.moveFailed")));
    }
  };

  const handleTogglePinNote = async (n: Pick<Note, "id" | "is_pinned">) => {
    try {
      const { data } = await api.patch<Note>(`/notes/${n.id}`, { is_pinned: !n.is_pinned });
      updateOpenNote(data, { is_pinned: data.is_pinned });
      await loadNotes();
    } catch (err) {
      setStatusMsg(getApiError(err, t("notes.pinUpdateFailed")));
    }
  };

  const handleExportNoteById = async (noteId: string, noteTitle: string) => {
    try {
      await downloadNote(noteId, noteTitle);
    } catch (err) {
      setStatusMsg(getApiError(err, t("notes.exportFailed")));
    }
  };

  const handleExportSingle = async () => {
    if (!activeNote) return;
    await handleExportNoteById(activeNote.id, activeNote.title);
  };

  const openMoveNoteDialog = (n: NoteSummary) => {
    setMoveNoteTarget(n);
    setMoveDestGroupId(n.group_id || "");
  };

  const handleConfirmMoveNote = async () => {
    if (!moveNoteTarget) return;
    const targetId = moveNoteTarget.id;
    const dest = moveDestGroupId || null;
    setMoveNoteTarget(null);
    await handleMoveNoteToGroup(targetId, dest);
  };

  const openRenameNoteDialog = (n: NoteSummary) => {
    setRenameNoteTarget(n);
    setRenameNoteTitle(n.title);
  };

  const handleConfirmRenameNote = async () => {
    if (!renameNoteTarget) return;
    const trimmed = renameNoteTitle.trim();
    if (!trimmed) return;
    const targetId = renameNoteTarget.id;
    try {
      const { data } = await api.patch<Note>(`/notes/${targetId}`, { title: trimmed });
      if (activeNote?.id === targetId) {
        setTitle(trimmed);
        updateOpenNote(data, { title: trimmed });
      }
      setRenameNoteTarget(null);
      await loadNotes();
    } catch (err) {
      setStatusMsg(getApiError(err, t("notes.renameFailed")));
    }
  };

  const handleExportAll = async () => {
    try {
      const res = await api.get("/notes/export-all", { responseType: "blob" });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = "meow-memo-notes.zip";
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setStatusMsg(getApiError(err, t("notes.exportAllFailed")));
    }
  };

  const triggerImport = (targetGroupId: string | null = null) => {
    importTargetGroupRef.current = targetGroupId;
    fileInputRef.current?.click();
  };

  const handleImportFiles = async (e: ChangeEvent<HTMLInputElement>) => {
    const fileList = e.target.files;
    if (!fileList || fileList.length === 0) return;
    const maxFileBytes = user?.max_file_bytes ?? getUserLevelMeta(user?.level).maxFileBytes;
    const maxMb = Math.round(maxFileBytes / MIB);
    const targetGroupId = importTargetGroupRef.current;
    const findGroup = (list: NoteGroup[], id: string): NoteGroup | undefined => {
      for (const item of list) {
        if (item.id === id) return item;
        const found = findGroup(item.children ?? [], id);
        if (found) return found;
      }
      return undefined;
    };
    const targetGroup = targetGroupId ? findGroup(groups, targetGroupId) : undefined;
    const checkOwnLimit = !targetGroup?.is_shared_with_me;
    const validFiles = Array.from(fileList).filter((f) => {
      if (checkOwnLimit && f.size > maxFileBytes) {
        toast.add({
          title: t("files.tooLargeError", {
            name: f.name,
            size: formatFileSizeLimit(maxMb),
          }),
          type: "error",
        });
        return false;
      }
      return true;
    });
    if (validFiles.length === 0) {
      importTargetGroupRef.current = null;
      e.target.value = "";
      return;
    }
    const formData = new FormData();
    validFiles.forEach((f) => formData.append("files", f));
    if (targetGroupId) {
      formData.append("group_id", targetGroupId);
    }
    try {
      const res = await api.post<Note[]>("/notes/import", formData, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setStatusMsg(t("notes.importedCount", { count: res.data.length }));
      if (res.data[0]) {
        setSearchParams({ id: res.data[0].id });
      }
      await Promise.all([loadNotes(), loadGroups()]);
      void refreshMe();
    } catch (err) {
      setStatusMsg(getApiError(err, t("notes.importFailed")));
    } finally {
      importTargetGroupRef.current = null;
      e.target.value = "";
    }
  };

  const openCreateGroup = (parentId: string | null) => {
    setGroupDialogMode("create");
    setGroupDialogParentId(parentId);
    setGroupDialogTargetId(null);
    setGroupDialogName("");
    setGroupDialogOpen(true);
  };

  const openRenameGroup = (group: NoteGroup) => {
    setGroupDialogMode("rename");
    setGroupDialogTargetId(group.id);
    setGroupDialogName(group.name);
    setGroupDialogOpen(true);
  };

  const handleGroupDialogSubmit = async () => {
    const trimmed = groupDialogName.trim();
    if (!trimmed) return;
    try {
      if (groupDialogMode === "create") {
        const res = await api.post<NoteGroup>("/note-groups", {
          name: trimmed,
          parent_id: groupDialogParentId,
        });
        setExpandedIds((prev) => {
          const next = new Set(prev);
          if (groupDialogParentId) next.add(groupDialogParentId);
          next.add(res.data.id);
          return next;
        });
      } else if (groupDialogTargetId) {
        await api.patch(`/note-groups/${groupDialogTargetId}`, { name: trimmed });
      }
      setGroupDialogOpen(false);
      await loadGroups();
    } catch (err) {
      setStatusMsg(getApiError(err, t("notes.groupOpFailed")));
    }
  };

  const handleDeleteGroup = async (group: NoteGroup) => {
    try {
      await api.delete(`/note-groups/${group.id}`);
      toast.add({ title: t("notes.groupDeleted", { name: group.name }), type: "info" });
      await Promise.all([loadGroups(), loadNotes()]);
    } catch (err) {
      const msg = getApiError(err, t("notes.groupDeleteFailed"));
      setStatusMsg(msg);
      toast.add({ title: msg, type: "error" });
    }
  };

  const toggleGroupExpand = (gid: string) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(gid)) next.delete(gid);
      else next.add(gid);
      return next;
    });
  };

  const selectNote = (id: string) => {
    setSearchParams({ id });
  };

  const handleBackToList = () => {
    setSearchParams({});
  };

  const previewActions = useStableHandlers<NotePreviewActions>({
    openNoteRef: openWikilinkNote,
    openKnowledgeRef: openWikilinkKb,
    openNote: (noteId) => {
      if (notes.length > 0 && !notes.some((n) => n.id === noteId)) {
        navigate(`/wiki?id=${noteId}`);
      } else {
        selectNote(noteId);
      }
    },
    openKnowledgeDoc: (docId) => navigate(`/knowledge/${docId}`),
    createMissingNote: (missingTitle) => handleCreateNote(groupId || null, missingTitle),
    toggleTask: (line) => {
      const bodyLines = editorBody.split("\n");
      const idx = line - 1;
      if (idx < 0 || idx >= bodyLines.length) return;
      bodyLines[idx] = bodyLines[idx].replace(
        /^((?:\s*>)*\s*(?:[-*+]|\d+[.)])\s+\[)([ xX])(\])/,
        (_, p1: string, state: string, p3: string) =>
          `${p1}${state.toLowerCase() === "x" ? " " : "x"}${p3}`,
      );
      setContent(replaceFrontmatterBody(content, bodyLines.join("\n")));
      setDirty(true);
    },
  });

  const headerActions = useStableHandlers<NoteHeaderActions>({
    back: handleBackToList,
    save: () => void handleSave(),
    editTitle: (nextTitle) => {
      setTitle(nextTitle);
      setDirty(true);
    },
    togglePin: () => {
      if (activeNote) void handleTogglePinNote(activeNote);
    },
    move: () => {
      if (activeNote) openMoveNoteDialog({ ...activeNote, excerpt: "" });
    },
    share: () => {
      if (!activeNote) return;
      setShareDialogNote({
        id: activeNote.id,
        title: title.trim() || activeNote.title,
        myRole: activeNote.my_role,
      });
    },
    exportNote: () => void handleExportSingle(),
    deleteNote: () => void handleDeleteNote(),
    openRevisions: () => setRevisionsOpen(true),
    setViewMode,
    toggleMeta: () => setMetaExpanded((prev) => !prev),
    toggleOutline: () => setOutlineOpen((prev) => !prev),
    uploadToEditor: (files) => void uploadToEditor(files),
    insertAttachment: (asset) => insertAttachments([asset]),
  });

  const dialogActions = useStableHandlers<NoteDialogsActions>({
    closeMove: () => setMoveNoteTarget(null),
    setMoveDestGroupId,
    confirmMove: () => void handleConfirmMoveNote(),
    closeRename: () => setRenameNoteTarget(null),
    setRenameNoteTitle,
    confirmRename: () => void handleConfirmRenameNote(),
    setGroupDialogOpen,
    setGroupDialogName,
    submitGroup: () => void handleGroupDialogSubmit(),
    closeDeleteGroup: () => setDeleteGroupTarget(null),
    deleteGroup: (group) => void handleDeleteGroup(group),
    closeShare: () => setShareDialogNote(null),
    shareStatusChanged: (nid, isSharedActive) => {
      setNotes((prev) =>
        prev.map((item) => (item.id === nid ? { ...item, is_shared: isSharedActive } : item)),
      );
      setActiveNote((prev) =>
        prev && prev.id === nid ? { ...prev, is_shared: isSharedActive } : prev,
      );
    },
    noteCollaboratorsChanged: (nid, data) => {
      const count = data.collaborators.length;
      setNotes((prev) =>
        prev.map((item) => (item.id === nid ? { ...item, collaborator_count: count } : item)),
      );
      setActiveNote((prev) =>
        prev && prev.id === nid ? { ...prev, collaborator_count: count } : prev,
      );
    },
    leftShare: (nid) => {
      if (selectedNoteId === nid) closeMissingNote();
      void Promise.all([loadNotes(), loadGroups()]);
    },
    closeCollaborators: () => setCollabGroupTarget(null),
    collaboratorsChanged: () => void loadGroups(),
    leftGroup: () => {
      closeMissingNote();
      void Promise.all([loadNotes(), loadGroups()]);
    },
    closeConflict: () => setConflictState(null),
    loadLatest: () => {
      if (!conflictState) return;
      const latest = conflictState.latestNote;
      setActiveNote(latest);
      setTitle(latest.title);
      setContent(latest.content);
      setGroupId(latest.group_id || "");
      setDirty(false);
      setInsertedImages(new Set());
      reloadFiles();
      setConflictState(null);
    },
    forceSave: () => void handleSave(true),
    setRevisionsOpen,
    restored: (updated) => {
      setActiveNote(updated);
      setTitle(updated.title);
      setContent(updated.content);
      setDirty(false);
      void Promise.all([loadNotes(), loadGroups()]);
      api
        .get<NoteLinksResponse>(`/notes/${updated.id}/links`)
        .then(({ data }) => setNoteLinks(data))
        .catch(() => {});
    },
  });

  const sidebarActions = useStableHandlers<NotesSidebarActions>({
    selectNote,
    createNote: handleCreateNote,
    renameNote: openRenameNoteDialog,
    togglePinNote: (note) => void handleTogglePinNote(note),
    moveNote: openMoveNoteDialog,
    moveNoteToGroup: (noteId, target) => void handleMoveNoteToGroup(noteId, target),
    shareNote: (n) => setShareDialogNote({ id: n.id, title: n.title, myRole: n.my_role }),
    exportNote: (note) => void handleExportNoteById(note.id, note.title),
    deleteNote: (note) => void handleDeleteNoteById(note.id),
    toggleGroup: toggleGroupExpand,
    createGroup: openCreateGroup,
    renameGroup: openRenameGroup,
    shareGroup: setCollabGroupTarget,
    deleteGroup: setDeleteGroupTarget,
    importNotes: triggerImport,
    exportAll: () => void handleExportAll(),
  });

  return (
    <div className="flex h-full w-full overflow-hidden bg-transparent">
      {/* Hidden File Input */}
      <input
        ref={fileInputRef}
        type="file"
        multiple
        accept=".md,.markdown"
        className="hidden"
        onChange={(e) => void handleImportFiles(e)}
      />

      {/* Desktop: Portal Unified Tree straight into AppShell's single floating sidebar */}
      <NotesSidebar
        groups={groups}
        groupNameMap={groupNameMap}
        notes={notes}
        loading={loadingList}
        selectedNoteId={selectedNoteId}
        expandedIds={expandedIds}
        actions={sidebarActions}
      />

      {/* Main Editorial Document Canvas */}
      <section
        className={`${
          selectedNoteId ? "flex" : "hidden md:flex"
        } min-w-0 flex-1 flex-col overflow-hidden bg-transparent`}
      >
        {!selectedNoteId || (!activeNote && !loadingNote) ? (
          <div className="relative flex flex-1 flex-col items-center justify-center p-8 text-center">
            <SidebarExpandLogoButton className="absolute top-3 left-3.5" />
            <MeowEmptyCat variant="writing" size={76} className="mb-3" />
            <div className="text-base font-semibold tracking-tight">
              {t("notes.emptyCanvasTitle")}
            </div>
            <p className="mt-1.5 max-w-sm text-xs leading-5 text-muted-foreground">
              {t("notes.emptyCanvasDesc")}
            </p>
            <div className="mt-5 flex items-center gap-2.5">
              <Button size="sm" className="rounded-xl px-5" onClick={() => handleCreateNote(null)}>
                <Plus className="size-3.5" />
                {t("notes.newNote")}
              </Button>
              <Button
                size="sm"
                variant="outline"
                className="rounded-xl px-4"
                onClick={() => openCreateGroup(null)}
              >
                <FolderPlus className="size-3.5" />
                {t("notes.newGroup")}
              </Button>
            </div>
          </div>
        ) : loadingNote && !activeNote ? (
          <div className="flex flex-1 items-center justify-center text-xs text-muted-foreground">
            {t("notes.openingNote")}
          </div>
        ) : (
          <>
            <NoteHeader
              note={activeNote}
              title={title}
              derivedTitle={derivedTitle}
              groupTrail={currentGroupTrail}
              attachments={visibleAttachments}
              readOnly={isReadOnlyNote}
              dirty={dirty}
              saving={saving}
              statusMsg={statusMsg}
              viewMode={viewMode}
              metaExpanded={metaExpanded}
              outlineOpen={outlineOpen}
              actions={headerActions}
            />

            {activeNote && <NotePlans key={activeNote.id} noteId={activeNote.id} title={title || derivedTitle || activeNote.title} body={editorBody} input={bodyInput} preview={previewContainerRef} />}
            {/* Generous Left-Aligned Meta Properties Strip (0px when collapsed) */}
            <AnimatePresence initial={false}>
              {metaExpanded && (
                <motion.div
                  initial={{ height: 0, opacity: 0 }}
                  animate={{ height: "auto", opacity: 1 }}
                  exit={{ height: 0, opacity: 0 }}
                  transition={SPRING_GENTLE}
                  className="shrink-0 overflow-hidden border-b border-border/50 bg-secondary/40 backdrop-blur-sm"
                >
                  <div className="w-full px-4 py-3 sm:px-6">
                    <div className="flex flex-wrap items-center gap-x-2.5 gap-y-2 text-[13px]">
                      {frontmatter.error ? (
                        <span className="text-xs text-destructive">{frontmatter.error}</span>
                      ) : (
                        <>
                          {displayMetaEntries.map((entry) => {
                            const isEditingThis = editingMetaKey === entry.key;
                            const isDefaultKey = DEFAULT_META_KEYS.has(entry.key);
                            const emptyPlaceholder =
                              entry.key === "tags"
                                ? t("notes.metaPlaceholderTags")
                                : entry.key === "status"
                                  ? t("notes.metaPlaceholderStatus")
                                  : "—";

                            return (
                              <div
                                key={entry.key}
                                className={`group/meta inline-flex max-w-full items-center gap-2 rounded-xl border px-3.5 py-1.5 text-[13px] transition-colors ${
                                  isEditingThis
                                    ? "border-primary bg-card ring-2 ring-primary/20"
                                    : "border-border bg-card/85 hover:border-primary/40 hover:bg-card"
                                }`}
                              >
                                <span className="shrink-0 font-mono text-xs font-medium text-muted-foreground">
                                  {entry.key}
                                </span>
                                <span className="h-3.5 w-px shrink-0 bg-border/80" />

                                {isEditingThis ? (
                                  <input
                                    autoFocus
                                    value={editingMetaValue}
                                    onChange={(e) => setEditingMetaValue(e.target.value)}
                                    onKeyDown={(e) => {
                                      if (e.key === "Enter") {
                                        e.preventDefault();
                                        commitEditMeta(entry);
                                      } else if (e.key === "Escape") {
                                        setEditingMetaKey(null);
                                      }
                                    }}
                                    onBlur={() => commitEditMeta(entry)}
                                    placeholder={
                                      entry.kind === "array"
                                        ? t("notes.metaCommaInput")
                                        : t("notes.metaValueInput")
                                    }
                                    className="w-40 bg-transparent text-[13px] font-medium text-foreground outline-none"
                                  />
                                ) : entry.kind === "array" && entry.items ? (
                                  <SimpleTooltip content={t("notes.metaEditArrayTooltip")} side="bottom">
                                    <button
                                      type="button"
                                      onClick={() => startEditMeta(entry)}
                                      className="flex flex-wrap items-center gap-1.5 text-left"
                                    >
                                      {entry.items.length > 0 ? (
                                        entry.items.map((item, idx) => (
                                          <span
                                            key={`${entry.key}-${idx}`}
                                            className="rounded-lg bg-accent px-2 py-0.5 text-xs font-medium text-accent-foreground"
                                          >
                                            {item}
                                          </span>
                                        ))
                                      ) : (
                                        <span className="text-muted-foreground/60">
                                          {emptyPlaceholder}
                                        </span>
                                      )}
                                    </button>
                                  </SimpleTooltip>
                                ) : entry.kind === "boolean" ? (
                                  <SimpleTooltip content={t("notes.metaToggleBoolTooltip")} side="bottom">
                                    <button
                                      type="button"
                                      onClick={() => startEditMeta(entry)}
                                      className={`font-medium ${
                                        entry.rawValue
                                          ? "text-emerald-600 dark:text-emerald-400"
                                          : "text-muted-foreground"
                                      }`}
                                    >
                                      {entry.rawValue ? t("common.yes") : t("common.no")}
                                    </button>
                                  </SimpleTooltip>
                                ) : entry.kind === "url" ? (
                                  <div className="inline-flex max-w-64 items-center gap-1.5">
                                    <SimpleTooltip content={t("notes.metaEditLinkTooltip")} side="bottom">
                                      <button
                                        type="button"
                                        onClick={() => startEditMeta(entry)}
                                        className="truncate font-medium text-primary hover:underline"
                                      >
                                        {entry.displayValue}
                                      </button>
                                    </SimpleTooltip>
                                    <SimpleTooltip content={t("notes.metaOpenLinkTooltip")} side="bottom">
                                      <a
                                        href={entry.displayValue}
                                        target="_blank"
                                        rel="noreferrer"
                                        className="shrink-0 text-primary/75 hover:text-primary"
                                      >
                                        <ExternalLink className="size-3.5" />
                                      </a>
                                    </SimpleTooltip>
                                  </div>
                                ) : (
                                  <SimpleTooltip content={t("notes.metaEditTooltip")} side="bottom">
                                    <button
                                      type="button"
                                      onClick={() => startEditMeta(entry)}
                                      className={`max-w-56 truncate text-left ${
                                        entry.displayValue
                                          ? "font-medium text-foreground/95"
                                          : "text-muted-foreground/60"
                                      }`}
                                    >
                                      {entry.displayValue || emptyPlaceholder}
                                    </button>
                                  </SimpleTooltip>
                                )}

                                {!isDefaultKey && (
                                  <SimpleTooltip content={t("notes.metaDeleteTooltip")} side="bottom">
                                    <button
                                      type="button"
                                      onMouseDown={(e) => e.preventDefault()}
                                      onClick={() => handleDeleteMeta(entry.key)}
                                      className="ml-0.5 text-muted-foreground/55 transition-opacity hover:text-destructive md:opacity-0 md:group-hover/meta:opacity-100"
                                    >
                                      <X className="size-3.5" />
                                    </button>
                                  </SimpleTooltip>
                                )}
                              </div>
                            );
                          })}

                          {/* Add New Property Inline Form */}
                          {addingMeta ? (
                            <div className="inline-flex max-w-full flex-wrap items-center gap-1.5 rounded-xl border border-primary/50 bg-card px-3 py-1.5">
                              <input
                                autoFocus
                                value={newMetaKey}
                                onChange={(e) => setNewMetaKey(e.target.value)}
                                onKeyDown={(e) => {
                                  if (e.key === "Escape") {
                                    setAddingMeta(false);
                                    setNewMetaKey("");
                                    setNewMetaValue("");
                                  }
                                }}
                                placeholder={t("notes.metaKeyPlaceholder")}
                                className="w-20 bg-transparent font-mono text-xs outline-none placeholder:text-muted-foreground/60"
                              />
                              <span className="text-muted-foreground/50">:</span>
                              <input
                                value={newMetaValue}
                                onChange={(e) => setNewMetaValue(e.target.value)}
                                onKeyDown={(e) => {
                                  if (e.key === "Enter") {
                                    e.preventDefault();
                                    handleCommitNewMeta();
                                  } else if (e.key === "Escape") {
                                    setAddingMeta(false);
                                    setNewMetaKey("");
                                    setNewMetaValue("");
                                  }
                                }}
                                placeholder={t("notes.metaNewValPlaceholder")}
                                className="w-36 bg-transparent text-xs outline-none placeholder:text-muted-foreground/60"
                              />
                              <button
                                type="button"
                                onClick={handleCommitNewMeta}
                                className="rounded-md px-1.5 py-0.5 text-xs font-medium text-primary hover:bg-accent"
                              >
                                {t("notes.metaAddConfirm")}
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setAddingMeta(false);
                                  setNewMetaKey("");
                                  setNewMetaValue("");
                                }}
                                className="text-muted-foreground hover:text-foreground"
                              >
                                <X className="size-3.5" />
                              </button>
                            </div>
                          ) : (
                            <button
                              type="button"
                              onClick={() => {
                                setEditingMetaKey(null);
                                setAddingMeta(true);
                              }}
                              className="inline-flex items-center gap-1 rounded-xl border border-dashed border-border px-3 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:border-primary/40 hover:bg-card/70 hover:text-foreground"
                            >
                              <Plus className="size-3.5" />
                              <span>{t("notes.metaAddButton")}</span>
                            </button>
                          )}
                        </>
                      )}
                    </div>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>

            {/* Body Writing / Preview Surface (Frontmatter hidden from editor, managed in Meta header) */}
            <motion.div
              key={`${activeNote?.id || "empty-body"}-${viewMode}`}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={SPRING_GENTLE}
              className="flex min-h-0 flex-1 overflow-hidden"
            >
              {(viewMode === "edit" || viewMode === "split") && (
                <div
                  className={`relative flex min-h-0 flex-col ${
                    viewMode === "split"
                      ? "w-full md:w-1/2 md:border-r md:border-border/60"
                      : "w-full"
                  }`}
                >
                  <MarkdownSlashEditor
                    inputRef={bodyInput}
                    onFiles={isReadOnlyNote ? undefined : uploadToEditor}
                    value={editorBody}
                    onChange={(nextBody) => {
                      setContent(replaceFrontmatterBody(content, nextBody));
                      setDirty(true);
                      const caret = bodyInput.current?.selectionStart ?? nextBody.length;
                      setWikiAutoMatch(detectWikilinkQuery(nextBody, caret));
                    }}
                    onScrollSync={handleEditorScrollSync}
                    scrollToLineRef={editorScrollToLineRef}
                    className="h-full w-full"
                  />
                  {!isReadOnlyNote && (
                    <WikilinkAutocomplete
                      match={wikiAutoMatch}
                      notes={notes}
                      currentNoteId={activeNote?.id}
                      onSelect={handleInsertWikilink}
                      onClose={() => setWikiAutoMatch(null)}
                    />
                  )}
                </div>
              )}
              {(viewMode === "preview" || viewMode === "split") && (
                <div
                  ref={previewContainerRef}
                  onScroll={handlePreviewScroll}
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
                    <NotePreview
                      body={editorBody}
                      fileRenderers={fileRenderers}
                      notes={notes}
                      links={noteLinks}
                      readOnly={isReadOnlyNote}
                      actions={previewActions}
                    />
                  </div>
                </div>
              )}

              {/* Preview Mode Right Outline Sidebar */}
              <AnimatePresence initial={false}>
                {viewMode === "preview" && outlineOpen && (
                  <motion.aside
                    initial={{ width: 0, opacity: 0, x: 16 }}
                    animate={{ width: 228, opacity: 1, x: 0 }}
                    exit={{ width: 0, opacity: 0, x: 16 }}
                    transition={SPRING_GENTLE}
                    className="hidden shrink-0 flex-col overflow-hidden border-l border-border/50 bg-secondary/25 backdrop-blur-sm md:flex"
                  >
                    <div className="flex w-[228px] flex-1 flex-col overflow-hidden px-3.5 py-5">
                      <div className="mb-3 flex items-center justify-between px-1.5">
                        <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold tracking-wide text-muted-foreground">
                          <ListTree className="size-3.5 text-primary/80" />
                          {t("notes.outlineTitle")}
                        </span>
                        {outlineHeadings.length > 0 && (
                          <span className="text-[10.5px] text-muted-foreground/70 tabular-nums">
                            {outlineHeadings.length}
                          </span>
                        )}
                      </div>

                      {outlineHeadings.length === 0 ? (
                        <div className="px-1.5 py-4 text-[11.5px] leading-5 text-muted-foreground/70">
                          {t("notes.outlineEmptyPrefix")}
                          <code className="rounded bg-muted px-1">#</code>
                          {t("notes.outlineEmptySuffix")}
                        </div>
                      ) : (
                        <motion.nav
                          layoutScroll
                          className="relative flex-1 space-y-0.5 overflow-y-auto pr-0.5"
                        >
                          {outlineHeadings.map((h) => {
                            const active =
                              (activeHeadingLine ?? outlineHeadings[0]?.line) === h.line;
                            const indentPx = Math.max(0, h.level - minOutlineLevel) * 12;
                            return (
                              <button
                                key={h.line}
                                type="button"
                                onClick={() => scrollToOutlineHeading(h.line)}
                                style={{ paddingLeft: `${10 + indentPx}px` }}
                                className={`relative flex w-full items-center rounded-lg py-1.5 pr-2 text-left text-[12.5px] leading-5 transition-colors ${
                                  active
                                    ? "font-semibold text-primary"
                                    : "text-muted-foreground hover:bg-foreground/[0.045] hover:text-foreground"
                                }`}
                              >
                                {active && (
                                  <motion.span
                                    layoutId="preview-outline-indicator"
                                    transition={SPRING_SNAPPY}
                                    className="absolute top-1.5 bottom-1.5 left-0 w-[2.5px] rounded-full bg-primary"
                                  />
                                )}
                                <TruncatedText text={h.text} side="left" className="min-w-0 flex-1" />
                              </button>
                            );
                          })}
                        </motion.nav>
                      )}
                    </div>
                  </motion.aside>
                )}
              </AnimatePresence>
            </motion.div>
          </>
        )}
      </section>

      <NoteDialogs
        note={activeNote}
        readOnly={isReadOnlyNote}
        groups={groups}
        moveNoteTarget={moveNoteTarget}
        moveDestGroupId={moveDestGroupId}
        renameNoteTarget={renameNoteTarget}
        renameNoteTitle={renameNoteTitle}
        groupDialogOpen={groupDialogOpen}
        groupDialogMode={groupDialogMode}
        groupDialogParentId={groupDialogParentId}
        groupDialogName={groupDialogName}
        deleteGroupTarget={deleteGroupTarget}
        shareDialogNote={shareDialogNote}
        collabGroupTarget={collabGroupTarget}
        conflictState={conflictState}
        revisionsOpen={revisionsOpen}
        actions={dialogActions}
      />

      {unsavedChanges.dialog}
    </div>
  );
}
