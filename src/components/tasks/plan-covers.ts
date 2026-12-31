import type { PlanCover } from "@/types/api";

export const covers: Record<PlanCover, string> = {
  sky: "bg-gradient-to-r from-sky-400/25 via-cyan-300/10 to-indigo-400/20",
  forest: "bg-gradient-to-r from-emerald-500/20 via-teal-300/10 to-lime-400/20",
  sunset: "bg-gradient-to-r from-orange-400/25 via-amber-300/15 to-rose-400/25",
  lavender: "bg-gradient-to-r from-violet-500/20 via-fuchsia-300/10 to-pink-300/25",
};
