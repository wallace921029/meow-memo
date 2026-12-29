import { motion } from "motion/react";

export function LiquidAurora() {
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 z-0 overflow-hidden select-none"
    >
      {/* Primary flowing violet-purple orb (top-left -> center -> left) */}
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
        className="absolute -top-28 -left-24 h-[32rem] w-[32rem] rounded-full bg-gradient-to-br from-[#8b7cf6]/45 via-[#6c5ce7]/35 to-[#a855f7]/30 blur-[88px] dark:from-[#8b7cf6]/24 dark:via-[#6c5ce7]/18 dark:to-[#a855f7]/14"
      />

      {/* Secondary blush-orchid orb (top-right -> center-right -> top-right) */}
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
        className="absolute -top-20 -right-24 h-[28rem] w-[28rem] rounded-full bg-gradient-to-bl from-[#f472b6]/32 via-[#c084fc]/32 to-[#818cf8]/28 blur-[84px] dark:from-[#a855f7]/16 dark:via-[#7c3aed]/14 dark:to-[#ec4899]/10"
      />

      {/* Lower drifting indigo-lavender wave */}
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
        className="absolute -bottom-36 left-1/4 h-[30rem] w-[36rem] rounded-full bg-gradient-to-tr from-[#6366f1]/30 via-[#8b5cf6]/32 to-[#f59bb4]/24 blur-[92px] dark:from-[#6366f1]/15 dark:via-[#8b5cf6]/16 dark:to-[#a855f7]/10"
      />
    </div>
  );
}
