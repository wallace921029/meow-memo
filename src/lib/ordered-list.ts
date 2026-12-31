/** Keeps the numbers of Markdown ordered lists in sequence while a text is edited. */

interface Line {
  text: string;
  start: number;
  /** Width of the leading whitespace. */
  indent: number;
  /** The number of an ordered item, null for every other line. */
  number: number | null;
  blank: boolean;
  code: boolean;
}

/** An item that lost its marker, though its line is still there. */
export interface ClearedItem {
  /** The text it was found in; it says nothing about any other text. */
  text: string;
  line: number;
  marker: string;
}

const MARKER = /^(\s*)(\d{1,9})\.(?=\s)/;

const indentOf = (text: string) =>
  (text.match(/^\s*/)?.[0] ?? "").replace(/\t/g, "    ").length;

function parseLines(text: string, cleared?: ClearedItem | null): Line[] {
  let start = 0;
  let fence = "";
  return text.split("\n").map((raw, index) => {
    const line = cleared?.line === index ? cleared.marker : raw;
    const mark = line.match(/^\s*(`{3,}|~{3,})/)?.[1][0] ?? "";
    const code = Boolean(fence || mark);
    if (!fence) fence = mark;
    else if (mark === fence) fence = "";
    const item = code ? null : line.match(MARKER);
    const parsed = {
      text: raw,
      start,
      indent: indentOf(line),
      number: item ? Number(item[2]) : null,
      blank: !line.trim(),
      code,
    };
    start += raw.length + 1;
    return parsed;
  });
}

/** The next item of the same list above (-1) or below (1) an item. */
function sibling(lines: Line[], from: number, step: -1 | 1): { line: number; gap: boolean } | null {
  const { indent, number } = lines[from];
  let gap = false;
  for (let i = from + step; i >= 0 && i < lines.length; i += step) {
    const line = lines[i];
    if (line.blank) {
      gap = true;
      continue;
    }
    if (line.indent > indent) continue;
    if (line.indent < indent || line.number === null || number === null) return null;
    // After a blank line, a number that does not go up starts another list.
    if (gap && (line.number - number) * step <= 0) return null;
    return { line: i, gap };
  }
  return null;
}

/** Whether every item has the same number, a usual way to leave the counting to Markdown. */
function isUncounted(lines: Line[], item: number): boolean {
  let count = 1;
  for (const step of [-1, 1] as const) {
    for (let next = sibling(lines, item, step); next; next = sibling(lines, next.line, step)) {
      if (lines[next.line].number !== lines[item].number) return false;
      count += 1;
    }
  }
  return count > 1;
}

function countFrom(lines: Line[], first: number, number: number): void {
  const items = [first];
  for (let next = sibling(lines, first, 1); next; next = sibling(lines, next.line, 1)) {
    items.push(next.line);
  }
  items.forEach((item, i) => {
    lines[item].text = lines[item].text.replace(MARKER, `$1${number + i}.`);
  });
}

const join = (lines: Line[]) => lines.map((line) => line.text).join("\n");

/**
 * `after` with the items below a deletion renumbered. Only text behind the caret changes.
 * Nothing changes unless the deletion took out a line break.
 */
export function renumberAfterDeletion(
  before: string,
  after: string,
  caret: number,
  cleared?: ClearedItem | null,
): string {
  const removed = before.length - after.length;
  if (
    removed <= 0 ||
    before.slice(0, caret) !== after.slice(0, caret) ||
    before.slice(caret + removed) !== after.slice(caret)
  ) {
    return after;
  }
  const removedLines = before.slice(caret, caret + removed).split("\n").length - 1;
  if (removedLines === 0) return after;

  const oldLines = parseLines(before, cleared?.text === before ? cleared : null);
  const lines = parseLines(after);
  const caretLine = after.slice(0, caret).split("\n").length - 1;
  const first = lines[caretLine].start === caret ? caretLine : caretLine + 1;

  /** The number of the item above in the same list, null if this item is right where it was. */
  const numberAbove = (item: number): number | null => {
    const oldItem = item + removedLines;
    let top: number | null = null;
    if (oldLines[oldItem]?.number !== null) {
      for (let up = sibling(oldLines, oldItem, -1); up; up = sibling(oldLines, up.line, -1)) {
        if (oldLines[up.line].start < caret && up.line <= caretLine) {
          return oldLines[up.line].number;
        }
        top = up.line;
      }
    }
    if (top !== null) return (oldLines[top].number ?? 1) - 1;
    const above = sibling(lines, item, -1);
    return above && !above.gap ? lines[above.line].number : null;
  };

  // Each level can go on below the deletion: first the nested items, then their parents.
  let level = Infinity;
  for (let i = first; i < lines.length && level > 0; i++) {
    const line = lines[i];
    if (line.blank || line.indent >= level) continue;
    level = line.indent;
    if (line.number === null || isUncounted(oldLines, i + removedLines)) continue;
    const above = numberAbove(i);
    if (above !== null) countFrom(lines, i, above + 1);
  }
  return join(lines);
}

/** `text` with the items below the new item at `line` moved up by one where its number is taken. */
export function renumberAfterInsertion(text: string, line: number): string {
  const lines = parseLines(text);
  const number = lines[line]?.number ?? null;
  if (number === null) return text;
  // Seen from the item above, so that the taken number still goes up after a blank line.
  lines[line].number = number - 1;
  const below = sibling(lines, line, 1);
  if (!below || lines[below.line].number !== number) return text;
  countFrom(lines, below.line, number + 1);
  return join(lines);
}

/** Remembers an item whose marker is deleted bit by bit, until its line goes as well. */
export function trackClearedItem(
  before: string,
  after: string,
  caret: number,
  cleared: ClearedItem | null,
): ClearedItem | null {
  const line = after.slice(0, caret).split("\n").length - 1;
  const oldLines = before.split("\n");
  const newLines = after.split("\n");
  if (oldLines.length !== newLines.length || MARKER.test(newLines[line])) return null;
  if (cleared?.text === before && cleared.line === line) return { ...cleared, text: after };
  const marker = oldLines[line].match(MARKER);
  return marker ? { text: after, line, marker: `${marker[0]} ` } : null;
}
