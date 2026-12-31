import {
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent,
  type MutableRefObject,
} from "react";
import dayjs from "dayjs";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { AnimatePresence, motion } from "motion/react";
import { FAST_EASE } from "@/lib/motion";
import {
  Bold,
  Calendar,
  CheckSquare,
  Code,
  Code2,
  Columns3,
  Heading1,
  Heading2,
  Heading3,
  IndentDecrease,
  IndentIncrease,
  Lightbulb,
  Link2,
  List,
  ListOrdered,
  Minus,
  Plus,
  Quote,
  Rows3,
  Table,
  Trash2,
  UploadCloud,
  type LucideIcon,
} from "lucide-react";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { useStableHandlers } from "@/hooks/use-stable-handlers";
import {
  renumberAfterDeletion,
  renumberAfterInsertion,
  trackClearedItem,
  type ClearedItem,
} from "@/lib/ordered-list";

interface SlashCommand {
  id: string;
  label: string;
  desc: string;
  keywords: string[];
  icon: LucideIcon;
  shortcut?: string;
  build: () => { text: string; selectionStart: number; selectionEnd?: number };
}

function createSlashCommands(t: TFunction): SlashCommand[] {
  const h1Sample = t("editor.cmdH1Sample");
  const h2Sample = t("editor.cmdH2Sample");
  const h3Sample = t("editor.cmdH3Sample");
  const todoSample = t("editor.cmdTodoSample");
  const ulSample = t("editor.cmdUlSample");
  const olSample = t("editor.cmdOlSample");
  const quoteSample = t("editor.cmdQuoteSample");
  const calloutPrefix = t("editor.cmdCalloutPrefix");
  const calloutSample = t("editor.cmdCalloutSample");
  const codeComment = t("editor.cmdCodeBlockComment");
  const col1 = t("editor.cmdTableCol", { n: 1 });
  const col2 = t("editor.cmdTableCol", { n: 2 });
  const cell1 = t("editor.cmdTableCell", { n: 1 });
  const cell2 = t("editor.cmdTableCell", { n: 2 });
  const linkSample = t("editor.cmdLinkSample");
  const boldSample = t("editor.cmdBoldSample");

  return [
    {
      id: "h1",
      label: t("editor.cmdH1Label"),
      desc: t("editor.cmdH1Desc"),
      keywords: ["h1", "heading1", "title", "biaoti", "标题", "一级"],
      icon: Heading1,
      shortcut: "#",
      build: () => ({
        text: `# ${h1Sample}`,
        selectionStart: 2,
        selectionEnd: 2 + h1Sample.length,
      }),
    },
    {
      id: "h2",
      label: t("editor.cmdH2Label"),
      desc: t("editor.cmdH2Desc"),
      keywords: ["h2", "heading2", "biaoti", "标题", "二级"],
      icon: Heading2,
      shortcut: "##",
      build: () => ({
        text: `## ${h2Sample}`,
        selectionStart: 3,
        selectionEnd: 3 + h2Sample.length,
      }),
    },
    {
      id: "h3",
      label: t("editor.cmdH3Label"),
      desc: t("editor.cmdH3Desc"),
      keywords: ["h3", "heading3", "biaoti", "标题", "三级"],
      icon: Heading3,
      shortcut: "###",
      build: () => ({
        text: `### ${h3Sample}`,
        selectionStart: 4,
        selectionEnd: 4 + h3Sample.length,
      }),
    },
    {
      id: "todo",
      label: t("editor.cmdTodoLabel"),
      desc: t("editor.cmdTodoDesc"),
      keywords: ["todo", "task", "check", "checkbox", "任务", "待办", "清单"],
      icon: CheckSquare,
      shortcut: "[]",
      build: () => ({
        text: `- [ ] ${todoSample}`,
        selectionStart: 6,
        selectionEnd: 6 + todoSample.length,
      }),
    },
    {
      id: "ul",
      label: t("editor.cmdUlLabel"),
      desc: t("editor.cmdUlDesc"),
      keywords: ["ul", "list", "bullet", "列表", "无序"],
      icon: List,
      shortcut: "-",
      build: () => ({
        text: `- ${ulSample}`,
        selectionStart: 2,
        selectionEnd: 2 + ulSample.length,
      }),
    },
    {
      id: "ol",
      label: t("editor.cmdOlLabel"),
      desc: t("editor.cmdOlDesc"),
      keywords: ["ol", "number", "ordered", "列表", "有序", "编号"],
      icon: ListOrdered,
      shortcut: "1.",
      build: () => ({
        text: `1. ${olSample}`,
        selectionStart: 3,
        selectionEnd: 3 + olSample.length,
      }),
    },
    {
      id: "quote",
      label: t("editor.cmdQuoteLabel"),
      desc: t("editor.cmdQuoteDesc"),
      keywords: ["quote", "blockquote", "yinyong", "引用"],
      icon: Quote,
      shortcut: ">",
      build: () => ({
        text: `> ${quoteSample}`,
        selectionStart: 2,
        selectionEnd: 2 + quoteSample.length,
      }),
    },
    {
      id: "callout",
      label: t("editor.cmdCalloutLabel"),
      desc: t("editor.cmdCalloutDesc"),
      keywords: ["callout", "tip", "note", "info", "提示", "高亮"],
      icon: Lightbulb,
      build: () => ({
        text: `${calloutPrefix}${calloutSample}`,
        selectionStart: calloutPrefix.length,
        selectionEnd: calloutPrefix.length + calloutSample.length,
      }),
    },
    {
      id: "code",
      label: t("editor.cmdCodeBlockLabel"),
      desc: t("editor.cmdCodeBlockDesc"),
      keywords: ["code", "codeblock", "fence", "daima", "代码", "代码块"],
      icon: Code2,
      shortcut: "```",
      build: () => ({
        text: `\`\`\`ts\n${codeComment}\n\`\`\``,
        selectionStart: 6,
        selectionEnd: 6 + codeComment.length,
      }),
    },
    {
      id: "inline-code",
      label: t("editor.cmdInlineCodeLabel"),
      desc: "`code`",
      keywords: ["inline", "codeinline", "行内代码"],
      icon: Code,
      shortcut: "`",
      build: () => ({ text: "`code`", selectionStart: 1, selectionEnd: 5 }),
    },
    {
      id: "table",
      label: t("editor.cmdTableLabel"),
      desc: t("editor.cmdTableDesc"),
      keywords: ["table", "biaoge", "表格"],
      icon: Table,
      build: () => {
        const tpl = `| ${col1} | ${col2} |\n| --- | --- |\n| ${cell1} | ${cell2} |\n`;
        return { text: tpl, selectionStart: 2, selectionEnd: 2 + col1.length };
      },
    },
    {
      id: "link",
      label: t("editor.cmdLinkLabel"),
      desc: t("editor.cmdLinkDesc"),
      keywords: ["link", "url", "lianjie", "链接"],
      icon: Link2,
      build: () => ({
        text: `[${linkSample}](https://example.com)`,
        selectionStart: 1,
        selectionEnd: 1 + linkSample.length,
      }),
    },
    {
      id: "bold",
      label: t("editor.cmdBoldLabel"),
      desc: t("editor.cmdBoldDesc"),
      keywords: ["bold", "strong", "jiacu", "加粗", "粗体"],
      icon: Bold,
      shortcut: "**",
      build: () => ({
        text: `**${boldSample}**`,
        selectionStart: 2,
        selectionEnd: 2 + boldSample.length,
      }),
    },
    {
      id: "hr",
      label: t("editor.cmdDividerLabel"),
      desc: t("editor.cmdDividerDesc"),
      keywords: ["hr", "divider", "line", "分隔线", "分割线"],
      icon: Minus,
      shortcut: "---",
      build: () => ({ text: "---\n", selectionStart: 4 }),
    },
    {
      id: "date",
      label: t("editor.cmdDateLabel"),
      desc: dayjs().format("YYYY-MM-DD"),
      keywords: ["date", "today", "time", "riqi", "日期", "今天"],
      icon: Calendar,
      build: () => {
        const d = dayjs().format("YYYY-MM-DD");
        return { text: d, selectionStart: d.length };
      },
    },
  ];
}

