import type { KnowledgeDocument } from "@/types/api";

export type KnowledgeIconKind = "pdf" | "docx" | "md" | "txt" | "web" | "text" | "file";

export function detectKnowledgeFileKind(
  filename?: string | null,
  mimeType?: string | null,
): KnowledgeIconKind {
  const lower = (filename ?? "").toLowerCase();
  const mime = (mimeType ?? "").toLowerCase();
  if (lower.endsWith(".pdf") || mime === "application/pdf") return "pdf";
  if (
    lower.endsWith(".docx") ||
    lower.endsWith(".doc") ||
    mime.includes("wordprocessingml") ||
    mime === "application/msword"
  ) {
    return "docx";
  }
  if (lower.endsWith(".md") || lower.endsWith(".markdown") || mime === "text/markdown") {
    return "md";
  }
  if (lower.endsWith(".txt") || mime === "text/plain") return "txt";
  return "file";
}

export function getKnowledgeDocKind(
  document: Pick<KnowledgeDocument, "kind" | "file">,
): KnowledgeIconKind {
  if (document.kind === "web") return "web";
  if (document.kind === "text") return "text";
  return detectKnowledgeFileKind(document.file?.filename, document.file?.mime_type);
}
