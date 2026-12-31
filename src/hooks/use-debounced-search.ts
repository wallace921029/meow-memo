import { useEffect, useState } from "react";

/** Wait for typing to pause, but clear the active filter immediately. */
export function useDebouncedSearch() {
  const [input, setInput] = useState("");
  const [query, setQuery] = useState("");

  useEffect(() => {
    const trimmed = input.trim();
    if (!trimmed) return;
    const timer = window.setTimeout(() => setQuery(trimmed), 250);
    return () => window.clearTimeout(timer);
  }, [input]);

  function update(value: string) {
    setInput(value);
    if (!value.trim()) setQuery("");
  }

  return [input, update, query] as const;
}
