import { useSyncExternalStore } from "react";
import { useAuth } from "@/context/auth-context";
import {
  ask,
  keepDraft,
  openConversation,
  readDraft,
  reset,
  setUseWeb,
  stop,
  subscribe,
} from "@/lib/wiki-conversation";

/** The conversation with the Wiki, the same one wherever it is shown. */
export function useWikiAsk() {
  const userId = useAuth().user?.id ?? "";
  const { turns, useWeb, failures } = useSyncExternalStore(subscribe, () =>
    openConversation(userId),
  );
  return {
    turns,
    asking: turns.at(-1)?.result === null,
    useWeb,
    failures,
    setUseWeb,
    readDraft,
    keepDraft,
    ask,
    stop,
    reset,
  };
}

export type WikiAsk = ReturnType<typeof useWikiAsk>;
