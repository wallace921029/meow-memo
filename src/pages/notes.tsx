import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { AnimatePresence, motion } from "motion/react";
import ReactMarkdown from "react-markdown";
import remarkFrontmatter from "remark-frontmatter";
import remarkGfm from "remark-gfm";
import {
  AlertTriangle,
  ArrowLeft,
  Bot,
  ChevronRight,
  Columns2,
  Download,
  Edit3,
  ExternalLink,
  Eye,
  FileArchive,
  FileText,
  Folder,
  FolderInput,
  FolderOpen,
  FolderPlus,
  Globe,
  GripVertical,
  History,
  ImagePlus,
  LoaderCircle,
  ListTree,
  MoreHorizontal,
  Pencil,
  Pin,
  PinOff,
  Plus,
  Save,
  Search,
  Share2,
  SlidersHorizontal,
  Trash2,
  Upload,
  Users,
  X,
} from "lucide-react";
import axios from "axios";
import { useAuth } from "@/context/auth-context";
import { SPRING_BOUNCY, SPRING_GENTLE, SPRING_SNAPPY } from "@/lib/motion";
import { api, getApiError } from "@/lib/api";
import { formatFileSizeLimit, getUserLevelMeta, MIB } from "@/lib/user-levels";
import { preprocessWikilinks, WIKI_KB_SCHEME, WIKI_NOTE_SCHEME } from "@/lib/wikilinks";
import {
  coerceMetaInputValue,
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
import { NoteLinksPanel } from "@/components/wiki/note-links-panel";
import { NoteRevisionsDialog } from "@/components/wiki/note-revisions-dialog";
import {
  detectWikilinkQuery,
  WikilinkAutocomplete,
  type WikiAutocompleteMatch,
} from "@/components/wiki/wikilink-autocomplete";
import { CatAvatar } from "@/components/ui/cat-avatar";
import { CollaboratorsDialog } from "@/components/collaboration/collaborators-dialog";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmbeddingBadge } from "@/components/ui/embedding-badge";
import { GroupTree } from "@/components/ui/group-tree";
import { Input } from "@/components/ui/input";
import { MeowEmptyCat } from "@/components/ui/meow-logo";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { toast } from "@/components/ui/toast";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { TruncatedText } from "@/components/ui/truncated-tooltip";
import {
  SidebarExpandLogoButton,
  SidebarPortal,
} from "@/components/layout/app-shell";
import { useHideMobileDock } from "@/components/layout/shell-sidebar-context";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Label } from "@/components/ui/label";
import {
  MarkdownSlashEditor,
  type EditorScrollSyncPayload,
} from "@/components/notes/markdown-slash-editor";
import { NoteAttachments } from "@/components/files/attachment-panel";
import { useIsMobile } from "@/hooks/use-mobile";
import { useAttachments } from "@/components/files/use-attachments";
import { markdownFiles } from "@/components/files/markdown-files";
import { buildMarkdownReference } from "@/lib/files";
import { NoteShareDialog } from "@/components/notes/note-share-dialog";

type EditorViewMode = "edit" | "split" | "preview";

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

function countSubtreeNotes(group: NoteGroup, notesByGroup: Map<string | null, NoteSummary[]>): number {
  let count = (notesByGroup.get(group.id) || []).length;
  for (const child of group.children) {
    count += countSubtreeNotes(child, notesByGroup);
  }
  return count;
}

