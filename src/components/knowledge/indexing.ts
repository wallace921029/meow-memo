import type { KnowledgeDocument } from "@/types/api";

export function isProcessing(document: KnowledgeDocument): boolean {
  return ["pending", "parsing", "indexing"].includes(document.status);
}

/** Passages that could have a vector but do not. `semantic`: a model is in use. */
export function missingVectors(document: KnowledgeDocument, semantic: boolean): number {
  if (!semantic || document.status !== "ready") return 0;
  return document.passage_count - document.indexed_count;
}
