import { useCallback, useRef } from "react";
import { useLocation } from "react-router";
import { EmbeddingSection } from "@/components/settings/embedding-section";
import { LlmSection } from "@/components/settings/llm-section";

export default function AiSettingsPage() {
  const { hash } = useLocation();
  const waiting = useRef(2);

  // Links to a section only find their place once everything above has its height.
  const handleLoaded = useCallback(() => {
    waiting.current -= 1;
    if (waiting.current !== 0 || !hash) return;
    requestAnimationFrame(() => document.getElementById(hash.slice(1))?.scrollIntoView());
  }, [hash]);

  return (
    <div className="space-y-8">
      <LlmSection onLoaded={handleLoaded} />
      <EmbeddingSection onLoaded={handleLoaded} />
    </div>
  );
}
