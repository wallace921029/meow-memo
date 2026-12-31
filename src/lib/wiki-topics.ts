import type { NoteGroup, NoteSummary } from "@/types/api";

/** A group right below the Wiki folder. */
export interface WikiTopic {
  id: string;
  name: string;
}

export interface WikiTopics {
  list: WikiTopic[];
  /** Entries in the groups below a topic belong to that topic. */
  byGroup: Map<string, WikiTopic>;
}

export interface WikiSection {
  /** Null for the entries without a topic. */
  topic: WikiTopic | null;
  pages: NoteSummary[];
}

export const NO_TOPICS: WikiTopics = { list: [], byGroup: new Map() };

/** `groups` is the answer of `/note-groups?wiki_only=true`: the Wiki folder with its subgroups. */
export function readTopics(groups: NoteGroup[]): WikiTopics {
  const list: WikiTopic[] = [];
  const byGroup = new Map<string, WikiTopic>();
  for (const group of groups[0]?.children ?? []) {
    const topic = { id: group.id, name: group.name };
    list.push(topic);
    const stack = [group];
    for (let next = stack.pop(); next; next = stack.pop()) {
      byGroup.set(next.id, topic);
      stack.push(...next.children);
    }
  }
  return { list, byGroup };
}

export function topicOf(topics: WikiTopics, page: { group_id: string | null }): WikiTopic | null {
  return (page.group_id && topics.byGroup.get(page.group_id)) || null;
}

/** One section per topic that has entries, those without a topic at the end. */
export function groupByTopic(pages: NoteSummary[], topics: WikiTopics): WikiSection[] {
  const byId = new Map<string | null, NoteSummary[]>();
  for (const page of pages) {
    const id = topicOf(topics, page)?.id ?? null;
    byId.set(id, [...(byId.get(id) ?? []), page]);
  }
  return [...topics.list, null].flatMap((topic) => {
    const own = byId.get(topic?.id ?? null);
    return own ? [{ topic, pages: own }] : [];
  });
}

export function isWikiSystemPage(page: { title: string }): boolean {
  return ["index", "index.md", "log", "log.md"].includes(page.title.trim().toLowerCase());
}
