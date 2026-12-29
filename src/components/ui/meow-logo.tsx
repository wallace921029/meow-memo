import { useId } from "react";
import { motion } from "motion/react";
import { SPRING_BOUNCY } from "@/lib/motion";

interface MeowLogoProps {
  size?: number;
  className?: string;
}

export function MeowLogo({ size = 28, className = "" }: MeowLogoProps) {
  const gradId = useId();
  return (
    <motion.svg
      width={size}
      height={size}
      viewBox="6.5 6.5 23 23"
      fill="none"
      aria-hidden="true"
      whileHover={{ scale: 1.1, rotate: -6 }}
      whileTap={{ scale: 0.92 }}
      transition={SPRING_BOUNCY}
      className={`shrink-0 drop-shadow-[0_2px_6px_rgba(108,92,231,0.28)] ${className}`}
    >
      <defs>
        <linearGradient id={gradId} x1="8" y1="8" x2="28" y2="28" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#9585fb" />
          <stop offset="52%" stopColor="#6c5ce7" />
          <stop offset="100%" stopColor="#9466f8" />
        </linearGradient>
      </defs>
      <path
        d="M9.5 14.8L10.6 8.8L15.2 12C16.1 11.7 17 11.6 18 11.6C19 11.6 19.9 11.7 20.8 12L25.4 8.8L26.5 14.8C27.4 16.2 27.9 17.9 27.9 19.7C27.9 24.3 23.6 27.3 18 27.3C12.4 27.3 8.1 24.3 8.1 19.7C8.1 17.9 8.6 16.2 9.5 14.8Z"
        fill={`url(#${gradId})`}
      />
      <circle cx="14.3" cy="19.3" r="1.35" className="fill-primary-foreground" />
      <circle cx="21.7" cy="19.3" r="1.35" className="fill-primary-foreground" />
      <ellipse cx="11.6" cy="21.3" rx="1.6" ry="0.9" fill="#f59bb4" opacity="0.92" />
      <ellipse cx="24.4" cy="21.3" rx="1.6" ry="0.9" fill="#f59bb4" opacity="0.92" />
      <path
        d="M16.3 21.5C16.8 22.2 17.6 22.1 18 21.5C18.4 22.1 19.2 22.2 19.7 21.5"
        className="stroke-primary-foreground"
        strokeWidth="1.3"
        strokeLinecap="round"
      />
    </motion.svg>
  );
}

interface MeowEmptyCatProps {
  variant?: "writing" | "sleeping" | "memory" | "search";
  size?: number;
  className?: string;
}

export function MeowEmptyCat({
  variant = "writing",
  size = 64,
  className = "",
}: MeowEmptyCatProps) {
  return (
    <motion.svg
      width={size}
      height={size}
      viewBox="0 0 72 72"
      fill="none"
      aria-hidden="true"
      initial={{ opacity: 0, scale: 0.88, y: 6 }}
      animate={{ opacity: 1, scale: 1, y: 0 }}
      whileHover={{ scale: 1.05, rotate: -2 }}
      transition={SPRING_BOUNCY}
      className={className}
    >
      <circle cx="36" cy="38" r="26" className="fill-primary/10" />
      {/* Cat silhouette */}
      <path
        d="M21 31.5L23.2 20.5L31.4 26.2C32.9 25.8 34.4 25.6 36 25.6C37.6 25.6 39.1 25.8 40.6 26.2L48.8 20.5L51 31.5C52.6 34 53.5 36.8 53.5 39.8C53.5 47.7 45.8 53 36 53C26.2 53 18.5 47.7 18.5 39.8C18.5 36.8 19.4 34 21 31.5Z"
        className="fill-card stroke-primary/65"
        strokeWidth="2"
        strokeLinejoin="round"
      />
      {/* Inner ears */}
      <path d="M24.6 24.4L25.5 28.4L28.7 26.5Z" fill="#f59bb4" opacity="0.55" />
      <path d="M47.4 24.4L46.5 28.4L43.3 26.5Z" fill="#f59bb4" opacity="0.55" />
      {/* Eyes by variant */}
      {variant === "sleeping" ? (
        <>
          <path
            d="M27.5 39C28.7 40.4 30.8 40.4 32 39"
            className="stroke-primary"
            strokeWidth="2"
            strokeLinecap="round"
          />
          <path
            d="M40 39C41.2 40.4 43.3 40.4 44.5 39"
            className="stroke-primary"
            strokeWidth="2"
            strokeLinecap="round"
          />
        </>
      ) : (
        <>
          <circle cx="29.8" cy="38.8" r="2.1" className="fill-primary" />
          <circle cx="42.2" cy="38.8" r="2.1" className="fill-primary" />
          <circle cx="29.2" cy="38.1" r="0.65" className="fill-card" />
          <circle cx="41.6" cy="38.1" r="0.65" className="fill-card" />
        </>
      )}
      {/* Cheeks */}
      <ellipse cx="25.2" cy="42.2" rx="2.6" ry="1.4" fill="#f59bb4" opacity="0.7" />
      <ellipse cx="46.8" cy="42.2" rx="2.6" ry="1.4" fill="#f59bb4" opacity="0.7" />
      {/* Smile */}
      <path
        d="M33.2 42.3C34.1 43.6 35.4 43.4 36 42.3C36.6 43.4 37.9 43.6 38.8 42.3"
        className="stroke-primary"
        strokeWidth="1.7"
        strokeLinecap="round"
      />
      {/* Subtle sparkle accents for memory/search */}
      {(variant === "memory" || variant === "search") && (
        <>
          <path
            d="M57 18V23M54.5 20.5H59.5"
            className="stroke-primary/60"
            strokeWidth="1.8"
            strokeLinecap="round"
          />
          <circle cx="15" cy="24" r="2" fill="#f59bb4" opacity="0.75" />
        </>
      )}
    </motion.svg>
  );
}
