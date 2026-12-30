/** Text quoted from a library document, and where it is from. */
export interface ExcerptSource {
  documentId: string;
  title: string;
  passage: number;
  page: number | null;
  tags: string[];
}

const SOURCE_LINE = /\n*^[^\n[]{0,12}\[([^\]\n]+)\]\((\/knowledge\/[\w-]+(?:\?passage=\d+)?)\)\s*$/m;

/** `label` is the text of the link, such as "《Title》第 3 页". */
export function sourceLink(source: ExcerptSource, label: string): string {
  // Brackets would end the link text early.
  const text = label.replace(/\[/g, "（").replace(/\]/g, "）").replace(/\\/g, "");
  return `[${text}](/knowledge/${source.documentId}?passage=${source.passage})`;
}

export function toQuote(text: string): string {
  return text
    .trim()
    .split("\n")
    .map((line) => `> ${line}`.trimEnd())
    .join("\n");
}

/** Take the line that names the source out of a memory, to show it as a link. */
export function splitSource(content: string): {
  text: string;
  source: { label: string; to: string } | null;
} {
  const match = SOURCE_LINE.exec(content);
  if (!match) return { text: content, source: null };
  return {
    text: (content.slice(0, match.index) + content.slice(match.index + match[0].length)).trim(),
    source: { label: match[1], to: match[2] },
  };
}

const plain = (text: string) => text.replace(/[^\p{L}\p{N}]/gu, "");

/** The passage a selection begins in. What is selected lacks the marks of the original text. */
export function findPassage(
  passages: { index: number; text: string }[],
  selected: string,
  from: number,
): number {
  const start = plain(selected).slice(0, 40);
  const following = passages.filter((passage) => passage.index >= from);
  const found = following.find((passage) => plain(passage.text).includes(start));
  return found?.index ?? from;
}
