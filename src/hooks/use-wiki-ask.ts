import { useEffect, useRef, useState } from "react";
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

// The server uses no more than this either.
const MAX_HISTORY_TURNS = 6;
const MAX_HISTORY_CHARS = 4000;

/** With the end of a long answer, as the next question may be to go on from there. */
function shorten(answer: string): string {
  if (answer.length <= MAX_HISTORY_CHARS) return answer;
  const half = MAX_HISTORY_CHARS / 2 - 20;
  return `${answer.slice(0, half)}\n…（中间省略）…\n${answer.slice(-half)}`;
}

/**
 * A conversation with the Wiki. Belongs into the page, not into the panel that shows it, so that
 * the answer is still there after a look at one of its sources.
 */
export function useWikiAsk() {
  const [turns, setTurns] = useState<WikiAskTurn[]>([]);
  const [useWeb, setUseWeb] = useState(false);
  // Not a state: the page need not render again for every key.
  const draft = useRef("");
  const running = useRef<AbortController | null>(null);
  const nextId = useRef(0);

  // Nobody waits for the answer any more, so the model can stop.
  useEffect(() => () => running.current?.abort(), []);

  /** False if there is no answer, so that the question can be changed or sent again. */
  const ask = async (question: string, web: boolean): Promise<boolean> => {
    if (running.current) return false;
    const controller = new AbortController();
    running.current = controller;
    const id = nextId.current++;
    const history = turns.slice(-MAX_HISTORY_TURNS).map((turn) => ({
      question: turn.question,
      answer: shorten(turn.result?.answer ?? ""),
    }));
    const update = (change: (turn: WikiAskTurn) => WikiAskTurn) =>
      setTurns((prev) => prev.map((turn) => (turn.id === id ? change(turn) : turn)));

    setTurns((prev) => [...prev, { id, question, steps: [], result: null }]);
    draft.current = "";
    try {
      const result = await askWiki(
        { question, history, use_web: web },
        {
          signal: controller.signal,
          onStep: (step) =>
            update((turn) => ({
              ...turn,
              steps: [...turn.steps.filter((s) => s.id !== step.id), step],
            })),
        },
      );
      if (running.current === controller) {
        update((turn) => ({ ...turn, steps: result.steps, result }));
      }
      return true;
    } catch (err) {
      if (running.current !== controller) return true; // A new conversation has begun.
      setTurns((prev) => prev.filter((turn) => turn.id !== id));
      draft.current ||= question;
      if (!controller.signal.aborted) toast.add({ title: getApiError(err), type: "error" });
      return false;
    } finally {
      if (running.current === controller) running.current = null;
    }
  };

  const stop = () => running.current?.abort();

  const reset = () => {
    const controller = running.current;
    running.current = null;
    controller?.abort();
    setTurns([]);
  };

  return {
    turns,
    asking: turns.at(-1)?.result === null,
    useWeb,
    setUseWeb,
    readDraft: () => draft.current,
    keepDraft: (text: string) => {
      draft.current = text;
    },
    ask,
    stop,
    reset,
  };
}

export type WikiAsk = ReturnType<typeof useWikiAsk>;