type BlockKind = "table" | "todo" | "ul" | "ol";

interface FloatingAnchor {
  key: string;
  kind: BlockKind;
  lineIndex: number;
  startLine: number;
  endLine: number;
  isActiveBlock: boolean;
}

interface SlashTriggerState {
  startIndex: number;
  query: string;
  top: number;
  left: number;
}

interface BlockMenuState {
  lineIndex: number;
  kind: BlockKind;
  top: number;
}

interface LineMeta {
  index: number;
  text: string;
  start: number;
  end: number;
}

interface TableContext {
  lines: LineMeta[];
  startLine: number;
  endLine: number;
  curLine: number;
  curCol: number;
  colCount: number;
  rowCount: number;
}

function splitLinesWithOffsets(text: string): LineMeta[] {
  const raw = text.split("\n");
  const out: LineMeta[] = [];
  let offset = 0;
  for (let i = 0; i < raw.length; i++) {
    const line = raw[i];
    out.push({ index: i, text: line, start: offset, end: offset + line.length });
    offset += line.length + 1;
  }
  return out;
}

function isTableLine(line: string): boolean {
  const t = line.trim();
  return t.startsWith("|") && t.indexOf("|", 1) !== -1;
}

function isSeparatorLine(line: string): boolean {
  const t = line.trim();
  if (!t.includes("|")) return false;
  return /^\|?(\s*:?-{2,}:?\s*\|)+\s*:?-{0,}:?\s*\|?$/.test(t);
}

function isTodoLine(line: string): boolean {
  return /^\s*-\s+\[[ xX]\]\s*/.test(line);
}

function isUlLine(line: string): boolean {
  return !isTodoLine(line) && /^\s*[-*]\s+/.test(line);
}

function isOlLine(line: string): boolean {
  return /^\s*\d+\.\s+/.test(line);
}

function parseTableCells(line: string): string[] {
  let trimmed = line.trim();
  if (trimmed.startsWith("|")) trimmed = trimmed.slice(1);
  if (trimmed.endsWith("|")) trimmed = trimmed.slice(0, -1);
  return trimmed.split("|").map((c) => c.trim());
}

function formatTableRow(cells: string[]): string {
  return `| ${cells.map((c) => c.trim()).join(" | ")} |`;
}

function detectTableAtLine(lines: LineMeta[], lineIdx: number, caret?: number): TableContext | null {
  const curLineMeta = lines[lineIdx];
  if (!curLineMeta || !isTableLine(curLineMeta.text)) return null;

  let startLine = curLineMeta.index;
  while (startLine > 0 && isTableLine(lines[startLine - 1].text)) {
    startLine--;
  }
  let endLine = curLineMeta.index;
  while (endLine < lines.length - 1 && isTableLine(lines[endLine + 1].text)) {
    endLine++;
  }

  if (endLine - startLine < 1 || !isSeparatorLine(lines[startLine + 1].text)) {
    return null;
  }

  const headerCells = parseTableCells(lines[startLine].text);
  const colCount = Math.max(1, headerCells.length);

  let curCol = 0;
  if (caret !== undefined && caret >= curLineMeta.start && caret <= curLineMeta.end) {
    const beforeCaretInLine = curLineMeta.text.slice(0, caret - curLineMeta.start);
    const pipesBefore = (beforeCaretInLine.match(/\|/g) || []).length;
    curCol = Math.min(Math.max(0, pipesBefore - 1), colCount - 1);
  }

  return {
    lines,
    startLine,
    endLine,
    curLine: curLineMeta.index,
    curCol,
    colCount,
    rowCount: endLine - startLine,
  };
}

function collectActionableAnchors(lines: LineMeta[], activeLineIndex: number): FloatingAnchor[] {
  const anchors: FloatingAnchor[] = [];
  let i = 0;

  while (i < lines.length) {
    // 1. Table block
    const tbl = detectTableAtLine(lines, i);
    if (tbl && tbl.startLine === i) {
      const activeInside = activeLineIndex >= tbl.startLine && activeLineIndex <= tbl.endLine;
      anchors.push({
        key: `table-${tbl.startLine}`,
        kind: "table",
        lineIndex: activeInside ? activeLineIndex : tbl.startLine,
        startLine: tbl.startLine,
        endLine: tbl.endLine,
        isActiveBlock: activeInside,
      });
      i = tbl.endLine + 1;
      continue;
    }

    // 2. Todo list block
    if (isTodoLine(lines[i].text)) {
      const start = i;
      while (i + 1 < lines.length && isTodoLine(lines[i + 1].text)) i++;
      const activeInside = activeLineIndex >= start && activeLineIndex <= i;
      anchors.push({
        key: `todo-${start}`,
        kind: "todo",
        lineIndex: activeInside ? activeLineIndex : start,
        startLine: start,
        endLine: i,
        isActiveBlock: activeInside,
      });
      i++;
      continue;
    }

    // 3. Unordered list block
    if (isUlLine(lines[i].text)) {
      const start = i;
      while (i + 1 < lines.length && isUlLine(lines[i + 1].text)) i++;
      const activeInside = activeLineIndex >= start && activeLineIndex <= i;
      anchors.push({
        key: `ul-${start}`,
        kind: "ul",
        lineIndex: activeInside ? activeLineIndex : start,
        startLine: start,
        endLine: i,
        isActiveBlock: activeInside,
      });
      i++;
      continue;
    }

    // 4. Ordered list block
    if (isOlLine(lines[i].text)) {
      const start = i;
      while (i + 1 < lines.length && isOlLine(lines[i + 1].text)) i++;
      const activeInside = activeLineIndex >= start && activeLineIndex <= i;
      anchors.push({
        key: `ol-${start}`,
        kind: "ol",
        lineIndex: activeInside ? activeLineIndex : start,
        startLine: start,
        endLine: i,
        isActiveBlock: activeInside,
      });
      i++;
      continue;
    }

    i++;
  }

  return anchors;
}

function cellCaretPositionInRow(rowLine: string, colIndex: number): number {
  let pipeCount = 0;
  for (let i = 0; i < rowLine.length; i++) {
    if (rowLine[i] === "|") {
      if (pipeCount === colIndex) {
        return Math.min(rowLine.length, i + (rowLine[i + 1] === " " ? 2 : 1));
      }
      pipeCount++;
    }
  }
  return rowLine.length;
}

function getCaretCoordinates(textarea: HTMLTextAreaElement, position: number) {
  const mirror = document.createElement("div");
  const style = window.getComputedStyle(textarea);

  const props = [
    "boxSizing",
    "width",
    "fontFamily",
    "fontSize",
    "fontWeight",
    "fontStyle",
    "letterSpacing",
    "lineHeight",
    "textTransform",
    "paddingTop",
    "paddingRight",
    "paddingBottom",
    "paddingLeft",
    "borderTopWidth",
    "borderRightWidth",
    "borderBottomWidth",
    "borderLeftWidth",
    "tabSize",
  ] as const;

  mirror.style.position = "absolute";
  mirror.style.visibility = "hidden";
  mirror.style.whiteSpace = "pre-wrap";
  mirror.style.wordWrap = "break-word";
  mirror.style.overflow = "hidden";
  mirror.style.top = "0";
  mirror.style.left = "-9999px";

  for (const prop of props) {
    mirror.style[prop] = style[prop];
  }
  mirror.style.width = `${textarea.clientWidth}px`;

  mirror.textContent = textarea.value.slice(0, position);
  const marker = document.createElement("span");
  marker.textContent = "\u200b";
  mirror.appendChild(marker);
  document.body.appendChild(mirror);

  const top = marker.offsetTop - textarea.scrollTop;
  const left = marker.offsetLeft - textarea.scrollLeft;
  const lineHeight = parseFloat(style.lineHeight) || 28;

  document.body.removeChild(mirror);
  return { top, left, lineHeight };
}