export default function NotesPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { user, refreshMe } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedNoteId = searchParams.get("id");

  const [groups, setGroups] = useState<NoteGroup[]>([]);
  const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set());
  const [listQuery, setListQuery] = useState("");

  const [notes, setNotes] = useState<NoteSummary[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [selectedNoteId, setSelectedNoteId] = useState<string | null>(requestedNoteId);
  useHideMobileDock(Boolean(selectedNoteId));
  const [activeNote, setActiveNote] = useState<Note | null>(null);
  const [loadingNote, setLoadingNote] = useState(false);

  // Draft editor fields
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [groupId, setGroupId] = useState<string>("");
  const [isPinned, setIsPinned] = useState(false);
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
  const outlineHeadings = useMemo(() => extractMarkdownHeadings(editorBody), [editorBody]);
  const minOutlineLevel = useMemo(
    () =>
      outlineHeadings.length > 0 ? Math.min(...outlineHeadings.map((h) => h.level)) : 1,
    [outlineHeadings],
  );

  // Default keys (tags, status, created) always exist alongside any custom frontmatter keys
  const displayMetaEntries = useMemo<FrontmatterEntry[]>(() => {
    const existingMap = new Map(frontmatter.entries.map((e) => [e.key, e]));
    const fallbackCreated = activeNote?.created_at
      ? dayjs(activeNote.created_at).format("YYYY-MM-DD")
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
  }, [frontmatter.entries, activeNote?.created_at]);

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
  const [conflictState, setConflictState] = useState<{
    currentVersion: number;
    updatedAt: string;
    lastEditedBy: UserBrief | null;
    latestNote: Note;
  } | null>(null);

  // Note quick-action dialogs (Move & Rename from sidebar ... menu)
  const [moveNoteTarget, setMoveNoteTarget] = useState<NoteSummary | null>(null);
  const [moveDestGroupId, setMoveDestGroupId] = useState<string>("");
  const [renameNoteTarget, setRenameNoteTarget] = useState<NoteSummary | null>(null);
  const [renameNoteTitle, setRenameNoteTitle] = useState("");

  // Drag-and-drop state
  const [draggingNoteId, setDraggingNoteId] = useState<string | null>(null);
  const [dropTarget, setDropTarget] = useState<string | null>(null); // groupId or "__root__"

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const titleInputRef = useRef<HTMLInputElement | null>(null);
  const [titleTooltipOpen, setTitleTooltipOpen] = useState(false);
  const importTargetGroupRef = useRef<string | null>(null);
  const previewContainerRef = useRef<HTMLDivElement | null>(null);
  const editorScrollToLineRef = useRef<((payload: EditorScrollSyncPayload) => void) | null>(null);
  const groupsRef = useRef<NoteGroup[]>(groups);
  const prevRequestedIdRef = useRef<string | null>(requestedNoteId);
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

  const { ownGroups, sharedGroups, sharedGroupIds } = useMemo(() => {
    const shared: NoteGroup[] = [];
    const sharedIds = new Set<string>();

    const collectSubtreeIds = (node: NoteGroup) => {
      sharedIds.add(node.id);
      node.children.forEach(collectSubtreeIds);
    };

    const walk = (nodes: NoteGroup[]): NoteGroup[] => {
      const kept: NoteGroup[] = [];
      for (const g of nodes) {
        const isCollab = Boolean(g.is_shared_with_me || (g.collaborator_count ?? 0) > 0);
        if (isCollab) {
          shared.push(g);
          collectSubtreeIds(g);
        } else {
          const nextChildren = walk(g.children);
          kept.push(nextChildren === g.children ? g : { ...g, children: nextChildren });
        }
      }
      return kept;
    };

    return { ownGroups: walk(groups), sharedGroups: shared, sharedGroupIds: sharedIds };
  }, [groups]);

  const { notesByGroup, sharedStandaloneNotes } = useMemo(() => {
    const map = new Map<string | null, NoteSummary[]>();
    const standaloneShared: NoteSummary[] = [];
    for (const n of notes) {
      const inSharedGroup = Boolean(n.group_id && sharedGroupIds.has(n.group_id));
      const isCollabNote = Boolean(n.is_shared_with_me || (n.collaborator_count ?? 0) > 0);
      if (!inSharedGroup && isCollabNote) {
        standaloneShared.push(n);
        continue;
      }
      const key = n.group_id || null;
      const arr = map.get(key) || [];
      arr.push(n);
      map.set(key, arr);
    }
    return { notesByGroup: map, sharedStandaloneNotes: standaloneShared };
  }, [notes, sharedGroupIds]);

  const pinnedNotes = useMemo(() => notes.filter((n) => n.is_pinned), [notes]);
  const ownRootNotes = useMemo(() => notesByGroup.get(null) || [], [notesByGroup]);
  const isReadOnlyNote = activeNote?.my_role === "viewer";
  const attachments = useAttachments("note", activeNote?.id);
  const fileRenderers = useMemo(
    () =>
      markdownFiles([...(attachments.data?.items ?? []), ...(attachments.data?.inline_images ?? [])]),
    [attachments.data],
  );
  const reloadFiles = attachments.reload;
  const imageInput = useRef<HTMLInputElement>(null);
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

  const isMobile = useIsMobile();
  // Reflect an image inserted from the panel while the draft is still unsaved.
  const visibleAttachments = attachments.files.filter(
    (file) => !insertedImages.has(file.id) || !editorBody.includes(buildMarkdownReference(file)),
  );
  const attachmentButton = activeNote && (
    <>
      {!isReadOnlyNote && viewMode !== "preview" && (
        <>
          <input
            ref={imageInput}
            type="file"
            hidden
            multiple
            accept="image/png,image/jpeg,image/gif,image/webp,image/avif,image/bmp,image/x-icon"
            onChange={({ currentTarget }) => {
              if (currentTarget.files?.length) void uploadToEditor(currentTarget.files);
              currentTarget.value = "";
            }}
          />
          <SimpleTooltip content={t("files.insertImage")} side="bottom">
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              className="shrink-0 rounded-xl text-muted-foreground"
              aria-label={t("files.insertImage")}
              disabled={attachments.progress !== null}
              onClick={() => imageInput.current?.click()}
            >
              {attachments.fromEditor ? (
                <LoaderCircle className="size-4 animate-spin" />
              ) : (
                <ImagePlus className="size-4" />
              )}
            </Button>
          </SimpleTooltip>
        </>
      )}
      <NoteAttachments
        key={activeNote.id}
        mobile={isMobile}
        attachments={{ ...attachments, files: visibleAttachments }}
        shared={activeNote.is_shared}
        readOnly={isReadOnlyNote}
        onInsert={viewMode === "preview" ? undefined : (asset) => insertAttachments([asset])}
      />
    </>
  );

  const canDeleteActiveNote =
    activeNote?.my_role === "owner" ||
    (activeNote?.my_role === "editor" && Boolean(activeNote?.group_id));
  const draggingNote = useMemo(
    () => (draggingNoteId ? notes.find((n) => n.id === draggingNoteId) || null : null),
    [draggingNoteId, notes],
  );

  const isFiltering = Boolean(listQuery.trim());
  const filteredNotes = useMemo(() => {
    if (!isFiltering) return notes;
    const tokens = listQuery.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const tagTokens = tokens.filter((t) => t.startsWith("#")).map((t) => t.slice(1));
    const textTokens = tokens.filter((t) => !t.startsWith("#"));

    return notes.filter((n) => {
      for (const tagQ of tagTokens) {
        if (!tagQ) {
          if (n.tags.length === 0) return false;
        } else if (!n.tags.some((t) => t.toLowerCase().includes(tagQ))) {
          return false;
        }
      }
      for (const word of textTokens) {
        const hit =
          n.title.toLowerCase().includes(word) ||
          n.excerpt.toLowerCase().includes(word) ||
          n.tags.some((t) => t.toLowerCase().includes(word));
        if (!hit) return false;
      }
      return true;
    });
  }, [notes, isFiltering, listQuery]);

  const loadGroups = useCallback(async () => {
    const res = await api.get<NoteGroup[]>("/note-groups", {
      params: { exclude_wiki: true },
    });
    setGroups(res.data);
  }, []);

  const loadNotes = useCallback(async () => {
    setLoadingList(true);
    try {
      const res = await api.get<NoteSummary[]>("/notes", {
        params: { limit: 500, exclude_wiki: true },
      });
      setNotes(res.data);
    } catch (err) {
      setStatusMsg(getApiError(err, t("notes.loadListFailed")));
    } finally {
      setLoadingList(false);
    }
  }, [t]);

  const loadNoteDetail = useCallback(
    async (id: string) => {
      setLoadingNote(true);
      try {
        const [res, linksRes] = await Promise.all([
          api.get<Note>(`/notes/${id}`),
          api.get<NoteLinksResponse>(`/notes/${id}/links`).catch(() => ({ data: null })),
        ]);
        const n = res.data;
        setNoteLinks(linksRes.data);
        const parsed = parseFrontmatter(n.content);
        const hydratedContent =
          n.tags.length > 0 && parsed.tags.length === 0
            ? upsertFrontmatterProperty(n.content, "tags", n.tags)
            : n.content;
        setActiveNote(n);
        setTitle(isUntitledPlaceholder(n.title) && !n.content.trim() ? "" : n.title);
        setContent(hydratedContent);
        setGroupId(n.group_id || "");
        setIsPinned(n.is_pinned);
        setActiveHeadingLine(null);
        setDirty(false);
        setInsertedImages(new Set());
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
        setStatusMsg(getApiError(err, t("notes.loadNoteFailed")));
        setActiveNote(null);
      } finally {
        setLoadingNote(false);
      }
    },
    [t],
  );

  useEffect(() => {
    void loadGroups();
    void loadNotes();
  }, [loadGroups, loadNotes]);

  // Silent auto-refresh on window focus when there are no unsaved edits
  useEffect(() => {
    const onFocus = () => {
      void loadGroups();
      void loadNotes();
      if (selectedNoteId && !dirty) {
        void loadNoteDetail(selectedNoteId);
      }
    };
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [loadGroups, loadNotes, loadNoteDetail, selectedNoteId, dirty]);

  useEffect(() => {
    if (requestedNoteId !== prevRequestedIdRef.current) {
      prevRequestedIdRef.current = requestedNoteId;
      setSelectedNoteId(requestedNoteId);
    }
  }, [requestedNoteId]);

  useEffect(() => {
    if (selectedNoteId) {
      void loadNoteDetail(selectedNoteId);
    } else {
      setActiveNote(null);
    }
  }, [selectedNoteId, loadNoteDetail]);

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
          is_pinned: isPinned,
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
    [activeNote, saving, attachments.progress, reloadFiles, title, content, groupId, isPinned, loadNotes, loadGroups, t],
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

  const handleCreateNoteWithTitle = async (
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
      setSelectedNoteId(res.data.id);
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
      void handleCreateNoteWithTitle(ref, groupId || null);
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

  const handleCreateNote = async (targetGroupId: string | null = null) => {
    try {
      const res = await api.post<Note>("/notes", {
        title: "",
        note_type: "md",
        content: "",
        group_id: targetGroupId,
        tags: [],
      });
      if (targetGroupId) {
        setExpandedIds((prev) => new Set(prev).add(targetGroupId));
      }
      setSelectedNoteId(res.data.id);
      setSearchParams({ id: res.data.id });
      setStatusMsg(t("notes.created"));
      await Promise.all([loadNotes(), loadGroups()]);
    } catch (err) {
      setStatusMsg(getApiError(err, t("notes.createFailed")));
    }
  };

  const handleDeleteNoteById = async (noteId: string) => {
    try {
      await api.delete(`/notes/${noteId}`);
      if (selectedNoteId === noteId) {
        setSelectedNoteId(null);
        setActiveNote(null);
        setSearchParams({});
      }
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

  const handleMoveNoteToGroup = async (noteId: string, targetGroupId: string | null) => {
    const existing = notes.find((n) => n.id === noteId);
    if (existing && (existing.group_id || null) === targetGroupId) return;
    try {
      await api.patch(`/notes/${noteId}`, { group_id: targetGroupId });
      if (targetGroupId) {
        setExpandedIds((prev) => new Set(prev).add(targetGroupId));
      }
      if (activeNote?.id === noteId) {
        setGroupId(targetGroupId || "");
        setActiveNote((prev) => (prev ? { ...prev, group_id: targetGroupId } : null));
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

  const handleTogglePinNote = async (n: NoteSummary) => {
    const nextPinned = !n.is_pinned;
    try {
      await api.patch(`/notes/${n.id}`, { is_pinned: nextPinned });
      if (activeNote?.id === n.id) {
        setIsPinned(nextPinned);
        setActiveNote((prev) => (prev ? { ...prev, is_pinned: nextPinned } : null));
      }
      await loadNotes();
    } catch (err) {
      setStatusMsg(getApiError(err, t("notes.pinUpdateFailed")));
    }
  };

  const handleExportNoteById = async (noteId: string, noteTitle: string) => {
    try {
      const res = await api.get(`/notes/${noteId}/export`, { responseType: "blob" });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${noteTitle}.md`;
      a.click();
      URL.revokeObjectURL(url);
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
      await api.patch(`/notes/${targetId}`, { title: trimmed });
      if (activeNote?.id === targetId) {
        setTitle(trimmed);
        setActiveNote((prev) => (prev ? { ...prev, title: trimmed } : null));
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
        setSelectedNoteId(res.data[0].id);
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
    prevRequestedIdRef.current = id;
    setSelectedNoteId(id);
    setSearchParams({ id });
  };

  const handleBackToList = () => {
    prevRequestedIdRef.current = null;
    setSelectedNoteId(null);
    setSearchParams({});
  };

  const renderNoteRow = (n: NoteSummary, showPinIcon = false) => {
    const selected = n.id === selectedNoteId;
    const isDragging = draggingNoteId === n.id;

    return (
      <div
        key={`${showPinIcon ? "pin-" : ""}${n.id}`}
        draggable
        onDragStart={(e) => {
          setDraggingNoteId(n.id);
          e.dataTransfer.setData("text/plain", n.id);
          e.dataTransfer.effectAllowed = "move";
        }}
        onDragEnd={() => {
          setDraggingNoteId(null);
          setDropTarget(null);
        }}
        className={`group relative flex w-full items-center gap-1.5 rounded-[11px] border border-transparent px-2.5 py-1.5 transition-colors ${
          isDragging ? "opacity-45" : ""
        } ${
          selected
            ? "font-semibold text-foreground"
            : "text-muted-foreground hover:bg-foreground/[0.045] hover:text-foreground"
        }`}
      >
        {selected && (
          <motion.span
            layoutId={showPinIcon ? "active-pin-note-pill" : "active-note-row-pill"}
            transition={SPRING_SNAPPY}
            className="glass-active-row pointer-events-none absolute inset-0 rounded-[11px]"
          />
        )}
        <button
          type="button"
          onClick={() => selectNote(n.id)}
          className="relative z-10 flex min-w-0 flex-1 items-center gap-2 text-left"
        >
          <span className="relative flex size-4 shrink-0 items-center justify-center">
            <GripVertical className="hidden size-3.5 cursor-grab text-muted-foreground/45 md:group-hover:block" />
            {showPinIcon ? (
              <Pin
                className={`size-3.5 md:group-hover:hidden ${
                  selected ? "text-primary" : "text-primary/75"
                }`}
              />
            ) : (
              <FileText
                className={`size-3.5 md:group-hover:hidden ${
                  selected ? "text-primary" : "text-muted-foreground/70"
                }`}
              />
            )}
          </span>
          <TruncatedText
            text={n.title}
            side="right"
            className="min-w-0 flex-1 text-[13.5px] leading-6 md:text-[13px]"
          />
          {showPinIcon && (n.is_shared_with_me || (n.collaborator_count ?? 0) > 0) && (
            <SimpleTooltip
              content={
                n.is_shared_with_me && n.owner
                  ? t("collab.sharedByShort", { name: n.owner.display_name })
                  : t("collab.collaboratingTooltip", { count: n.collaborator_count ?? 0 })
              }
              side="right"
            >
              <span className="shrink-0 text-primary/80">
                <Users className="size-3" />
              </span>
            </SimpleTooltip>
          )}
          {n.is_shared && (
            <SimpleTooltip content={t("notes.sharedBadge")} side="right">
              <span className="shrink-0 text-emerald-500/85">
                <Globe className="size-3" />
              </span>
            </SimpleTooltip>
          )}
          <EmbeddingBadge status={n.embedding_status} side="right" />
          {n.source_type === "mcp" && (
            <SimpleTooltip
              content={t("notes.aiTooltip", { label: n.source_label || "MCP" })}
              side="right"
            >
              <span className="shrink-0 text-violet-600/80 dark:text-violet-400">
                <Bot className="size-3" />
              </span>
            </SimpleTooltip>
          )}
        </button>

        {/* Fixed-size right slot so hovering never shifts row height or width */}
        <div className="relative z-10 flex h-6 w-9 shrink-0 items-center justify-end">
          <span className="hidden text-[11px] text-muted-foreground/65 tabular-nums transition-opacity md:inline md:group-hover:opacity-0 md:group-focus-within:opacity-0 group-has-[[data-popup-open]]:opacity-0">
            {dayjs(n.updated_at).format("MM/DD")}
          </span>

          <DropdownMenu>
            <SimpleTooltip content={t("notes.noteActions")} side="right">
              <DropdownMenuTrigger
                onClick={(e) => e.stopPropagation()}
                className="flex size-6 items-center justify-center rounded-md text-muted-foreground transition-opacity outline-none hover:bg-foreground/[0.08] hover:text-foreground md:absolute md:right-0 md:opacity-0 md:group-hover:opacity-100 md:focus-within:opacity-100 data-[popup-open]:opacity-100"
              >
                <MoreHorizontal className="size-3.5" />
              </DropdownMenuTrigger>
            </SimpleTooltip>
            <DropdownMenuContent align="end" className="w-44">
              {n.my_role !== "viewer" && (
                <>
                  {n.my_role === "owner" && (
                    <DropdownMenuItem onClick={() => openMoveNoteDialog(n)}>
                      <FolderInput className="size-3.5" />
                      {t("notes.moveToGroupMenu")}
                    </DropdownMenuItem>
                  )}
                  <DropdownMenuItem onClick={() => openRenameNoteDialog(n)}>
                    <Pencil className="size-3.5" />
                    {t("notes.rename")}
                  </DropdownMenuItem>
                  <DropdownMenuItem onClick={() => void handleTogglePinNote(n)}>
                    {n.is_pinned ? <PinOff className="size-3.5" /> : <Pin className="size-3.5" />}
                    {n.is_pinned ? t("notes.unpinNote") : t("notes.pinNote")}
                  </DropdownMenuItem>
                </>
              )}
              <DropdownMenuItem
                onClick={() => setShareDialogNote({ id: n.id, title: n.title, myRole: n.my_role })}
              >
                <Share2 className="size-3.5" />
                {t("notes.shareNote")}
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => void handleExportNoteById(n.id, n.title)}>
                <Download className="size-3.5" />
                {t("notes.exportMd")}
              </DropdownMenuItem>
              {(n.my_role === "owner" || (n.my_role === "editor" && Boolean(n.group_id))) && (
                <>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem
                    variant="destructive"
                    onClick={() => void handleDeleteNoteById(n.id)}
                  >
                    <Trash2 className="size-3.5" />
                    {t("notes.moveToTrash")}
                  </DropdownMenuItem>
                </>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>
    );
  };

  const renderGroupBranch = (nodes: NoteGroup[]) =>
    nodes.map((group) => {
      const expanded = expandedIds.has(group.id);
      const directNotes = notesByGroup.get(group.id) || [];
      const totalCount = countSubtreeNotes(group, notesByGroup);
      const isDropOver = dropTarget === group.id;

      return (
        <div
          key={group.id}
          className="select-none"
          onDragOver={(e) => {
            if (!draggingNoteId) return;
            e.preventDefault();
            e.stopPropagation();
            e.dataTransfer.dropEffect = "move";
            if (dropTarget !== group.id) setDropTarget(group.id);
          }}
          onDragLeave={(e) => {
            if (!draggingNoteId) return;
            e.stopPropagation();
            if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
              if (dropTarget === group.id) setDropTarget(null);
            }
          }}
          onDrop={(e) => {
            e.preventDefault();
            e.stopPropagation();
            const noteId = draggingNoteId || e.dataTransfer.getData("text/plain");
            setDraggingNoteId(null);
            setDropTarget(null);
            if (noteId) {
              void handleMoveNoteToGroup(noteId, group.id);
            }
          }}
        >
          {/* Folder Row */}
          <div
            className={`group flex items-center gap-1 rounded-[10px] px-2 py-2 transition-all md:py-1.5 ${
              isDropOver
                ? "bg-accent ring-1 ring-primary/50"
                : "hover:bg-foreground/[0.045]"
            }`}
          >
            <button
              type="button"
              onClick={() => toggleGroupExpand(group.id)}
              className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
            >
              <motion.span
                animate={{ rotate: expanded ? 90 : 0 }}
                transition={SPRING_SNAPPY}
                className="flex size-4 shrink-0 items-center justify-center text-muted-foreground/70"
              >
                <ChevronRight className="size-3.5" />
              </motion.span>
              {expanded || isDropOver ? (
                <FolderOpen className="size-4 shrink-0 text-primary" />
              ) : (
                <Folder className="size-4 shrink-0 text-primary/75" />
              )}
              <TruncatedText
                text={group.name}
                side="right"
                className="min-w-0 flex-1 text-[13.5px] font-medium text-foreground/90 md:text-[13px]"
              />
            </button>

            {isDropOver ? (
              <span className="shrink-0 rounded-md bg-primary/15 px-1.5 py-0.5 text-[10px] font-medium text-primary">
                {t("notes.dropToMoveIn")}
              </span>
            ) : (
              /* Fixed-size right slot: count aligned right, swapped to actions on hover (same as notes) */
              <div className="relative flex h-6 w-12.5 shrink-0 items-center justify-end">
                {totalCount > 0 && (
                  <span className="hidden pr-0.5 text-[11px] text-muted-foreground/65 tabular-nums transition-opacity md:inline md:group-hover:opacity-0 md:group-focus-within:opacity-0 group-has-[[data-popup-open]]:opacity-0">
                    {totalCount}
                  </span>
                )}

                <div className="flex items-center gap-0.5 transition-opacity md:absolute md:right-0 md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100 group-has-[[data-popup-open]]:opacity-100">
                  {group.my_role !== "viewer" && (
                    <SimpleTooltip content={t("notes.newNoteInGroup")} side="top">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          void handleCreateNote(group.id);
                        }}
                        className="flex size-6 items-center justify-center rounded-md text-muted-foreground hover:bg-foreground/[0.07] hover:text-foreground"
                      >
                        <Plus className="size-3.5" />
                      </button>
                    </SimpleTooltip>
                  )}

                  <DropdownMenu>
                    <SimpleTooltip content={t("notes.groupActions")} side="right">
                      <DropdownMenuTrigger
                        onClick={(e) => e.stopPropagation()}
                        className="flex size-6 items-center justify-center rounded-md text-muted-foreground outline-none hover:bg-foreground/[0.07] hover:text-foreground"
                      >
                        <MoreHorizontal className="size-3.5" />
                      </DropdownMenuTrigger>
                    </SimpleTooltip>
                    <DropdownMenuContent align="end" className="w-44">
                      {group.my_role !== "viewer" && (
                        <>
                          <DropdownMenuItem onClick={() => void handleCreateNote(group.id)}>
                            <Plus className="size-3.5" />
                            {t("notes.newNote")}
                          </DropdownMenuItem>
                          <DropdownMenuItem onClick={() => openCreateGroup(group.id)}>
                            <FolderPlus className="size-3.5" />
                            {t("notes.newSubgroup")}
                          </DropdownMenuItem>
                          {group.my_role === "owner" && (
                            <DropdownMenuItem onClick={() => triggerImport(group.id)}>
                              <Upload className="size-3.5" />
                              {t("notes.importMdHere")}
                            </DropdownMenuItem>
                          )}
                          <DropdownMenuSeparator />
                        </>
                      )}
                      <DropdownMenuItem onClick={() => setCollabGroupTarget(group)}>
                        <Users className="size-3.5" />
                        {t("collab.folderCollaborators")}
                      </DropdownMenuItem>
                      {(group.my_role === "owner" ||
                        (group.my_role === "editor" && Boolean(group.parent_id))) && (
                        <>
                          <DropdownMenuSeparator />
                          <DropdownMenuItem onClick={() => openRenameGroup(group)}>
                            <Pencil className="size-3.5" />
                            {t("notes.rename")}
                          </DropdownMenuItem>
                          <DropdownMenuItem
                            variant="destructive"
                            onClick={() => setDeleteGroupTarget(group)}
                          >
                            <Trash2 className="size-3.5" />
                            {t("notes.deleteGroup")}
                          </DropdownMenuItem>
                        </>
                      )}
                    </DropdownMenuContent>
                  </DropdownMenu>
                </div>
              </div>
            )}
          </div>

          {/* Indented Children & Direct Notes with Hairline Tree Guide */}
          <AnimatePresence initial={false}>
            {expanded && (
              <motion.div
                initial={{ height: 0, opacity: 0, y: -6 }}
                animate={{ height: "auto", opacity: 1, y: 0 }}
                exit={{ height: 0, opacity: 0, y: -6 }}
                transition={SPRING_GENTLE}
                className="overflow-hidden"
              >
                <div className="mt-0.5 ml-3.5 space-y-0.5 border-l border-border/70 pl-2">
                  {group.children.length > 0 && renderGroupBranch(group.children)}
                  {directNotes.map((n) => renderNoteRow(n))}
                  {group.children.length === 0 && directNotes.length === 0 && (
                    <button
                      type="button"
                      onClick={() => void handleCreateNote(group.id)}
                      className="flex w-full items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs text-muted-foreground/65 transition-colors hover:bg-foreground/[0.03] hover:text-foreground"
                    >
                      <Plus className="size-3" />
                      {t("notes.emptyGroupHint")}
                    </button>
                  )}
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      );
    });

  const sidebarTreeContent = (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      {/* Compact Single-Row Search & New Note Controls */}
      <div className="flex items-center gap-1.5 px-1 pb-2.5 md:px-0">
        <div className="glass-pill flex h-8.5 min-w-0 flex-1 items-center gap-2 rounded-[11px] px-2.5 transition-colors focus-within:border-primary/60">
          <Search className="size-3.5 shrink-0 text-muted-foreground/75" />
          <input
            placeholder={t("notes.filterPlaceholder")}
            value={listQuery}
            onChange={(e) => setListQuery(e.target.value)}
            className="min-w-0 flex-1 bg-transparent text-xs text-foreground outline-none placeholder:text-muted-foreground/70"
          />
          {listQuery && (
            <button
              type="button"
              onClick={() => setListQuery("")}
              className="shrink-0 text-muted-foreground hover:text-foreground"
            >
              <X className="size-3.5" />
            </button>
          )}
        </div>

        <SimpleTooltip content={t("notes.newNote")} side="bottom">
          <Button
            size="icon-sm"
            className="size-8.5 shrink-0 rounded-[11px] shadow-2xs"
            onClick={() => void handleCreateNote(null)}
          >
            <Plus className="size-4" />
          </Button>
        </SimpleTooltip>

        <DropdownMenu>
          <SimpleTooltip content={t("notes.moreActions")} side="bottom">
            <DropdownMenuTrigger className="flex size-8.5 shrink-0 items-center justify-center rounded-[11px] text-muted-foreground transition-colors outline-none hover:bg-foreground/[0.06] hover:text-foreground">
              <MoreHorizontal className="size-4" />
            </DropdownMenuTrigger>
          </SimpleTooltip>
          <DropdownMenuContent align="end" className="w-48">
            <DropdownMenuItem onClick={() => openCreateGroup(null)}>
              <FolderPlus className="size-3.5" />
              {t("notes.newGroup")}
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={() => triggerImport(null)}>
              <Upload className="size-3.5" />
              {t("notes.importMd")}
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => void handleExportAll()}>
              <FileArchive className="size-3.5" />
              {t("notes.exportAllZip")}
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      {/* Unified Tree / Filtered Search Results */}
      <motion.div layoutScroll className="flex-1 overflow-y-auto pr-0.5 pb-24 md:pb-4">
        {loadingList ? (
          <div className="py-12 text-center text-xs text-muted-foreground">
            {t("common.loading")}
          </div>
        ) : isFiltering ? (
          <div className="space-y-1 pt-1">
            <div className="flex items-center justify-between px-2 pb-1 text-[11px] text-muted-foreground">
              <span>{t("notes.matchResults", { count: filteredNotes.length })}</span>
              <button
                type="button"
                onClick={() => setListQuery("")}
                className="text-primary hover:underline"
              >
                {t("notes.backToTree")}
              </button>
            </div>
            {filteredNotes.length === 0 ? (
              <div className="py-10 text-center text-xs text-muted-foreground">
                {t("notes.noMatchingNotes")}
              </div>
            ) : (
              filteredNotes.map((n) => {
                const selected = n.id === selectedNoteId;
                const gName = n.group_id ? groupNameMap.get(n.group_id) : null;
                return (
                  <button
                    key={n.id}
                    type="button"
                    onClick={() => selectNote(n.id)}
                    className={`flex w-full flex-col gap-1 rounded-xl px-2.5 py-2 text-left transition-colors ${
                      selected
                        ? "bg-card text-foreground shadow-xs"
                        : "hover:bg-foreground/[0.045]"
                    }`}
                  >
                    <div className="flex items-center gap-1.5">
                      <FileText
                        className={`size-3.5 shrink-0 ${
                          selected ? "text-primary" : "text-muted-foreground/70"
                        }`}
                      />
                      <TruncatedText
                        text={n.title}
                        side="right"
                        className="min-w-0 flex-1 text-[13px] font-medium"
                      />
                      {gName && (
                        <span className="ml-auto shrink-0 rounded-md bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                          {gName}
                        </span>
                      )}
                    </div>
                    {n.excerpt && (
                      <p className="line-clamp-1 pl-5 text-[11.5px] text-muted-foreground">
                        {n.excerpt}
                      </p>
                    )}
                  </button>
                );
              })
            )}
          </div>
        ) : (
          <div className="space-y-4 pt-0.5">
            {pinnedNotes.length > 0 && (
              <div className="space-y-0.5">
                <div className="px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                  {t("notes.pinnedSection")}
                </div>
                {pinnedNotes.map((n) => renderNoteRow(n, true))}
              </div>
            )}

            <div className="space-y-0.5">
              <div className="flex items-center justify-between px-2.5 pb-1">
                <span className="text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                  {t("notes.directorySection")}
                </span>
                <button
                  type="button"
                  onClick={() => openCreateGroup(null)}
                  className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] text-muted-foreground transition-colors hover:bg-foreground/[0.05] hover:text-foreground"
                >
                  <FolderPlus className="size-3" />
                  {t("notes.groupShort")}
                </button>
              </div>

              {ownGroups.length === 0 && ownRootNotes.length === 0 ? (
                <div className="flex flex-col items-center px-3 py-10 text-center">
                  <MeowEmptyCat variant="writing" size={48} className="mb-2 opacity-85" />
                  <div className="text-xs font-medium text-foreground/80">
                    {t("notes.emptyNotesTitle")}
                  </div>
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    {t("notes.emptyNotesDesc")}
                  </p>
                </div>
              ) : (
                <>
                  {renderGroupBranch(ownGroups)}

                  <div
                    onDragOver={(e) => {
                      if (!draggingNoteId) return;
                      e.preventDefault();
                      e.dataTransfer.dropEffect = "move";
                      if (dropTarget !== "__root__") setDropTarget("__root__");
                    }}
                    onDragLeave={(e) => {
                      if (!draggingNoteId) return;
                      if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                        if (dropTarget === "__root__") setDropTarget(null);
                      }
                    }}
                    onDrop={(e) => {
                      e.preventDefault();
                      const noteId = draggingNoteId || e.dataTransfer.getData("text/plain");
                      setDraggingNoteId(null);
                      setDropTarget(null);
                      if (noteId) {
                        void handleMoveNoteToGroup(noteId, null);
                      }
                    }}
                    className={`min-h-10 rounded-xl transition-all ${
                      ownGroups.length > 0 ? "mt-2 border-t border-border/50 pt-2" : ""
                    } ${dropTarget === "__root__" ? "bg-accent ring-1 ring-primary/45" : ""}`}
                  >
                    {draggingNote?.group_id && (
                      <div
                        className={`mb-1.5 rounded-lg border border-dashed px-2.5 py-1.5 text-center text-[11px] transition-colors ${
                          dropTarget === "__root__"
                            ? "border-primary bg-accent font-medium text-accent-foreground"
                            : "border-border text-muted-foreground"
                        }`}
                      >
                        {t("notes.dropToMoveIn")} · {t("common.rootDirectory")}
                      </div>
                    )}
                    <div className="space-y-0.5">{ownRootNotes.map((n) => renderNoteRow(n))}</div>
                  </div>
                </>
              )}
            </div>

            {(sharedGroups.length > 0 || sharedStandaloneNotes.length > 0) && (
              <div className="space-y-0.5 border-t border-border/50 pt-3">
                <div className="flex items-center gap-1.5 px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                  <Users className="size-3 text-primary/80" />
                  <span>{t("collab.sharedWithMeSection")}</span>
                </div>
                {sharedGroups.length > 0 && renderGroupBranch(sharedGroups)}
                {sharedStandaloneNotes.length > 0 && (
                  <div className="space-y-0.5">
                    {sharedStandaloneNotes.map((n) => renderNoteRow(n))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </motion.div>
    </div>
  );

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
      <SidebarPortal>{sidebarTreeContent}</SidebarPortal>

      {/* Mobile List View (shown when no note is open on small screens) */}
      {!selectedNoteId && (
        <div className="flex h-full w-full flex-col bg-transparent p-3 md:hidden">
          {sidebarTreeContent}
        </div>
      )}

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
              <Button size="sm" className="rounded-xl px-5" onClick={() => void handleCreateNote(null)}>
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
            {/* Mobile Dedicated Two-Row Header (Prevents Compression & Button Overlap) */}
            <div className="flex shrink-0 flex-col border-b border-border/60 md:hidden">
              {/* Mobile Row 1: Navigation + Mode Switcher + Compact Actions */}
              <div className="flex h-11 items-center justify-between gap-1.5 px-3">
                <Button
                  variant="ghost"
                  size="sm"
                  className="-ml-1.5 h-8 shrink-0 gap-1 rounded-xl px-2 text-xs font-medium text-muted-foreground hover:text-foreground"
                  onClick={handleBackToList}
                >
                  <ArrowLeft className="size-4" />
                  <span>{t("notes.backToDirectory")}</span>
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
                        id === "edit"
                          ? viewMode === "edit" || viewMode === "split"
                          : viewMode === id;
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
                              layoutId="notes-view-mode-pill-mobile"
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

                  {/* Mobile More Actions Menu */}
                  <DropdownMenu>
                    <DropdownMenuTrigger
                      aria-label={t("notes.moreNoteActions")}
                      className="flex size-8 shrink-0 items-center justify-center rounded-xl text-muted-foreground transition-colors outline-none hover:bg-foreground/[0.06] hover:text-foreground"
                    >
                      <MoreHorizontal className="size-4" />
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="end" className="w-44">
                      <DropdownMenuItem
                        onClick={() => {
                          setIsPinned(!isPinned);
                          setDirty(true);
                        }}
                      >
                        {isPinned ? (
                          <PinOff className="size-3.5 text-primary" />
                        ) : (
                          <Pin className="size-3.5" />
                        )}
                        {isPinned ? t("notes.unpinNote") : t("notes.pinNote")}
                      </DropdownMenuItem>
                      <DropdownMenuItem
                        onClick={() => {
                          if (activeNote) {
                            openMoveNoteDialog({ ...activeNote, excerpt: "" });
                          }
                        }}
                      >
                        <FolderInput className="size-3.5" />
                        {t("notes.moveToGroupMenu")}
                      </DropdownMenuItem>
                      <DropdownMenuItem
                        onClick={() => {
                          if (activeNote) {
                            setShareDialogNote({
                              id: activeNote.id,
                              title: title.trim() || activeNote.title,
                              myRole: activeNote.my_role,
                            });
                          }
                        }}
                      >
                        <Share2 className="size-3.5" />
                        {t("notes.shareNote")}
                      </DropdownMenuItem>
                      <DropdownMenuItem onClick={() => void handleExportSingle()}>
                        <Download className="size-3.5" />
                        {t("notes.exportMd")}
                      </DropdownMenuItem>
                      {canDeleteActiveNote && (
                        <>
                          <DropdownMenuSeparator />
                          <DropdownMenuItem
                            variant="destructive"
                            onClick={() => void handleDeleteNote()}
                          >
                            <Trash2 className="size-3.5" />
                            {t("notes.moveToTrash")}
                          </DropdownMenuItem>
                        </>
                      )}
                    </DropdownMenuContent>
                  </DropdownMenu>

                  {/* Mobile Primary Save Action */}
                  {!isReadOnlyNote && (
                    <Button
                      size="sm"
                      className="h-8 shrink-0 rounded-[10px] px-2.5 text-xs"
                      disabled={saving || attachments.progress !== null || !dirty}
                      onClick={() => void handleSave()}
                    >
                      <Save className="size-3.5" />
                      <span>
                        {saving
                          ? t("common.saving")
                          : dirty
                            ? t("common.save")
                            : t("common.saved")}
                      </span>
                    </Button>
                  )}
                </div>
              </div>

              {/* Mobile Row 2: Dedicated Full-Width Group Breadcrumb + Editable Title */}
              <div className="flex flex-col gap-0.5 px-3.5 pt-0.5 pb-2.5">
                {currentGroupTrail.length > 0 && (
                  <button
                    type="button"
                    onClick={() => {
                      if (activeNote) {
                        openMoveNoteDialog({ ...activeNote, excerpt: "" });
                      }
                    }}
                    className="inline-flex max-w-full items-center gap-1 self-start rounded-md px-1 py-0.5 text-[11px] text-muted-foreground transition-colors hover:bg-foreground/[0.045] hover:text-foreground"
                  >
                    <Folder className="size-3 shrink-0 text-primary/75" />
                    <span className="truncate">{currentGroupTrail.join(" / ")}</span>
                  </button>
                )}

                <div className="flex min-w-0 items-center gap-2">
                  <span
                    className={`size-2 shrink-0 rounded-full ${
                      saving
                        ? "animate-pulse bg-primary"
                        : dirty
                          ? "bg-amber-400"
                          : "bg-emerald-500"
                    }`}
                  />
                  <input
                    value={title}
                    onChange={(e) => {
                      setTitle(e.target.value);
                      setDirty(true);
                    }}
                    placeholder={deriveTitleFromContent(content) || t("notes.untitledPlaceholder")}
                    className="min-w-0 flex-1 rounded-lg bg-transparent py-0.5 text-[15px] leading-snug font-semibold text-foreground transition-colors outline-none placeholder:font-normal placeholder:text-muted-foreground/55 focus:bg-secondary/80 focus:px-2"
                  />
                  <EmbeddingBadge status={activeNote?.embedding_status} side="bottom" />
                  {isMobile && (
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      aria-label={t("wiki.revisionsTitle")}
                      className="rounded-xl text-muted-foreground"
                      onClick={() => setRevisionsOpen(true)}
                    >
                      <History className="size-4" />
                    </Button>
                  )}
                  {isMobile && attachmentButton}
                </div>
              </div>
            </div>

            {/* Desktop Ultra-Clean Single-Row Sheet Top Bar */}
            <div className="@container/toolbar hidden h-12.5 shrink-0 items-center justify-between gap-2 border-b border-border/60 px-3 md:flex lg:px-5">
              <div className="flex min-w-0 flex-1 items-center gap-1.5">
                {/* Collapsed Sidebar Mini Logo -> Hover to Expand */}
                <SidebarExpandLogoButton />

                {/* Editable File Breadcrumb Path: Group / [Editable Note Title] */}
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
                        saving
                          ? "animate-pulse bg-primary"
                          : dirty
                            ? "bg-amber-400"
                            : "bg-emerald-500"
                      }`}
                    />
                  </SimpleTooltip>
                  <div className="flex min-w-0 flex-1 items-center gap-1">
                    {currentGroupTrail.map((seg, idx) => (
                      <span
                        key={`${seg}-${idx}`}
                        className="hidden min-w-0 items-center gap-1 text-muted-foreground @4xl/toolbar:inline-flex"
                      >
                        <TruncatedText text={seg} side="bottom" className="max-w-28" />
                        <span className="text-muted-foreground/45">/</span>
                      </span>
                    ))}
                    <Tooltip
                      open={titleTooltipOpen}
                      onOpenChange={(nextOpen) => {
                        if (!nextOpen) {
                          setTitleTooltipOpen(false);
                          return;
                        }
                        const el = titleInputRef.current;
                        const displayTitle = title || deriveTitleFromContent(content);
                        if (el && displayTitle && el.scrollWidth > el.clientWidth + 1) {
                          setTitleTooltipOpen(true);
                        } else {
                          setTitleTooltipOpen(false);
                        }
                      }}
                    >
                      <TooltipTrigger
                        render={
                          <input
                            ref={titleInputRef}
                            value={title}
                            onChange={(e) => {
                              setTitle(e.target.value);
                              setDirty(true);
                              setTitleTooltipOpen(false);
                            }}
                            placeholder={
                              deriveTitleFromContent(content) || t("notes.untitledPlaceholder")
                            }
                            className="min-w-16 flex-1 truncate rounded-lg bg-transparent px-1.5 py-0.5 text-sm font-semibold text-foreground transition-colors outline-none placeholder:font-normal placeholder:text-muted-foreground/55 hover:bg-foreground/[0.045] focus:bg-secondary"
                          />
                        }
                      />
                      <TooltipContent side="bottom" sideOffset={6} className="max-w-sm break-words">
                        {title || deriveTitleFromContent(content)}
                      </TooltipContent>
                    </Tooltip>
                  </div>
                </div>
              </div>

              <div className="flex shrink-0 items-center gap-0.5 @xl/toolbar:gap-1.5">
                {/* Markdown View Mode Switcher */}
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
                        className={`relative inline-flex items-center gap-1 rounded-[8px] px-2 py-1 @2xl/toolbar:px-2.5 text-[11.5px] font-medium transition-colors ${
                          active ? "text-foreground" : "text-muted-foreground hover:text-foreground"
                        }`}
                      >
                        {active && (
                          <motion.span
                            layoutId="notes-view-mode-pill-desktop"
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

                {viewMode === "preview" && (
                  <SimpleTooltip
                    content={outlineOpen ? t("notes.outlineHide") : t("notes.outlineShow")}
                    side="bottom"
                  >
                    <Button
                      variant="ghost"
                      size="sm"
                      className={`inline-flex h-7.5 rounded-[9px] px-2 text-xs @3xl/toolbar:px-2.5 transition-colors ${
                        outlineOpen
                          ? "bg-accent text-accent-foreground hover:bg-accent/80"
                          : "text-muted-foreground hover:text-foreground"
                      }`}
                      onClick={() => setOutlineOpen((prev) => !prev)}
                    >
                      <ListTree className="size-3.5" />
                      <span className="hidden @3xl/toolbar:inline">{t("notes.outlineTitle")}</span>
                    </Button>
                  </SimpleTooltip>
                )}

                <EmbeddingBadge status={activeNote?.embedding_status} side="bottom" />

                <SimpleTooltip content={t("wiki.revisionsTitle")} side="bottom">
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label={t("wiki.revisionsTitle")}
                    className="h-7.5 rounded-[9px] px-2 text-xs text-muted-foreground transition-colors hover:text-foreground"
                    onClick={() => setRevisionsOpen(true)}
                  >
                    <History className="size-3.5" />
                  </Button>
                </SimpleTooltip>

                <SimpleTooltip
                  content={metaExpanded ? t("notes.metaHide") : t("notes.metaShow")}
                  side="bottom"
                >
                  <Button
                    variant="ghost"
                    size="sm"
                    className={`h-7.5 rounded-[9px] px-2 text-xs @3xl/toolbar:px-2.5 transition-colors ${
                      metaExpanded
                        ? "bg-accent text-accent-foreground hover:bg-accent/80"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                    onClick={() => setMetaExpanded((prev) => !prev)}
                  >
                    <SlidersHorizontal className="size-3.5" />
                    <span className="hidden @3xl/toolbar:inline">{t("notes.metaLabel")}</span>
                  </Button>
                </SimpleTooltip>

                {!isMobile && attachmentButton}
                <SimpleTooltip
                  content={isPinned ? t("notes.unpinNote") : t("notes.pinShort")}
                  side="bottom"
                >
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    className="rounded-xl text-muted-foreground"
                    onClick={() => {
                      setIsPinned(!isPinned);
                      setDirty(true);
                    }}
                  >
                    <motion.span
                      key={String(isPinned)}
                      initial={{ scale: 0.55, rotate: -25 }}
                      animate={{ scale: 1, rotate: 0 }}
                      transition={SPRING_BOUNCY}
                      className="inline-flex items-center justify-center"
                    >
                      {isPinned ? (
                        <PinOff className="size-3.5 text-primary" />
                      ) : (
                        <Pin className="size-3.5" />
                      )}
                    </motion.span>
                  </Button>
                </SimpleTooltip>
                <SimpleTooltip
                  content={activeNote?.is_shared ? t("notes.sharedBadge") : t("notes.shareNote")}
                  side="bottom"
                >
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    className={`rounded-xl transition-colors ${
                      activeNote?.is_shared ||
                      activeNote?.is_shared_with_me ||
                      (activeNote?.collaborator_count ?? 0) > 0
                        ? "bg-primary/10 text-primary hover:bg-primary/15"
                        : "text-muted-foreground"
                    }`}
                    onClick={() => {
                      if (activeNote) {
                        setShareDialogNote({
                          id: activeNote.id,
                          title: title.trim() || activeNote.title,
                          myRole: activeNote.my_role,
                        });
                      }
                    }}
                  >
                    <Share2 className="size-3.5" />
                  </Button>
                </SimpleTooltip>
                <SimpleTooltip content={t("notes.exportMd")} side="bottom">
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    className="rounded-xl text-muted-foreground"
                    onClick={() => void handleExportSingle()}
                  >
                    <Download className="size-3.5" />
                  </Button>
                </SimpleTooltip>
                {canDeleteActiveNote && (
                  <SimpleTooltip content={t("notes.moveToTrash")} side="bottom">
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      className="rounded-xl text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                      onClick={() => void handleDeleteNote()}
                    >
                      <Trash2 className="size-3.5" />
                    </Button>
                  </SimpleTooltip>
                )}
                {isReadOnlyNote ? (
                  <span className="inline-flex h-7.5 items-center gap-1 rounded-[9px] bg-secondary px-2.5 text-xs font-medium text-muted-foreground">
                    <Eye className="size-3.5" />
                    {t("collab.readOnlyBadge")}
                  </span>
                ) : (
                  <Button
                    size="sm"
                    aria-label={dirty ? t("common.save") : t("common.saved")}
                    className="h-7.5 rounded-[9px] px-2 text-xs @xl/toolbar:px-3"
                    disabled={saving || attachments.progress !== null || !dirty}
                    onClick={() => void handleSave()}
                  >
                    <Save className="size-3.5" />
                    <span className="hidden @xl/toolbar:inline">{dirty ? t("common.save") : t("common.saved")}</span>
                  </Button>
                )}
              </div>
            </div>

            {/* Collaboration Attribution Strip (shown when shared with friends) */}
            {activeNote &&
              (activeNote.is_shared_with_me || (activeNote.collaborator_count ?? 0) > 0) && (
                <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border/50 bg-primary/[0.045] px-4 py-1.5 text-[11.5px] md:px-5">
                  <div className="flex min-w-0 flex-wrap items-center gap-2 text-muted-foreground">
                    <span className="inline-flex items-center gap-1 font-medium text-primary">
                      <Users className="size-3.5" />
                      {activeNote.is_shared_with_me && activeNote.owner
                        ? t("collab.sharedByShort", { name: activeNote.owner.display_name })
                        : t("collab.collaboratingTooltip", {
                            count: activeNote.collaborator_count ?? 0,
                          })}
                    </span>
                    {activeNote.is_shared_with_me && (
                      <span className="rounded-full bg-background/80 px-2 py-0.5 text-[10.5px] font-medium text-foreground">
                        {activeNote.my_role === "viewer"
                          ? t("collab.roleViewer")
                          : t("collab.roleEditor")}
                      </span>
                    )}
                    {activeNote.last_edited_by && (
                      <span className="inline-flex items-center gap-1.5">
                        <CatAvatar
                          preset={activeNote.last_edited_by.avatar}
                          className="size-4 shrink-0"
                        />
                        <span>
                          {t("collab.lastEditedBy", {
                            name: activeNote.last_edited_by.display_name,
                            time: dayjs(activeNote.updated_at).format("MM-DD HH:mm"),
                          })}
                        </span>
                      </span>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      setShareDialogNote({
                        id: activeNote.id,
                        title: title.trim() || activeNote.title,
                        myRole: activeNote.my_role,
                      })
                    }
                    className="shrink-0 text-[11px] font-medium text-primary hover:underline"
                  >
                    {t("collab.manageMembersBtn")}
                  </button>
                </div>
              )}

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
                  {editorBody.trim() ? (
                    <ReactMarkdown
                      remarkPlugins={[remarkGfm, remarkFrontmatter]}
                      components={{
                        ...fileRenderers,
                        a: ({ href, children, ...props }) => {
                          if (href?.startsWith(WIKI_NOTE_SCHEME)) {
                            const ref = decodeURIComponent(href.slice(WIKI_NOTE_SCHEME.length));
                            const outlink = noteLinks?.outlinks.find(
                              (l) =>
                                l.target_type === "note" &&
                                (l.target_ref.toLowerCase() === ref.toLowerCase() ||
                                  l.target_note_id === ref),
                            );
                            const existsLocally =
                              Boolean(outlink && !outlink.is_broken) ||
                              notes.some(
                                (n) =>
                                  n.id === ref ||
                                  n.title.trim().toLowerCase() === ref.trim().toLowerCase(),
                              );
                            return (
                              <button
                                type="button"
                                onClick={() => openWikilinkNote(ref)}
                                className={`mx-0.5 inline-flex items-center rounded-md border px-1.5 py-0.5 text-[12.5px] font-medium align-baseline transition-colors ${
                                  existsLocally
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
                          const FallbackA = fileRenderers.a;
                          if (typeof FallbackA === "function") {
                            return (
                              <FallbackA href={href} {...props}>
                                {children}
                              </FallbackA>
                            );
                          }
                          return (
                            <a href={href} target="_blank" rel="noreferrer" {...props}>
                              {children}
                            </a>
                          );
                        },
                        h1: ({ node, ...props }) => (
                          <h1 data-source-line={node?.position?.start?.line} {...props} />
                        ),
                        h2: ({ node, ...props }) => (
                          <h2 data-source-line={node?.position?.start?.line} {...props} />
                        ),
                        h3: ({ node, ...props }) => (
                          <h3 data-source-line={node?.position?.start?.line} {...props} />
                        ),
                        h4: ({ node, ...props }) => (
                          <h4 data-source-line={node?.position?.start?.line} {...props} />
                        ),
                        p: ({ node, ...props }) => (
                          <p data-source-line={node?.position?.start?.line} {...props} />
                        ),
                        ul: ({ node, ...props }) => (
                          <ul data-source-line={node?.position?.start?.line} {...props} />
                        ),
                        ol: ({ node, ...props }) => (
                          <ol data-source-line={node?.position?.start?.line} {...props} />
                        ),
                        li: ({ node, ...props }) => (
                          <li data-source-line={node?.position?.start?.line} {...props} />
                        ),
                        blockquote: ({ node, ...props }) => (
                          <blockquote data-source-line={node?.position?.start?.line} {...props} />
                        ),
                        pre: ({ node, ...props }) => (
                          <pre data-source-line={node?.position?.start?.line} {...props} />
                        ),
                        table: ({ node, ...props }) => (
                          <table data-source-line={node?.position?.start?.line} {...props} />
                        ),
                        tr: ({ node, ...props }) => (
                          <tr data-source-line={node?.position?.start?.line} {...props} />
                        ),
                        hr: ({ node, ...props }) => (
                          <hr data-source-line={node?.position?.start?.line} {...props} />
                        ),
                        input(props) {
                          if (props.type !== "checkbox") return <input {...props} />;
                          const sourceLine = props.node?.position?.start?.line;
                          return (
                            <input
                              type="checkbox"
                              checked={Boolean(props.checked)}
                              onChange={() => {
                                if (!sourceLine) return;
                                const bodyLines = editorBody.split("\n");
                                const idx = sourceLine - 1;
                                if (idx < 0 || idx >= bodyLines.length) return;
                                bodyLines[idx] = bodyLines[idx].replace(
                                  /^(\s*-\s+\[)([ xX])(\])/,
                                  (_, p1: string, state: string, p3: string) =>
                                    `${p1}${state.toLowerCase() === "x" ? " " : "x"}${p3}`,
                                );
                                setContent(replaceFrontmatterBody(content, bodyLines.join("\n")));
                                setDirty(true);
                              }}
                              className="mr-1.5 size-3.5 cursor-pointer accent-primary align-middle"
                            />
                          );
                        },
                      }}
                    >
                      {preprocessWikilinks(editorBody)}
                    </ReactMarkdown>
                  ) : (
                    <p className="text-xs text-muted-foreground">{t("notes.noPreviewContent")}</p>
                  )}
                  <NoteLinksPanel
                    links={noteLinks}
                    onOpenNote={(targetId) => {
                      if (notes.length > 0 && !notes.some((n) => n.id === targetId)) {
                        navigate(`/wiki?id=${targetId}`);
                      } else {
                        selectNote(targetId);
                      }
                    }}
                    onOpenKnowledgeDoc={(docId) => navigate(`/knowledge/${docId}`)}
                    onCreateMissingNote={
                      isReadOnlyNote
                        ? undefined
                        : (missingTitle) => void handleCreateNoteWithTitle(missingTitle, groupId || null)
                    }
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

      {/* Move Note to Group Dialog (shadcn/ui Collapsible Tree) */}
      <Dialog
        open={Boolean(moveNoteTarget)}
        onOpenChange={(open) => !open && setMoveNoteTarget(null)}
      >
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>{t("notes.moveDialogTitle")}</DialogTitle>
            <DialogDescription>
              {t("notes.moveDialogDesc", { title: moveNoteTarget?.title || "" })}
            </DialogDescription>
          </DialogHeader>
          <DialogBody>
            <GroupTree
              key={moveNoteTarget?.id || "move-tree"}
              groups={groups}
              selectedGroupId={moveDestGroupId}
              onSelect={setMoveDestGroupId}
            />
          </DialogBody>
          <DialogFooter>
            <Button
              variant="outline"
              className="rounded-xl"
              onClick={() => setMoveNoteTarget(null)}
            >
              {t("common.cancel")}
            </Button>
            <Button className="rounded-xl" onClick={() => void handleConfirmMoveNote()}>
              {t("notes.confirmMove")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Rename Note Dialog */}
      <Dialog
        open={Boolean(renameNoteTarget)}
        onOpenChange={(open) => !open && setRenameNoteTarget(null)}
      >
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>{t("notes.renameDialogTitle")}</DialogTitle>
            <DialogDescription>{t("notes.renameDialogDesc")}</DialogDescription>
          </DialogHeader>
          <DialogBody className="space-y-2">
            <Label htmlFor="rename-note-input">{t("notes.noteTitleLabel")}</Label>
            <Input
              id="rename-note-input"
              autoFocus
              value={renameNoteTitle}
              onChange={(e) => setRenameNoteTitle(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void handleConfirmRenameNote();
              }}
              className="rounded-xl"
            />
          </DialogBody>
          <DialogFooter>
            <Button
              variant="outline"
              className="rounded-xl"
              onClick={() => setRenameNoteTarget(null)}
            >
              {t("common.cancel")}
            </Button>
            <Button className="rounded-xl" onClick={() => void handleConfirmRenameNote()}>
              {t("common.save")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Group Create/Rename Dialog */}
      <Dialog open={groupDialogOpen} onOpenChange={setGroupDialogOpen}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>
              {groupDialogMode === "create"
                ? t("notes.groupDialogCreateTitle")
                : t("notes.groupDialogRenameTitle")}
            </DialogTitle>
            <DialogDescription>
              {groupDialogMode === "create"
                ? groupDialogParentId
                  ? t("notes.groupDialogCreateSubDesc")
                  : t("notes.groupDialogCreateRootDesc")
                : t("notes.groupDialogRenameDesc")}
            </DialogDescription>
          </DialogHeader>
          <DialogBody className="space-y-2">
            <Label htmlFor="group-name">{t("notes.groupNameLabel")}</Label>
            <Input
              id="group-name"
              autoFocus
              value={groupDialogName}
              onChange={(e) => setGroupDialogName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void handleGroupDialogSubmit();
              }}
              placeholder={t("notes.groupNamePlaceholder")}
              className="rounded-xl"
            />
          </DialogBody>
          <DialogFooter>
            <Button variant="outline" className="rounded-xl" onClick={() => setGroupDialogOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button className="rounded-xl" onClick={() => void handleGroupDialogSubmit()}>
              {t("common.confirm")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={Boolean(deleteGroupTarget)}
        onOpenChange={(open) => !open && setDeleteGroupTarget(null)}
        title={t("notes.deleteGroupTitle")}
        description={t("notes.deleteGroupDesc", { name: deleteGroupTarget?.name || "" })}
        confirmLabel={t("notes.confirmDelete")}
        destructive
        onConfirm={() => {
          if (deleteGroupTarget) void handleDeleteGroup(deleteGroupTarget);
        }}
      />

      <NoteShareDialog
        open={Boolean(shareDialogNote)}
        onOpenChange={(open) => !open && setShareDialogNote(null)}
        noteId={shareDialogNote?.id ?? null}
        noteTitle={shareDialogNote?.title ?? ""}
        myRole={shareDialogNote?.myRole ?? "owner"}
        onShareStatusChanged={(nid, isSharedActive) => {
          setNotes((prev) =>
            prev.map((item) => (item.id === nid ? { ...item, is_shared: isSharedActive } : item)),
          );
          setActiveNote((prev) =>
            prev && prev.id === nid ? { ...prev, is_shared: isSharedActive } : prev,
          );
        }}
        onCollaboratorsChanged={(nid, data) => {
          const count = data.collaborators.length;
          setNotes((prev) =>
            prev.map((item) => (item.id === nid ? { ...item, collaborator_count: count } : item)),
          );
          setActiveNote((prev) =>
            prev && prev.id === nid ? { ...prev, collaborator_count: count } : prev,
          );
        }}
        onLeftShare={(nid) => {
          if (selectedNoteId === nid) {
            setSelectedNoteId(null);
            setActiveNote(null);
            setSearchParams({});
          }
          void Promise.all([loadNotes(), loadGroups()]);
        }}
      />

      <CollaboratorsDialog
        open={Boolean(collabGroupTarget)}
        onOpenChange={(open) => !open && setCollabGroupTarget(null)}
        resourceType="note_group"
        resourceId={collabGroupTarget?.id ?? null}
        resourceTitle={collabGroupTarget?.name ?? ""}
        onChanged={() => void loadGroups()}
        onLeft={() => {
          setSelectedNoteId(null);
          setActiveNote(null);
          setSearchParams({});
          void Promise.all([loadNotes(), loadGroups()]);
        }}
      />

      {/* Optimistic Locking Conflict Dialog */}
      <Dialog
        open={Boolean(conflictState)}
        onOpenChange={(open) => !open && setConflictState(null)}
      >
        <DialogContent className="rounded-2xl sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-amber-600 dark:text-amber-400">
              <AlertTriangle className="size-4.5" />
              {t("collab.conflictTitle")}
            </DialogTitle>
            <DialogDescription className="text-xs leading-relaxed">
              {t("collab.conflictDesc", {
                name:
                  conflictState?.lastEditedBy?.display_name ?? t("collab.anotherCollaborator"),
                time: conflictState
                  ? dayjs(conflictState.updatedAt).format("YYYY-MM-DD HH:mm:ss")
                  : "",
              })}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2 sm:justify-end">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="rounded-xl text-xs"
              onClick={() => {
                if (!conflictState) return;
                const latest = conflictState.latestNote;
                setActiveNote(latest);
                setTitle(latest.title);
                setContent(latest.content);
                setGroupId(latest.group_id || "");
                setIsPinned(latest.is_pinned);
                setDirty(false);
                setInsertedImages(new Set());
                reloadFiles();
                setConflictState(null);
              }}
            >
              {t("collab.loadLatestBtn")}
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              className="rounded-xl text-xs"
              onClick={() => void handleSave(true)}
            >
              {t("collab.forceOverwriteBtn")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <NoteRevisionsDialog
        open={revisionsOpen}
        onOpenChange={setRevisionsOpen}
        note={activeNote}
        readOnly={isReadOnlyNote}
        onRestored={(updated) => {
          setActiveNote(updated);
          setTitle(updated.title);
          setContent(updated.content);
          setDirty(false);
          void Promise.all([loadNotes(), loadGroups()]);
          api
            .get<NoteLinksResponse>(`/notes/${updated.id}/links`)
            .then(({ data }) => setNoteLinks(data))
            .catch(() => {});
        }}
      />
    </div>
  );
}
