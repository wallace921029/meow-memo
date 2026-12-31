import { useSyncExternalStore } from "react";

interface InstallPrompt extends Event {
  prompt(): Promise<{ outcome: "accepted" | "dismissed" }>;
}

const standalone = window.matchMedia("(display-mode: standalone)");
let installed = !!(navigator as Navigator & { standalone?: boolean }).standalone;
let promptEvent: InstallPrompt | undefined;
const listeners = new Set<() => void>();
function notify() {
  for (const listener of listeners) listener();
}

// Capture the browser's one-shot prompt even if the settings page isn't open yet.
window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  promptEvent = event as InstallPrompt;
  notify();
});
window.addEventListener("appinstalled", () => {
  installed = true;
  promptEvent = undefined;
  notify();
});
standalone.addEventListener("change", notify);

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useInstallState() {
  return useSyncExternalStore(subscribe, () =>
    installed || standalone.matches ? "installed" : promptEvent ? "ready" : "manual",
  );
}

export async function promptInstall() {
  const event = promptEvent;
  promptEvent = undefined;
  notify();
  return event?.prompt();
}
