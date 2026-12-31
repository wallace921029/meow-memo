export interface WikiAutocompleteMatch {
  query: string;
  startIndex: number;
  endIndex: number;
}

/** Detect an open `[[query` token immediately preceding the caret. */
export function detectWikilinkQuery(text: string, caret: number): WikiAutocompleteMatch | null {
  const before = text.slice(0, caret);
  const openIdx = before.lastIndexOf("[[");
  if (openIdx === -1) return null;
  const inside = before.slice(openIdx + 2);
  if (inside.includes("]]") || inside.includes("\n") || inside.length > 80) return null;
  return { query: inside, startIndex: openIdx, endIndex: caret };
}
