/** Check or uncheck the task on this line of Markdown. `line` counts from 1. */
export function toggleTaskLine(body: string, line: number): string {
  const lines = body.split("\n");
  if (line < 1 || line > lines.length) return body;
  lines[line - 1] = lines[line - 1].replace(
    /^((?:\s*>)*\s*(?:[-*+]|\d+[.)])\s+\[)([ xX])(\])/,
    (_, before: string, state: string, after: string) =>
      `${before}${state.toLowerCase() === "x" ? " " : "x"}${after}`,
  );
  return lines.join("\n");
}