interface LineLayout {
  heights: number[];
  tops: number[];
}

/** Heights of measured lines by their text, valid for one width and font. */
interface LineHeightCache {
  key: string;
  heights: Map<string, number>;
}

const MAX_CACHED_LINES = 5000;

/** Measures only the lines whose text is not in the cache, which is one line while typing. */
function measureVisualLineLayout(
  textarea: HTMLTextAreaElement,
  lines: LineMeta[],
  cache: LineHeightCache,
): LineLayout {
  const style = window.getComputedStyle(textarea);
  const lineHeight = parseFloat(style.lineHeight) || 28;
  const paddingTop = parseFloat(style.paddingTop) || 20;
  const contentWidth =
    textarea.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);

  if (contentWidth <= 0) {
    const heights = lines.map(() => lineHeight);
    const tops = heights.map((_, idx) => paddingTop + idx * lineHeight);
    return { heights, tops };
  }

  const props = [
    "fontFamily",
    "fontSize",
    "fontWeight",
    "letterSpacing",
    "lineHeight",
    "tabSize",
  ] as const;
  const key = [contentWidth, ...props.map((prop) => style[prop])].join("|");
  if (cache.key !== key || cache.heights.size > MAX_CACHED_LINES) {
    cache.key = key;
    cache.heights = new Map();
  }

  const unmeasured = [...new Set(lines.map((l) => l.text))].filter(
    (text) => text && !cache.heights.has(text),
  );
  if (unmeasured.length > 0) {
    const mirror = document.createElement("div");
    mirror.style.position = "absolute";
    mirror.style.visibility = "hidden";
    mirror.style.top = "0";
    mirror.style.left = "-9999px";
    mirror.style.width = `${contentWidth}px`;
    for (const prop of props) mirror.style[prop] = style[prop];
    mirror.style.whiteSpace = "pre-wrap";
    mirror.style.overflowWrap = "break-word";
    mirror.style.wordBreak = "break-word";
    for (const text of unmeasured) {
      const row = document.createElement("div");
      row.textContent = text;
      mirror.appendChild(row);
    }
    document.body.appendChild(mirror);
    unmeasured.forEach((text, i) => {
      cache.heights.set(text, mirror.children[i].getBoundingClientRect().height);
    });
    document.body.removeChild(mirror);
  }

  const heights: number[] = [];
  const tops: number[] = [];
  let acc = paddingTop;
  for (const line of lines) {
    const h = Math.max(lineHeight, cache.heights.get(line.text) ?? 0);
    tops.push(acc);
    heights.push(h);
    acc += h;
  }
  return { heights, tops };
}

function isSameLayout(a: LineLayout, b: LineLayout): boolean {
  return (
    a.tops.length === b.tops.length &&
    a.tops[0] === b.tops[0] &&
    a.heights.every((h, i) => h === b.heights[i])
  );
}

/** Changes the text as if it was typed, since setting `value` would empty the undo history. */
function replaceKeepingUndo(textarea: HTMLTextAreaElement, next: string, caret: number) {
  const current = textarea.value;
  let start = 0;
  while (start < next.length && current[start] === next[start]) start++;
  let end = 0;
  while (
    end < Math.min(current.length, next.length) - start &&
    current[current.length - 1 - end] === next[next.length - 1 - end]
  ) {
    end++;
  }
  const { scrollTop } = textarea;
  const inserted = next.slice(start, next.length - end);
  textarea.setSelectionRange(start, current.length - end);
  document.execCommand(inserted ? "insertText" : "delete", false, inserted);
  if (textarea.value !== next) textarea.value = next;
  textarea.setSelectionRange(caret, caret);
  // The command scrolls to the end of what it changed.
  textarea.scrollTop = scrollTop;
}

function detectSlashTrigger(text: string, caret: number): { startIndex: number; query: string } | null {
  const before = text.slice(0, caret);
  const lastNewline = before.lastIndexOf("\n");
  const currentLine = before.slice(lastNewline + 1);
  const slashPosInLine = currentLine.lastIndexOf("/");
  if (slashPosInLine === -1) return null;

  if (slashPosInLine > 0 && !/\s/.test(currentLine[slashPosInLine - 1])) {
    return null;
  }

  const query = currentLine.slice(slashPosInLine + 1);
  if (/\s|\//.test(query) || query.length > 20) {
    return null;
  }

  return {
    startIndex: lastNewline + 1 + slashPosInLine,
    query,
  };
}

export interface EditorScrollSyncPayload {
  line: number; // 1-based fractional source line at viewport top
  ratio: number; // 0..1 fallback scroll ratio
  atTop: boolean;
  atBottom: boolean;
}

interface MarkdownSlashEditorProps {
  inputRef?: MutableRefObject<HTMLTextAreaElement | null>;
  onFiles?: (files: FileList) => void;
  value: string;
  onChange: (nextValue: string) => void;
  className?: string;
  placeholder?: string;
  externalTriggerCount?: number;
  onScrollSync?: (payload: EditorScrollSyncPayload) => void;
  scrollToLineRef?: MutableRefObject<((payload: EditorScrollSyncPayload) => void) | null>;
}

const LineNumbers = memo(function LineNumbers({
  heights,
  activeLine,
  onSelect,
}: {
  heights: number[];
  activeLine: number;
  onSelect: (lineIndex: number) => void;
}) {
  return heights.map((height, i) => (
    <div
      key={i}
      style={{ height: `${height}px` }}
      onClick={() => onSelect(i)}
      className={`cursor-pointer tabular-nums transition-colors ${
        i === activeLine
          ? "font-semibold text-primary"
          : "text-muted-foreground/45 hover:text-muted-foreground"
      }`}
    >
      {i + 1}
    </div>
  ));
});

const BLOCK_ANCHORS = {
  table: { icon: Table, tooltip: "editor.tableTooltip" },
  todo: { icon: CheckSquare, tooltip: "editor.todoTooltip" },
  ol: { icon: ListOrdered, tooltip: "editor.olTooltip" },
  ul: { icon: List, tooltip: "editor.ulTooltip" },
} as const;

const BlockAnchor = memo(function BlockAnchor({
  kind,
  lineIndex,
  top,
  isOpen,
  isActive,
  onToggle,
}: {
  kind: BlockKind;
  lineIndex: number;
  top: number;
  isOpen: boolean;
  isActive: boolean;
  onToggle: (kind: BlockKind, lineIndex: number, top: number) => void;
}) {
  const { t } = useTranslation();
  const { icon: Icon, tooltip } = BLOCK_ANCHORS[kind];
  return (
    <SimpleTooltip content={t(tooltip)} side="right">
      <button
        type="button"
        data-floating-anchor="true"
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => onToggle(kind, lineIndex, top)}
        style={{ top: `${top}px` }}
        className={`absolute left-1.5 z-20 flex size-5.5 items-center justify-center rounded-lg transition-all sm:left-2 ${
          isOpen
            ? "bg-primary/20 text-primary shadow-2xs ring-1 ring-primary/35"
            : isActive
              ? "bg-accent text-accent-foreground hover:bg-primary/20"
              : "text-primary/55 hover:bg-accent hover:text-accent-foreground"
        }`}
      >
        <Icon className="size-3.5" />
      </button>
    </SimpleTooltip>
  );
});

