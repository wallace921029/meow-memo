import { toast } from "@/components/ui/toast";
import { getApiError } from "@/lib/api";
import { askWiki } from "@/lib/wiki-ask";
import type { WikiQueryResult, WikiQueryStep } from "@/types/api";

export interface WikiAskTurn {
  id: number;
  question: string;
  steps: WikiQueryStep[];
  /** Missing while the answer is being worked out. */
  result: WikiQueryResult | null;
}

interface Conversation {
  userId: string;
  turns: WikiAskTurn[];
  useWeb: boolean;
  /** Counts the questions without an answer, which are back in the draft. */
  failures: number;
}

// To be changed if answers are stored in another shape.
const STORAGE_KEY = "meow_memo_wiki_conversation_v1";
const MAX_STORED_TURNS = 20;

// The server uses no more than this either.
const MAX_HISTORY_TURNS = 6;
const MAX_HISTORY_CHARS = 4000;

/*
 * The conversation is kept outside of the components, so that an answer goes on while the user
 * looks at another page, and in the browser, so that it is still there after a reload.
 */
let conversation: Conversation | null = null;
// Not part of the above: the page need not render again for every key.
let draft = "";
let running: AbortController | null = null;
const listeners = new Set<() => void>();

export function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

function load(userId: string): Conversation {
  const empty = { userId, turns: [], useWeb: false, failures: 0 };
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null");
    if (saved?.userId !== userId || !Array.isArray(saved.turns)) return empty;
    draft = typeof saved.draft === "string" ? saved.draft : "";
    return { ...empty, turns: saved.turns, useWeb: saved.useWeb === true };
  } catch {
    return empty;
  }
}

/** The conversation of this user. That of another one ends here. */
export function openConversation(userId: string): Conversation {
  if (conversation?.userId !== userId) {
    running?.abort();
    running = null;
    draft = "";
    conversation = load(userId);
  }
  return conversation;
}

function store({ userId, turns, useWeb }: Conversation) {
  const answered = turns.filter((turn) => turn.result);
  // A reload ends the request, so its question goes back into the input.
  const text = turns.find((turn) => !turn.result)?.question ?? draft;
  for (let count = MAX_STORED_TURNS; count >= 1; count = Math.floor(count / 2)) {
    try {
      const saved = { userId, turns: answered.slice(-count), useWeb, draft: text };
      localStorage.setItem(STORAGE_KEY, JSON.stringify(saved));
      return;
    } catch {
      // Too long for the browser. The latest turns matter most.
    }
  }
}

function change(changes: Partial<Conversation>, { keep = true } = {}) {
  if (!conversation) return;
  conversation = { ...conversation, ...changes };
  if (keep) store(conversation);
  listeners.forEach((listener) => listener());
}

/** With the end of a long answer, as the next question may be to go on from there. */
function shorten(answer: string): string {
  if (answer.length <= MAX_HISTORY_CHARS) return answer;
  const half = MAX_HISTORY_CHARS / 2 - 20;
  return `${answer.slice(0, half)}\n…（中间省略）…\n${answer.slice(-half)}`;
}

export async function ask(question: string, web: boolean): Promise<void> {
  if (running || !conversation) return;
  const controller = new AbortController();
  running = controller;
  const { turns } = conversation;
  const id = (turns.at(-1)?.id ?? -1) + 1;
  const history = turns.slice(-MAX_HISTORY_TURNS).map((turn) => ({
    question: turn.question,
    answer: shorten(turn.result?.answer ?? ""),
  }));
  const update = (changes: (turn: WikiAskTurn) => Partial<WikiAskTurn>, keep: boolean) => {
    if (running !== controller || !conversation) return; // A new conversation has begun.
    const next = conversation.turns.map((turn) =>
      turn.id === id ? { ...turn, ...changes(turn) } : turn,
    );
    change({ turns: next }, { keep });
  };

  draft = "";
  change({ turns: [...turns, { id, question, steps: [], result: null }] });
  try {
    const result = await askWiki(
      { question, history, use_web: web },
      {
        signal: controller.signal,
        onStep: (step) =>
          update(
            (turn) => ({ steps: [...turn.steps.filter((s) => s.id !== step.id), step] }),
            false,
          ),
      },
    );
    update(() => ({ steps: result.steps, result }), true);
  } catch (err) {
    if (running !== controller || !conversation) return;
    draft ||= question;
    change({
      turns: conversation.turns.filter((turn) => turn.id !== id),
      failures: conversation.failures + 1,
    });
    if (!controller.signal.aborted) toast.add({ title: getApiError(err), type: "error" });
  } finally {
    if (running === controller) running = null;
  }
}

export function stop() {
  running?.abort();
}

export function reset() {
  const controller = running;
  running = null;
  controller?.abort();
  change({ turns: [] });
}

export const setUseWeb = (useWeb: boolean) => change({ useWeb });
export const readDraft = () => draft;
export const keepDraft = (text: string) => {
  draft = text;
};

/** For the logout: nothing of it stays in the browser. */
export function forgetConversation() {
  running?.abort();
  running = null;
  draft = "";
  conversation = null;
  localStorage.removeItem(STORAGE_KEY);
}
