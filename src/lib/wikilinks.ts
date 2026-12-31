import { defaultUrlTransform } from "react-markdown";

export const WIKI_NOTE_SCHEME = "meow-wiki-note:";
export const WIKI_KB_SCHEME = "meow-wiki-kb:";

/** For `ReactMarkdown`, which otherwise empties addresses with a scheme it does not know. */
export function wikilinkUrlTransform(url: string): string {
  return url.startsWith(WIKI_NOTE_SCHEME) || url.startsWith(WIKI_KB_SCHEME)
    ? url
    : defaultUrlTransform(url);
}

const FENCED_OR_INLINE_CODE = /(```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]+`)/g;
const WIKILINK_PATTERN = /\[\[([^[\]\n]{1,260})\]\]/g;

/**
 * Convert `[[Note]]`, `[[Note|Alias]]`, `[[kb:id|Title]]`, `[[kb:Title]]` into
 * standard Markdown links while leaving fenced & inline code blocks untouched.
 */
export function preprocessWikilinks(markdown: string): string {
  if (!markdown || !markdown.includes("[[")) return markdown;
  const segments = markdown.split(FENCED_OR_INLINE_CODE);
  return segments
    .map((segment, index) => {
      // Odd indexes are captured code blocks/spans
      if (index % 2 === 1) return segment;
      return segment.replace(WIKILINK_PATTERN, (_full, inner: string) => {
        const trimmed = inner.trim();
        if (!trimmed) return _full;
        let ref = trimmed;
        let alias = "";
        const pipeIdx = trimmed.indexOf("|");
        if (pipeIdx !== -1) {
          ref = trimmed.slice(0, pipeIdx).trim();
          alias = trimmed.slice(pipeIdx + 1).trim();
        }
        if (!ref) return _full;
        const lower = ref.toLowerCase();
        if (lower.startsWith("kb:")) {
          const kbRef = ref.slice(3).trim();
          if (!kbRef) return _full;
          const label = alias || kbRef;
          return `[${escapeBracket(label)}](${WIKI_KB_SCHEME}${encodeURIComponent(kbRef)})`;
        }
        const noteRef = lower.startsWith("note:") ? ref.slice(5).trim() : ref.split("#")[0].trim();
        if (!noteRef) return _full;
        const label = alias || noteRef;
        return `[${escapeBracket(label)}](${WIKI_NOTE_SCHEME}${encodeURIComponent(noteRef)})`;
      });
    })
    .join("");
}

function escapeBracket(text: string): string {
  return text.replace(/([[\]])/g, "\\$1");
}

export interface DiffLine {
  type: "same" | "added" | "removed";
  text: string;
}

/** Lightweight LCS line diff for Note Revision preview. */
export function computeLineDiff(oldText: string, newText: string): DiffLine[] {
  const a = oldText.split("\n");
  const b = newText.split("\n");
  // Fall back to simple summary diff if extremely large
  if (a.length * b.length > 200_000) {
    return [
      ...a.slice(0, 80).map((text) => ({ type: "removed" as const, text })),
      ...b.slice(0, 80).map((text) => ({ type: "added" as const, text })),
    ];
  }
  const m = a.length;
  const n = b.length;
  const dp: Uint16Array[] = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
  for (let i = m - 1; i >= 0; i--) {
    for (let j = n - 1; j >= 0; j--) {
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const out: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (a[i] === b[j]) {
      out.push({ type: "same", text: a[i] });
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      out.push({ type: "removed", text: a[i] });
      i++;
    } else {
      out.push({ type: "added", text: b[j] });
      j++;
    }
  }
  while (i < m) out.push({ type: "removed", text: a[i++] });
  while (j < n) out.push({ type: "added", text: b[j++] });
  return out;
}
