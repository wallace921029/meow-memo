import { useSyncExternalStore } from "react"

const mobile = typeof window !== "undefined" && window.matchMedia("(max-width: 767px)")

function subscribe(onChange: () => void) {
  if (!mobile) return () => {}
  mobile.addEventListener("change", onChange)
  return () => mobile.removeEventListener("change", onChange)
}

export function useIsMobile() {
  return useSyncExternalStore(subscribe, () => mobile && mobile.matches, () => false)
}
