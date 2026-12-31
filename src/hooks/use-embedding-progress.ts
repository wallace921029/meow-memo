import { useEffect, useMemo, useRef } from "react";
import { api } from "@/lib/api";
import type { EmbeddingItemStatus, EmbeddingProgress } from "@/types/api";

const FIRST_CHECK_MS = 1200;
const CHECK_MS = 2000;
/** The most the server accepts in one request. */
const MAX_IDS = 500;

interface Item {
  id: string;
  updated_at: string;
  embedding_status?: EmbeddingItemStatus;
}

/**
 * Vectors are computed after a save was answered. Calls `onIndexed` once those of pending items
 * are there, and stops asking when none of them is queued on the server anymore.
 */
export function useEmbeddingProgress(
  kind: "note" | "memory",
  items: ReadonlyArray<Item | null | undefined>,
  onIndexed: (ids: ReadonlySet<string>) => void,
): void {
  const callback = useRef(onIndexed);
  useEffect(() => {
    callback.current = onIndexed;
  });

  // Saving an item again changes the key, which starts over.
  const key = useMemo(() => {
    const pending = new Set<string>();
    for (const item of items) {
      if (item?.embedding_status === "pending") pending.add(`${item.id} ${item.updated_at}`);
    }
    return [...pending].slice(0, MAX_IDS).join("\n");
  }, [items]);

  useEffect(() => {
    if (!key) return;
    const ids = [...new Set(key.split("\n").map((entry) => entry.split(" ")[0]))];
    const controller = new AbortController();
    let timer = 0;
    const check = async () => {
      try {
        const { data } = await api.post<EmbeddingProgress>(
          "/settings/embedding/progress",
          { kind, ids },
          { signal: controller.signal },
        );
        if (controller.signal.aborted) return;
        if (data.queued_ids.length > 0) timer = window.setTimeout(() => void check(), CHECK_MS);
        if (data.indexed_ids.length > 0) callback.current(new Set(data.indexed_ids));
      } catch {
        // The badge is only a hint, the next load shows the right one.
      }
    };
    timer = window.setTimeout(() => void check(), FIRST_CHECK_MS);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [key, kind]);
}

/** `items` with the given ones marked as indexed. */
export function markIndexed<T extends Item>(items: T[], ids: ReadonlySet<string>): T[] {
  return items.map((item) =>
    ids.has(item.id) && item.embedding_status === "pending"
      ? { ...item, embedding_status: "indexed" as const }
      : item,
  );
}
