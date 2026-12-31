import axios from "axios";
import i18n from "@/i18n";
import { api } from "@/lib/api";
import type { WikiQueryResult, WikiQueryStep } from "@/types/api";

export interface WikiAskRequest {
  question: string;
  history: Array<{ question: string; answer: string }>;
  use_web: boolean;
}

type AskEvent =
  | { type: "step"; step: WikiQueryStep }
  | { type: "result"; result: WikiQueryResult }
  | { type: "error"; detail: string };

/** Asks a question and reports what is being looked up until the answer is there. */
export async function askWiki(
  request: WikiAskRequest,
  options: { signal: AbortSignal; onStep: (step: WikiQueryStep) => void },
): Promise<WikiQueryResult> {
  let stream: ReadableStream<Uint8Array>;
  try {
    // Only the fetch adapter hands over a response before it is complete.
    const response = await api.post<ReadableStream<Uint8Array>>("/wiki/query/stream", request, {
      adapter: "fetch",
      responseType: "stream",
      signal: options.signal,
    });
    stream = response.data;
  } catch (err) {
    if (axios.isAxiosError(err) && err.response?.data instanceof ReadableStream) {
      // The reason of a refused request comes as a stream as well.
      err.response.data = await new Response(err.response.data).json().catch(() => undefined);
    }
    throw err;
  }

  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let rest = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      rest += decoder.decode(value, { stream: !done });
      const lines = rest.split("\n");
      rest = lines.pop() ?? "";
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line) as AskEvent;
        if (event.type === "result") return event.result;
        if (event.type === "error") throw new Error(event.detail);
        options.onStep(event.step);
      }
      if (done) throw new Error(i18n.t("wiki.askInterrupted"));
    }
  } finally {
    void reader.cancel().catch(() => undefined);
  }
}
