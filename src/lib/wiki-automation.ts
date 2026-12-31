import type { TFunction } from "i18next";
import type { AutomationStatus } from "@/types/api";

/** What the background compilation is working on. */
export function describeCompiling(t: TFunction, status: AutomationStatus): string {
  const remaining = status.wiki_queue_pending;
  const title = status.wiki_current_item;
  if (!title) return t("automation.wikiRunningGeneric", { remaining });
  if (status.wiki_current_part && status.wiki_current_parts) {
    return t("automation.wikiRunningPart", {
      title,
      part: status.wiki_current_part,
      parts: status.wiki_current_parts,
      remaining,
    });
  }
  return t("automation.wikiRunningItem", { title, remaining });
}