export function MarkdownSlashEditor({
  inputRef,
  onFiles,
  value,
  onChange,
  className = "",
  placeholder,
  externalTriggerCount = 0,
  onScrollSync,
  scrollToLineRef,
}: MarkdownSlashEditorProps) {
  const { t } = useTranslation();
  const effectivePlaceholder = placeholder ?? t("editor.placeholder");
  const slashCommands = useMemo(() => createSlashCommands(t), [t]);
  const [draggingFiles, setDraggingFiles] = useState(false);
  const textPaneRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const setInput = useCallback((element: HTMLTextAreaElement | null) => {
    textareaRef.current = element;
    if (inputRef) inputRef.current = element;
  }, [inputRef]);
  const gutterRef = useRef<HTMLDivElement | null>(null);
  const slashMenuRef = useRef<HTMLDivElement | null>(null);
  const blockMenuRef = useRef<HTMLDivElement | null>(null);
  const lastExternalTriggerRef = useRef(externalTriggerCount);
  const ignoreNextScrollSyncRef = useRef(false);

  const [slashState, setSlashState] = useState<SlashTriggerState | null>(null);
  const [blockMenu, setBlockMenu] = useState<BlockMenuState | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const [caretPos, setCaretPos] = useState<number>(0);
  const [paneHeight, setPaneHeight] = useState(Infinity);
  const [scrollTop, setScrollTop] = useState<number>(0);
  const [lineLayout, setLineLayout] = useState<LineLayout>({ heights: [], tops: [] });
  const lineHeightCacheRef = useRef<LineHeightCache>({ key: "", heights: new Map() });
  const clearedItemRef = useRef<ClearedItem | null>(null);
  const renumberingRef = useRef(false);
  const [resizeTick, setResizeTick] = useState(0);

  const lines = useMemo(() => splitLinesWithOffsets(value), [value]);

  const activeLineIndex = useMemo(() => {
    const found = lines.find((l) => caretPos >= l.start && caretPos <= l.end);
    return found ? found.index : 0;
  }, [lines, caretPos]);

  const actionableAnchors = useMemo(
    () => collectActionableAnchors(lines, activeLineIndex),
    [lines, activeLineIndex],
  );

  const filteredCommands = useMemo(() => {
    if (!slashState) return [];
    const q = slashState.query.trim().toLowerCase();
    if (!q) return slashCommands;
    return slashCommands.filter(
      (cmd) =>
        cmd.label.toLowerCase().includes(q) ||
        cmd.desc.toLowerCase().includes(q) ||
        cmd.keywords.some((k) => k.toLowerCase().includes(q)),
    );
  }, [slashState, slashCommands]);

  useLayoutEffect(() => {
    const ta = textareaRef.current;
    if (!ta) return;
    const next = measureVisualLineLayout(ta, lines, lineHeightCacheRef.current);
    // Most keys leave every line as high as it was, so there is nothing to render again.
    setLineLayout((prev) => (isSameLayout(prev, next) ? prev : next));
  }, [lines, resizeTick]);

  useEffect(() => {
    const ta = textareaRef.current;
    if (!ta || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      setPaneHeight(textPaneRef.current?.clientHeight ?? ta.clientHeight);
      setResizeTick((t) => t + 1);
    });
    observer.observe(ta);
    return () => observer.disconnect();
  }, []);

  const applyEditAndCaret = useCallback(
    (nextVal: string, selStart: number, selEnd?: number) => {
      const finalEnd = selEnd ?? selStart;
      onChange(nextVal);
      setCaretPos(finalEnd);
      requestAnimationFrame(() => {
        const ta = textareaRef.current;
        if (!ta) return;
        ta.focus();
        ta.setSelectionRange(selStart, finalEnd);
      });
    },
    [onChange],
  );

  const computePopupPosition = useCallback((ta: HTMLTextAreaElement, posIdx: number) => {
    const coords = getCaretCoordinates(ta, posIdx);
    const menuWidth = 264;
    const menuHeight = 292;
    const maxLeft = Math.max(12, ta.clientWidth - menuWidth - 12);
    const left = Math.min(Math.max(12, coords.left), maxLeft);

    const belowTop = coords.top + coords.lineHeight + 6;
    const fitsBelow = belowTop + menuHeight <= ta.clientHeight - 8;
    const top = fitsBelow
      ? belowTop
      : Math.max(8, coords.top - Math.min(menuHeight, coords.top - 8));

    return { top, left };
  }, []);

  const updateSlashDetection = useCallback(
    (nextText: string, caret: number) => {
      setCaretPos(caret);
      const ta = textareaRef.current;
      if (!ta) return;
      const detected = detectSlashTrigger(nextText, caret);
      if (!detected) {
        setSlashState(null);
        return;
      }
      const pos = computePopupPosition(ta, caret);
      setSlashState({
        startIndex: detected.startIndex,
        query: detected.query,
        top: pos.top,
        left: pos.left,
      });
      setBlockMenu(null);
      setActiveIndex(0);
    },
    [computePopupPosition],
  );

  const openSlashMenuAtPosition = useCallback(
    (targetPos?: number) => {
      const ta = textareaRef.current;
      if (!ta) return;
      ta.focus();
      const start = targetPos ?? ta.selectionStart ?? value.length;
      const end = targetPos ?? ta.selectionEnd ?? value.length;
      const prevChar = start > 0 ? value[start - 1] : "";
      const prefix = prevChar && !/\s/.test(prevChar) ? " /" : "/";
      const nextVal = value.slice(0, start) + prefix + value.slice(end);
      const nextCaret = start + prefix.length;
      onChange(nextVal);
      setCaretPos(nextCaret);
      setBlockMenu(null);
      requestAnimationFrame(() => {
        if (!textareaRef.current) return;
        textareaRef.current.focus();
        textareaRef.current.setSelectionRange(nextCaret, nextCaret);
        updateSlashDetection(nextVal, nextCaret);
      });
    },
    [value, onChange, updateSlashDetection],
  );

  useEffect(() => {
    if (externalTriggerCount === lastExternalTriggerRef.current) return;
    lastExternalTriggerRef.current = externalTriggerCount;
    openSlashMenuAtPosition();
  }, [externalTriggerCount, openSlashMenuAtPosition]);

  useEffect(() => {
    if (!slashState && !blockMenu) return;
    const onPointerDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (
        slashState &&
        !slashMenuRef.current?.contains(target) &&
        !textareaRef.current?.contains(target)
      ) {
        setSlashState(null);
      }
      if (
        blockMenu &&
        !blockMenuRef.current?.contains(target) &&
        !(target instanceof HTMLElement && target.closest("[data-floating-anchor]"))
      ) {
        setBlockMenu(null);
      }
    };
    window.addEventListener("mousedown", onPointerDown);
    return () => window.removeEventListener("mousedown", onPointerDown);
  }, [slashState, blockMenu]);

  useEffect(() => {
    if (!slashState || !slashMenuRef.current) return;
    const el = slashMenuRef.current.querySelector(`[data-slash-idx="${activeIndex}"]`);
    if (el instanceof HTMLElement) {
      el.scrollIntoView({ block: "nearest" });
    }
  }, [activeIndex, slashState]);

  // -------------------------------------------------------------------------
  // Table Structural Actions
  // -------------------------------------------------------------------------

  const handleTableAddRow = useCallback(
    (ctx: TableContext, withDemo = true) => {
      const allLines = ctx.lines.map((l) => l.text);
      const insertAfter = Math.max(ctx.curLine, ctx.startLine + 1);
      const demoCells = withDemo
        ? Array.from({ length: ctx.colCount }, (_, idx) => t("editor.cmdTableCell", { n: idx + 1 }))
        : Array(ctx.colCount).fill("");
      const newRow = `| ${demoCells.join(" | ")} |`;
      allLines.splice(insertAfter + 1, 0, newRow);

      const nextText = allLines.join("\n");
      const nextMetas = splitLinesWithOffsets(nextText);
      const newRowMeta = nextMetas[insertAfter + 1];
      const cellStart = newRowMeta.start + cellCaretPositionInRow(newRowMeta.text, 0);
      setBlockMenu(null);
      applyEditAndCaret(
        nextText,
        cellStart,
        withDemo ? cellStart + demoCells[0].length : cellStart,
      );
    },
    [applyEditAndCaret, t],
  );

  const handleTableAddColumn = useCallback(
    (ctx: TableContext) => {
      const allLines = ctx.lines.map((l) => l.text);
      const newColNum = ctx.colCount + 1;
      const colHeader = t("editor.cmdTableCol", { n: newColNum });
      for (let i = ctx.startLine; i <= ctx.endLine; i++) {
        const cells = parseTableCells(allLines[i]);
        while (cells.length < ctx.colCount) cells.push("");
        if (i === ctx.startLine) {
          cells.push(colHeader);
        } else if (i === ctx.startLine + 1) {
          cells.push("---");
        } else {
          cells.push(t("editor.cmdTableCell", { n: newColNum }));
        }
        allLines[i] = formatTableRow(cells);
      }

      const nextText = allLines.join("\n");
      const nextMetas = splitLinesWithOffsets(nextText);
      const headerMeta = nextMetas[ctx.startLine];
      const cellStart = headerMeta.start + cellCaretPositionInRow(headerMeta.text, ctx.colCount);
      setBlockMenu(null);
      applyEditAndCaret(nextText, cellStart, cellStart + colHeader.length);
    },
    [applyEditAndCaret, t],
  );

  const handleTableDeleteRow = useCallback(
    (ctx: TableContext) => {
      const allLines = ctx.lines.map((l) => l.text);
      const dataRowCount = ctx.endLine - (ctx.startLine + 1);
      if (ctx.curLine <= ctx.startLine + 1) return;

      setBlockMenu(null);
      if (dataRowCount <= 1) {
        allLines[ctx.curLine] = `| ${Array(ctx.colCount).fill("").join(" | ")} |`;
        const nextText = allLines.join("\n");
        const nextMetas = splitLinesWithOffsets(nextText);
        const rowMeta = nextMetas[ctx.curLine];
        applyEditAndCaret(nextText, rowMeta.start + cellCaretPositionInRow(rowMeta.text, 0));
        return;
      }

      allLines.splice(ctx.curLine, 1);
      const nextText = allLines.join("\n");
      const nextMetas = splitLinesWithOffsets(nextText);
      const focusIdx = Math.min(ctx.curLine, nextMetas.length - 1);
      applyEditAndCaret(nextText, nextMetas[focusIdx].start + 2);
    },
    [applyEditAndCaret],
  );

  const handleTableDeleteColumn = useCallback(
    (ctx: TableContext) => {
      if (ctx.colCount <= 1) return;
      const allLines = ctx.lines.map((l) => l.text);
      const targetCol = ctx.curCol;
      for (let i = ctx.startLine; i <= ctx.endLine; i++) {
        const cells = parseTableCells(allLines[i]);
        if (targetCol < cells.length) {
          cells.splice(targetCol, 1);
        }
        allLines[i] = formatTableRow(cells);
      }
      const nextText = allLines.join("\n");
      const nextMetas = splitLinesWithOffsets(nextText);
      const curMeta = nextMetas[ctx.curLine];
      const nextCol = Math.max(0, targetCol - 1);
      setBlockMenu(null);
      applyEditAndCaret(nextText, curMeta.start + cellCaretPositionInRow(curMeta.text, nextCol));
    },
    [applyEditAndCaret],
  );

  // -------------------------------------------------------------------------
  // Todo / Unordered List / Ordered List Quick Actions
  // -------------------------------------------------------------------------

  const handleAddListItemBelow = useCallback(
    (lineIdx: number, kind: "todo" | "ul" | "ol") => {
      const line = lines[lineIdx];
      if (!line) return;
      const indent = (line.text.match(/^(\s*)/) || ["", ""])[1];
      let countInBlock = 1;
      let scan = lineIdx;
      while (scan > 0) {
        const prev = lines[scan - 1].text;
        const same =
          (kind === "todo" && isTodoLine(prev)) ||
          (kind === "ul" && isUlLine(prev)) ||
          (kind === "ol" && isOlLine(prev));
        if (!same) break;
        countInBlock++;
        scan--;
      }
      const nextIndex = countInBlock + 1;
      let prefix = `\n${indent}- `;
      let demoLabel = t("editor.nextListItem", { n: nextIndex });
      if (kind === "todo") {
        prefix = `\n${indent}- [ ] `;
        demoLabel = t("editor.nextTodoItem", { n: nextIndex });
      } else if (kind === "ol") {
        const m = line.text.match(/^\s*(\d+)\.\s+/);
        const nextNum = m ? Number(m[1]) + 1 : nextIndex;
        prefix = `\n${indent}${nextNum}. `;
        demoLabel = t("editor.nextOrderedItem", { n: nextNum });
      }
      const insertText = prefix + demoLabel;
      const nextText = renumberAfterInsertion(
        value.slice(0, line.end) + insertText + value.slice(line.end),
        lineIdx + 1,
      );
      setBlockMenu(null);
      const selStart = line.end + prefix.length;
      applyEditAndCaret(nextText, selStart, selStart + demoLabel.length);
    },
    [lines, value, applyEditAndCaret, t],
  );

  const handleToggleTodoAtLine = useCallback(
    (lineIdx: number) => {
      const line = lines[lineIdx];
      if (!line) return;
      const replacedLine = line.text.replace(
        /^(\s*-\s+\[)([ xX])(\])/,
        (_, p1: string, st: string, p3: string) =>
          `${p1}${st.toLowerCase() === "x" ? " " : "x"}${p3}`,
      );
      const nextText = value.slice(0, line.start) + replacedLine + value.slice(line.end);
      setBlockMenu(null);
      applyEditAndCaret(nextText, line.end);
    },
    [lines, value, applyEditAndCaret],
  );

  const handleIndentLine = useCallback(
    (lineIdx: number, direction: "in" | "out") => {
      const line = lines[lineIdx];
      if (!line) return;
      setBlockMenu(null);
      if (direction === "in") {
        const nextText = value.slice(0, line.start) + "  " + value.slice(line.start);
        applyEditAndCaret(nextText, line.end + 2);
      } else if (line.text.startsWith("  ")) {
        const nextText = value.slice(0, line.start) + value.slice(line.start + 2);
        applyEditAndCaret(nextText, Math.max(line.start, line.end - 2));
      }
    },
    [lines, value, applyEditAndCaret],
  );

  const handleConvertListToTodo = useCallback(
    (lineIdx: number) => {
      const line = lines[lineIdx];
      if (!line) return;
      const replaced = line.text.replace(/^(\s*)(?:[-*]|\d+\.)\s+/, "$1- [ ] ");
      const nextText = value.slice(0, line.start) + replaced + value.slice(line.end);
      setBlockMenu(null);
      applyEditAndCaret(nextText, line.start + replaced.length);
    },
    [lines, value, applyEditAndCaret],
  );

  // -------------------------------------------------------------------------
  // Slash Command Insertion & Smart Keyboard Handling
  // -------------------------------------------------------------------------

  const applyCommand = useCallback(
    (cmd: SlashCommand) => {
      const ta = textareaRef.current;
      if (!ta || !slashState) return;

      const endIdx = ta.selectionStart ?? slashState.startIndex + 1 + slashState.query.length;
      const { text, selectionStart, selectionEnd } = cmd.build();
      const nextVal = value.slice(0, slashState.startIndex) + text + value.slice(endIdx);
      const startPos = slashState.startIndex + selectionStart;
      const endPos = slashState.startIndex + (selectionEnd ?? selectionStart);

      setSlashState(null);
      applyEditAndCaret(nextVal, startPos, endPos);
    },
    [slashState, value, applyEditAndCaret],
  );

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    const ta = e.currentTarget;
    const selStart = ta.selectionStart;
    const selEnd = ta.selectionEnd;

    if (blockMenu && e.key === "Escape") {
      e.preventDefault();
      setBlockMenu(null);
      return;
    }

    if (slashState) {
      if (e.key === "Escape") {
        e.preventDefault();
        setSlashState(null);
        return;
      }
      if (filteredCommands.length > 0) {
        if (e.key === "ArrowDown") {
          e.preventDefault();
          setActiveIndex((prev) => (prev + 1) % filteredCommands.length);
          return;
        }
        if (e.key === "ArrowUp") {
          e.preventDefault();
          setActiveIndex((prev) => (prev - 1 + filteredCommands.length) % filteredCommands.length);
          return;
        }
        if (e.key === "Enter" || e.key === "Tab") {
          e.preventDefault();
          const chosen = filteredCommands[activeIndex] || filteredCommands[0];
          if (chosen) applyCommand(chosen);
          return;
        }
      }
    }

    if (selStart !== selEnd) return;

    const liveLines = splitLinesWithOffsets(value);
    const curLine = liveLines.find((l) => selStart >= l.start && selStart <= l.end);
    if (!curLine) return;

    const liveTable = detectTableAtLine(liveLines, curLine.index, selStart);
    if (liveTable) {
      if (e.key === "Tab") {
        e.preventDefault();
        if (!e.shiftKey) {
          if (liveTable.curCol + 1 < liveTable.colCount) {
            const curMeta = liveTable.lines[liveTable.curLine];
            const nextPos = curMeta.start + cellCaretPositionInRow(curMeta.text, liveTable.curCol + 1);
            applyEditAndCaret(value, nextPos);
            return;
          }
          let nextRow = liveTable.curLine + 1;
          if (nextRow === liveTable.startLine + 1) nextRow++;
          if (nextRow <= liveTable.endLine) {
            const nextMeta = liveTable.lines[nextRow];
            applyEditAndCaret(value, nextMeta.start + cellCaretPositionInRow(nextMeta.text, 0));
            return;
          }
          handleTableAddRow(liveTable);
          return;
        } else {
          if (liveTable.curCol > 0) {
            const curMeta = liveTable.lines[liveTable.curLine];
            const prevPos = curMeta.start + cellCaretPositionInRow(curMeta.text, liveTable.curCol - 1);
            applyEditAndCaret(value, prevPos);
            return;
          }
          let prevRow = liveTable.curLine - 1;
          if (prevRow === liveTable.startLine + 1) prevRow--;
          if (prevRow >= liveTable.startLine) {
            const prevMeta = liveTable.lines[prevRow];
            applyEditAndCaret(
              value,
              prevMeta.start + cellCaretPositionInRow(prevMeta.text, liveTable.colCount - 1),
            );
            return;
          }
        }
      }

      if (e.key === "Enter" && !e.shiftKey && !e.metaKey && !e.ctrlKey) {
        const curMeta = liveTable.lines[liveTable.curLine];
        const cells = parseTableCells(curMeta.text);
        const isEmptyDataRow =
          liveTable.curLine > liveTable.startLine + 1 && cells.every((c) => c === "");

        if (isEmptyDataRow) {
          e.preventDefault();
          const allLines = liveTable.lines.map((l) => l.text);
          allLines[liveTable.curLine] = "";
          const nextText = allLines.join("\n");
          const nextMetas = splitLinesWithOffsets(nextText);
          applyEditAndCaret(nextText, nextMetas[liveTable.curLine].start);
          return;
        }

        e.preventDefault();
        handleTableAddRow(liveTable);
        return;
      }
    }

    if (e.key === "Tab") {
      const listLike = /^(\s*)(-\s+\[[ xX]\]\s+|[-*+]\s+|\d+\.\s+)/.test(curLine.text);
      if (listLike) {
        e.preventDefault();
        if (!e.shiftKey) {
          const nextText = value.slice(0, curLine.start) + "  " + value.slice(curLine.start);
          applyEditAndCaret(nextText, selStart + 2);
        } else if (curLine.text.startsWith("  ")) {
          const nextText = value.slice(0, curLine.start) + value.slice(curLine.start + 2);
          applyEditAndCaret(nextText, Math.max(curLine.start, selStart - 2));
        }
        return;
      }
    }

    if (e.key === "Enter" && !e.shiftKey && !e.metaKey && !e.ctrlKey) {
      const beforeCaret = curLine.text.slice(0, selStart - curLine.start);
      const afterCaret = curLine.text.slice(selStart - curLine.start);

      const todoMatch = beforeCaret.match(/^(\s*-\s+\[[ xX]\]\s+)(.*)$/);
      if (todoMatch) {
        e.preventDefault();
        const indent = (beforeCaret.match(/^(\s*)/) || ["", ""])[1];
        if (!todoMatch[2].trim() && !afterCaret.trim()) {
          const nextText = value.slice(0, curLine.start) + value.slice(curLine.end);
          applyEditAndCaret(nextText, curLine.start);
        } else {
          const prefix = `\n${indent}- [ ] `;
          const nextText = value.slice(0, selStart) + prefix + value.slice(selStart);
          applyEditAndCaret(nextText, selStart + prefix.length);
        }
        return;
      }

      const ulMatch = beforeCaret.match(/^(\s*[-*]\s+)(.*)$/);
      if (ulMatch) {
        e.preventDefault();
        if (!ulMatch[2].trim() && !afterCaret.trim()) {
          const nextText = value.slice(0, curLine.start) + value.slice(curLine.end);
          applyEditAndCaret(nextText, curLine.start);
        } else {
          const prefix = `\n${ulMatch[1]}`;
          const nextText = value.slice(0, selStart) + prefix + value.slice(selStart);
          applyEditAndCaret(nextText, selStart + prefix.length);
        }
        return;
      }

      const olMatch = beforeCaret.match(/^(\s*)(\d+)(\.\s+)(.*)$/);
      if (olMatch) {
        e.preventDefault();
        if (!olMatch[4].trim() && !afterCaret.trim()) {
          const nextText = value.slice(0, curLine.start) + value.slice(curLine.end);
          applyEditAndCaret(nextText, curLine.start);
        } else {
          const nextNum = Number(olMatch[2]) + 1;
          const prefix = `\n${olMatch[1]}${nextNum}${olMatch[3]}`;
          const nextText = renumberAfterInsertion(
            value.slice(0, selStart) + prefix + value.slice(selStart),
            curLine.index + 1,
          );
          applyEditAndCaret(nextText, selStart + prefix.length);
        }
        return;
      }

      const quoteMatch = beforeCaret.match(/^(\s*>\s+)(.*)$/);
      if (quoteMatch) {
        e.preventDefault();
        if (!quoteMatch[2].trim() && !afterCaret.trim()) {
          const nextText = value.slice(0, curLine.start) + value.slice(curLine.end);
          applyEditAndCaret(nextText, curLine.start);
        } else {
          const prefix = `\n${quoteMatch[1]}`;
          const nextText = value.slice(0, selStart) + prefix + value.slice(selStart);
          applyEditAndCaret(nextText, selStart + prefix.length);
        }
      }
    }
  };

  // Register imperative scroll-to-line handler for Preview -> Editor sync
  useEffect(() => {
    if (!scrollToLineRef) return;
    scrollToLineRef.current = ({ line, ratio, atTop, atBottom }: EditorScrollSyncPayload) => {
      const ta = textareaRef.current;
      if (!ta) return;
      const maxScroll = Math.max(0, ta.scrollHeight - ta.clientHeight);
      let targetTop = 0;

      if (atTop || maxScroll <= 0) {
        targetTop = 0;
      } else if (atBottom) {
        targetTop = maxScroll;
      } else if (lineLayout.tops.length > 0) {
        const clampedLine = Math.max(1, Math.min(line, lineLayout.tops.length));
        const baseIdx = Math.floor(clampedLine) - 1;
        const frac = clampedLine - Math.floor(clampedLine);
        const topPadding = lineLayout.tops[0] ?? 0;
        const baseTop = (lineLayout.tops[baseIdx] ?? topPadding) - topPadding;
        const baseHeight = lineLayout.heights[baseIdx] ?? 28;
        targetTop = Math.max(0, Math.min(maxScroll, baseTop + frac * baseHeight));
      } else {
        targetTop = ratio * maxScroll;
      }

      if (Math.abs(ta.scrollTop - targetTop) < 1) return;
      ignoreNextScrollSyncRef.current = true;
      ta.scrollTop = targetTop;
      setScrollTop(targetTop);
      if (gutterRef.current) {
        gutterRef.current.scrollTop = targetTop;
      }
      requestAnimationFrame(() => {
        ignoreNextScrollSyncRef.current = false;
      });
    };
    return () => {
      scrollToLineRef.current = null;
    };
  }, [scrollToLineRef, lineLayout]);

  const handleTextareaScroll = () => {
    const ta = textareaRef.current;
    if (!ta) return;
    const curTop = ta.scrollTop;
    setScrollTop(curTop);
    if (gutterRef.current) {
      gutterRef.current.scrollTop = curTop;
    }
    if (slashState) setSlashState(null);
    if (blockMenu) setBlockMenu(null);

    if (ignoreNextScrollSyncRef.current || !onScrollSync) return;

    const maxScroll = Math.max(0, ta.scrollHeight - ta.clientHeight);
    const atTop = curTop <= 1;
    const atBottom = maxScroll > 0 && curTop >= maxScroll - 2;
    const ratio = maxScroll > 0 ? curTop / maxScroll : 0;

    let fractionalLine = 1;
    if (lineLayout.tops.length > 0) {
      const topPadding = lineLayout.tops[0] ?? 0;
      const targetY = curTop + topPadding;
      let idx = 0;
      for (let i = 0; i < lineLayout.tops.length; i++) {
        if (lineLayout.tops[i] <= targetY) {
          idx = i;
        } else {
          break;
        }
      }
      const lineTop = lineLayout.tops[idx] ?? topPadding;
      const lineH = lineLayout.heights[idx] ?? 28;
      const frac = Math.max(0, Math.min(1, (targetY - lineTop) / lineH));
      fractionalLine = idx + 1 + frac;
    }

    onScrollSync({ line: fractionalLine, ratio, atTop, atBottom });
  };

  const handlers = useStableHandlers({
    selectLine: (lineIndex: number) => {
      const line = lines[lineIndex];
      if (line) applyEditAndCaret(value, line.start);
    },
    toggleBlockMenu: (kind: BlockKind, lineIndex: number, top: number) => {
      if (blockMenu?.lineIndex === lineIndex) {
        setBlockMenu(null);
        return;
      }
      const maxTop = Math.max(8, (textPaneRef.current?.clientHeight ?? 9999) - 200);
      setSlashState(null);
      setBlockMenu({ lineIndex, kind, top: Math.min(Math.max(8, top), maxTop) });
    },
  });

  const handleInput = (e: ChangeEvent<HTMLTextAreaElement>) => {
    // The input event of our own renumbering below.
    if (renumberingRef.current) return;
    const ta = e.currentTarget;
    const { inputType = "", isComposing } = e.nativeEvent as InputEvent;
    const caret = ta.selectionStart;
    let next = ta.value;
    const deleted =
      inputType.startsWith("delete") && inputType !== "deleteByDrag" && !isComposing;
    if (deleted) {
      const renumbered = renumberAfterDeletion(value, next, caret, clearedItemRef.current);
      clearedItemRef.current = trackClearedItem(value, next, caret, clearedItemRef.current);
      if (renumbered !== next) {
        renumberingRef.current = true;
        replaceKeepingUndo(ta, renumbered, caret);
        renumberingRef.current = false;
        next = renumbered;
      }
    }
    onChange(next);
    updateSlashDetection(next, caret);
  };

  const blockMenuTable = useMemo(() => {
    if (!blockMenu || blockMenu.kind !== "table") return null;
    return detectTableAtLine(lines, blockMenu.lineIndex, caretPos);
  }, [blockMenu, lines, caretPos]);

  const blockMenuTodoChecked = useMemo(() => {
    if (!blockMenu || blockMenu.kind !== "todo") return false;
    const l = lines[blockMenu.lineIndex];
    return l ? /^\s*-\s+\[[xX]\]/.test(l.text) : false;
  }, [blockMenu, lines]);

  return (
    <div className={`flex h-full overflow-hidden ${className}`}>
      {/* Pure Slim Line-Number Gutter (Line Numbers Only) */}
      <div
        ref={gutterRef}
        aria-hidden="true"
        className="w-9 shrink-0 overflow-hidden border-r border-border/50 bg-secondary/40 pt-5 pr-2 pb-[calc(env(safe-area-inset-bottom)+24px)] text-right font-mono text-[11.5px] leading-7 select-none sm:w-10 sm:pt-6 sm:pr-2.5 md:pb-6"
      >
        <LineNumbers
          heights={lineLayout.heights}
          activeLine={activeLineIndex}
          onSelect={handlers.selectLine}
        />
      </div>

      {/* Textarea Area + Floating Action Logos Directly Left of Actionable Text */}
      <div ref={textPaneRef} className="relative min-w-0 flex-1 overflow-hidden">
        {/* Floating Mini Logos ONLY on Actionable Blocks (Table / Todo / UL / OL) */}
        {actionableAnchors.map((anchor) => {
          const rawTop = lineLayout.tops[anchor.lineIndex];
          if (rawTop === undefined) return null;
          const visualTop = rawTop - scrollTop + 4;
          if (visualTop < -24 || visualTop > paneHeight) return null;

          return (
            <BlockAnchor
              key={anchor.key}
              kind={anchor.kind}
              lineIndex={anchor.lineIndex}
              top={visualTop}
              isOpen={blockMenu?.lineIndex === anchor.lineIndex}
              isActive={anchor.isActiveBlock}
              onToggle={handlers.toggleBlockMenu}
            />
          );
        })}

        {/* Contextual Action Popover Next to the Floating Logo */}
        <AnimatePresence>
          {blockMenu && (
            <motion.div
              ref={blockMenuRef}
              initial={{ opacity: 0, scale: 0.95, y: -4 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.95, y: -4 }}
              transition={FAST_EASE}
              onMouseDown={(e) => e.preventDefault()}
              style={{ top: `${blockMenu.top}px` }}
              className="glass-popover absolute left-9 z-40 w-48 overflow-hidden rounded-2xl p-1.5 sm:left-10"
            >
            {blockMenu.kind === "table" && blockMenuTable ? (
              <div className="space-y-0.5 text-xs">
                <div className="flex items-center justify-between px-2.5 py-1 text-[10.5px] font-medium text-muted-foreground">
                  <span>{t("editor.tableMenuTitle")}</span>
                  <span className="font-mono tabular-nums">
                    {blockMenuTable.rowCount}×{blockMenuTable.colCount}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => handleTableAddRow(blockMenuTable)}
                  className="flex w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-left hover:bg-accent hover:text-accent-foreground"
                >
                  <Rows3 className="size-3.5 text-primary" />
                  <span>{t("editor.tableAddRow")}</span>
                </button>
                <button
                  type="button"
                  onClick={() => handleTableAddColumn(blockMenuTable)}
                  className="flex w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-left hover:bg-accent hover:text-accent-foreground"
                >
                  <Columns3 className="size-3.5 text-primary" />
                  <span>{t("editor.tableAddCol")}</span>
                </button>
                {blockMenuTable.curLine > blockMenuTable.startLine + 1 && (
                  <button
                    type="button"
                    onClick={() => handleTableDeleteRow(blockMenuTable)}
                    className="flex w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-left text-destructive hover:bg-destructive/10"
                  >
                    <Trash2 className="size-3.5" />
                    <span>{t("editor.tableDeleteRow")}</span>
                  </button>
                )}
                {blockMenuTable.colCount > 1 && (
                  <button
                    type="button"
                    onClick={() => handleTableDeleteColumn(blockMenuTable)}
                    className="flex w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-left text-destructive hover:bg-destructive/10"
                  >
                    <Trash2 className="size-3.5" />
                    <span>{t("editor.tableDeleteCol")}</span>
                  </button>
                )}
              </div>
            ) : (
              <div className="space-y-0.5 text-xs">
                <div className="px-2.5 py-1 text-[10.5px] font-medium text-muted-foreground">
                  {blockMenu.kind === "todo"
                    ? t("editor.todoMenuTitle")
                    : blockMenu.kind === "ol"
                      ? t("editor.olMenuTitle")
                      : t("editor.ulMenuTitle")}
                </div>
                <button
                  type="button"
                  onClick={() =>
                    handleAddListItemBelow(
                      blockMenu.lineIndex,
                      blockMenu.kind as "todo" | "ul" | "ol",
                    )
                  }
                  className="flex w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-left hover:bg-accent hover:text-accent-foreground"
                >
                  <Plus className="size-3.5 text-primary" />
                  <span>{t("editor.listAddNext")}</span>
                </button>
                {blockMenu.kind === "todo" ? (
                  <button
                    type="button"
                    onClick={() => handleToggleTodoAtLine(blockMenu.lineIndex)}
                    className="flex w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-left hover:bg-muted/70"
                  >
                    <CheckSquare className="size-3.5 text-primary" />
                    <span>
                      {blockMenuTodoChecked
                        ? t("editor.todoMarkIncomplete")
                        : t("editor.todoMarkComplete")}
                    </span>
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => handleConvertListToTodo(blockMenu.lineIndex)}
                    className="flex w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-left hover:bg-muted/70"
                  >
                    <CheckSquare className="size-3.5 text-primary" />
                    <span>{t("editor.convertToTodo")}</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => handleIndentLine(blockMenu.lineIndex, "in")}
                  className="flex w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-left hover:bg-muted/70"
                >
                  <IndentIncrease className="size-3.5 text-muted-foreground" />
                  <span>{t("editor.indentIncrease")}</span>
                </button>
                {lines[blockMenu.lineIndex]?.text.startsWith("  ") && (
                  <button
                    type="button"
                    onClick={() => handleIndentLine(blockMenu.lineIndex, "out")}
                    className="flex w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-left hover:bg-muted/70"
                  >
                    <IndentDecrease className="size-3.5 text-muted-foreground" />
                    <span>{t("editor.indentDecrease")}</span>
                  </button>
                )}
              </div>
            )}
            </motion.div>
          )}
        </AnimatePresence>

        {/* Markdown Textarea (left padding leaves clean room for the floating mini icon) */}
        <textarea
          ref={setInput}
          value={value}
          onPaste={(event) => {
            if (!onFiles || !event.clipboardData.files.length) return;
            event.preventDefault();
            onFiles(event.clipboardData.files);
          }}
          onDragOver={(event) => {
            if (!event.dataTransfer.types.includes("Files")) return;
            event.preventDefault();
            event.dataTransfer.dropEffect = onFiles ? "copy" : "none";
            if (onFiles) setDraggingFiles(true);
          }}
          onDragLeave={() => setDraggingFiles(false)}
          onDrop={(event) => {
            setDraggingFiles(false);
            if (!event.dataTransfer.files.length) return;
            event.preventDefault();
            onFiles?.(event.dataTransfer.files);
          }}
          onChange={handleInput}
          onKeyDown={handleKeyDown}
          onKeyUp={(e) => setCaretPos(e.currentTarget.selectionStart)}
          onClick={(e) => {
            const ta = e.currentTarget;
            setBlockMenu(null);
            updateSlashDetection(ta.value, ta.selectionStart);
          }}
          onScroll={handleTextareaScroll}
          placeholder={effectivePlaceholder}
          className="h-full w-full resize-none bg-transparent pt-5 pr-4 pb-[calc(env(safe-area-inset-bottom)+24px)] pl-9 font-mono text-[14px] leading-7 break-words outline-none sm:pt-6 sm:pr-6 sm:pl-10 md:pb-6"
        />

        {draggingFiles && (
          <div className="pointer-events-none absolute inset-3 z-20 grid place-items-center rounded-2xl border-2 border-dashed border-primary/50 bg-card/75 backdrop-blur-sm">
            <div className="flex flex-col items-center gap-2 px-3 text-center text-sm font-medium text-primary">
              <UploadCloud className="size-7" />
              {t("files.dropIntoEditor")}
            </div>
          </div>
        )}

        {/* Floating Slash Command Popover */}
        <AnimatePresence>
          {slashState && (
            <motion.div
              ref={slashMenuRef}
              initial={{ opacity: 0, scale: 0.96, y: -5 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.96, y: -5 }}
              transition={FAST_EASE}
              style={{ top: `${slashState.top}px`, left: `${slashState.left}px` }}
              className="glass-popover absolute z-40 w-66 overflow-hidden rounded-2xl"
            >
            <div className="flex items-center justify-between border-b border-border/60 px-3 py-1.5 text-[11px] text-muted-foreground">
              <span>{t("editor.slashHeader")}</span>
              <span className="font-mono text-[10px]">↑↓ · Enter</span>
            </div>

            <div className="max-h-64 overflow-y-auto p-1.5">
              {filteredCommands.length === 0 ? (
                <div className="px-3 py-5 text-center text-xs text-muted-foreground">
                  {t("editor.slashEmpty", { query: slashState.query })}
                </div>
              ) : (
                filteredCommands.map((cmd, idx) => {
                  const Icon = cmd.icon;
                  const active = idx === activeIndex;
                  return (
                    <button
                      key={cmd.id}
                      type="button"
                      data-slash-idx={idx}
                      onMouseDown={(e) => e.preventDefault()}
                      onMouseEnter={() => setActiveIndex(idx)}
                      onClick={() => applyCommand(cmd)}
                      className={`flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left transition-colors ${
                        active
                          ? "bg-accent text-accent-foreground"
                          : "text-foreground hover:bg-muted/60"
                      }`}
                    >
                      <span
                        className={`flex size-7 shrink-0 items-center justify-center rounded-lg border ${
                          active
                            ? "border-primary/30 bg-card text-primary"
                            : "border-border/70 bg-secondary text-muted-foreground"
                        }`}
                      >
                        <Icon className="size-3.5" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-xs font-medium">{cmd.label}</div>
                        <div className="truncate text-[10.5px] text-muted-foreground">{cmd.desc}</div>
                      </div>
                      {cmd.shortcut && (
                        <code className="shrink-0 rounded bg-muted/80 px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                          {cmd.shortcut}
                        </code>
                      )}
                    </button>
                  );
                })
              )}
            </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}
