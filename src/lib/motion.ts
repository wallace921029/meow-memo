import type { Transition } from "motion/react";

export const SPRING_SNAPPY: Transition = {
  type: "spring",
  stiffness: 320,
  damping: 24,
  mass: 0.8,
};

export const SPRING_GENTLE: Transition = {
  type: "spring",
  stiffness: 220,
  damping: 24,
  mass: 0.9,
};

export const SPRING_BOUNCY: Transition = {
  type: "spring",
  stiffness: 360,
  damping: 15,
};

export const FAST_EASE: Transition = {
  duration: 0.3,
  ease: [0.22, 1, 0.36, 1],
};
