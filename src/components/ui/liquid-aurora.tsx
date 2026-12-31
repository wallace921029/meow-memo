import { motion } from "motion/react";

/** Modules with their own palette. Palettes live in index.css; everything else uses the brand violet. */
export type AuroraTheme = "wiki" | "todos" | "tasks" | "knowledge" | "memories";

export function LiquidAurora({ theme }: { theme?: AuroraTheme }) {
  return (
    <div
      aria-hidden="true"
      data-theme={theme}
      className="aurora pointer-events-none fixed inset-0 z-0 overflow-hidden select-none"
    >
      {/* Primary flowing orb (top-left -> center -> left) */}
      <motion.div
        animate={{
          x: ["-6vw", "16vw", "4vw", "-10vw", "-6vw"],
          y: ["-4vh", "12vh", "22vh", "6vh", "-4vh"],
          scale: [1, 1.18, 0.94, 1.1, 1],
        }}
        transition={{
          duration: 12,
          repeat: Infinity,
          ease: "easeInOut",
        }}
        className="absolute -top-28 -left-24 h-[32rem] w-[32rem] rounded-full bg-gradient-to-br from-(--aurora-1-from)/45 via-(--aurora-1-via)/35 to-(--aurora-1-to)/30 blur-[88px] dark:from-(--aurora-1-from)/24 dark:via-(--aurora-1-via)/18 dark:to-(--aurora-1-to)/14"
      />

      {/* Secondary orb (top-right -> center-right -> top-right) */}
      <motion.div
        animate={{
          x: ["4vw", "-18vw", "-6vw", "10vw", "4vw"],
          y: ["0vh", "18vh", "8vh", "-6vh", "0vh"],
          scale: [1, 0.9, 1.16, 1.02, 1],
        }}
        transition={{
          duration: 14,
          repeat: Infinity,
          ease: "easeInOut",
        }}
        className="absolute -top-20 -right-24 h-[28rem] w-[28rem] rounded-full bg-gradient-to-bl from-(--aurora-2-from)/32 via-(--aurora-2-via)/32 to-(--aurora-2-to)/28 blur-[84px] dark:from-(--aurora-2-from)/16 dark:via-(--aurora-2-via)/14 dark:to-(--aurora-2-to)/10"
      />

      {/* Lower drifting wave */}
      <motion.div
        animate={{
          x: ["-10vw", "14vw", "24vw", "0vw", "-10vw"],
          y: ["4vh", "-14vh", "-4vh", "10vh", "4vh"],
          scale: [1.05, 0.92, 1.15, 0.98, 1.05],
        }}
        transition={{
          duration: 16,
          repeat: Infinity,
          ease: "easeInOut",
        }}
        className="absolute -bottom-36 left-1/4 h-[30rem] w-[36rem] rounded-full bg-gradient-to-tr from-(--aurora-3-from)/30 via-(--aurora-3-via)/32 to-(--aurora-3-to)/24 blur-[92px] dark:from-(--aurora-3-from)/15 dark:via-(--aurora-3-via)/16 dark:to-(--aurora-3-to)/10"
      />
    </div>
  );
}
