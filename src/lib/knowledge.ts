import { api } from "@/lib/api";
import type { KnowledgeBase } from "@/types/api";

export const ACCEPTED_KNOWLEDGE_EXTENSIONS = [
  ".pdf",
  ".docx",
  ".md",
  ".markdown",
  ".txt",
] as const;

const LAST_BASE_STORAGE_KEY = "meow_memo_last_knowledge_base_id";

export function isSupportedKnowledgeFile(file: File): boolean {
  const lower = file.name.toLowerCase();
  return ACCEPTED_KNOWLEDGE_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

export function parseKnowledgeTags(value: string): string[] {
  return value
    .split(/[,，、]/)
    .map((tag) => tag.trim())
    .filter(Boolean);
}

export function getLastKnowledgeBaseId(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return localStorage.getItem(LAST_BASE_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setLastKnowledgeBaseId(id: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (id) localStorage.setItem(LAST_BASE_STORAGE_KEY, id);
    else localStorage.removeItem(LAST_BASE_STORAGE_KEY);
  } catch {
    // ignore storage errors
  }
}

export function resolvePreferredBaseId(
  bases: KnowledgeBase[],
  activeBaseId: string | null,
): string | null {
  if (activeBaseId && bases.some((b) => b.id === activeBaseId)) return activeBaseId;
  const last = getLastKnowledgeBaseId();
  if (last && bases.some((b) => b.id === last)) return last;
  return bases[0]?.id ?? null;
}

export async function ensureKnowledgeBase(
  bases: KnowledgeBase[],
  preferredBaseId: string | null,
  defaultName: string,
): Promise<{ base: KnowledgeBase; created: boolean }> {
  const resolved = resolvePreferredBaseId(bases, preferredBaseId);
  if (resolved) {
    const existing = bases.find((b) => b.id === resolved);
    if (existing) return { base: existing, created: false };
  }
  const { data } = await api.post<KnowledgeBase>("/knowledge/bases", {
    name: defaultName,
    description: "",
  });
  setLastKnowledgeBaseId(data.id);
  return { base: data, created: true };
}
