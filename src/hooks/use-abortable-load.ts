import { useEffect } from "react";

/** Cancel a screen's pending request when its inputs change or the screen closes.
 * Pass a stable loader that handles its own errors and ignores aborted responses.
 */
export function useAbortableLoad(load: (signal: AbortSignal) => Promise<unknown>, enabled = true) {
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load, enabled]);
}
