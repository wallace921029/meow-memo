import { useId } from "react";
import { cn } from "cn";

interface PawStickerStyle {
  fur: string;
  stroke: string;
  pad1: string;
  pad2: string;
  isGold?: boolean;
}

const PAW_STICKER_STYLES: Record<1 | 2 | 3 | 4 | 5 | 6, PawStickerStyle> = {
  1: { fur: "#fffaf6", stroke: "#64748b", pad1: "#fecdd3", pad2: "#fda4af" },
  2: { fur: "#f0fdf7", stroke: "#059669", pad1: "#bbf7d0", pad2: "#34d399" },
  3: { fur: "#f0f9ff", stroke: "#0284c7", pad1: "#bae6fd", pad2: "#38bdf8" },
  4: { fur: "#f6f2ff", stroke: "#7c3aed", pad1: "#e9d5ff", pad2: "#a855f7" },
  5: { fur: "#fff3e0", stroke: "#d97706", pad1: "#fed7aa", pad2: "#f97316" },
  6: { fur: "#fffbeb", stroke: "#92400e", pad1: "#fef08a", pad2: "#f59e0b", isGold: true },
};

const MAIN_PAD_PATH =
  "M 28 26.8 C 20.6 26.8, 14.8 32.6, 15.8 38.8 C 16.7 44.2, 22.6 45.6, 28 43.1 C 33.4 45.6, 39.3 44.2, 40.2 38.8 C 41.2 32.6, 35.4 26.8, 28 26.8 Z";

function PawShapes() {
  return (
    <>
      <ellipse cx="12.6" cy="24.6" rx="4.6" ry="5.8" transform="rotate(-26 12.6 24.6)" />
      <ellipse cx="22.4" cy="16.8" rx="4.8" ry="6.2" transform="rotate(-9 22.4 16.8)" />
      <ellipse cx="33.6" cy="16.8" rx="4.8" ry="6.2" transform="rotate(9 33.6 16.8)" />
      <ellipse cx="43.4" cy="24.6" rx="4.6" ry="5.8" transform="rotate(26 43.4 24.6)" />
      <path d={MAIN_PAD_PATH} />
    </>
  );
}

export function CatPawLevelIcon({
  level = 1,
  className,
}: {
  level?: number | null;
  className?: string;
}) {
  const gradId = useId();
  const clamped = Math.max(1, Math.min(6, Math.floor(level ?? 1))) as 1 | 2 | 3 | 4 | 5 | 6;
  const s = PAW_STICKER_STYLES[clamped];

  return (
    <svg
      viewBox="0 0 56 56"
      className={cn("aspect-square shrink-0", className)}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={gradId} x1="15%" y1="0%" x2="85%" y2="100%">
          <stop offset="0%" stopColor={s.pad1} />
          <stop offset="100%" stopColor={s.pad2} />
        </linearGradient>
      </defs>

      <g transform={s.isGold ? "translate(0, 2)" : "translate(0, 1)"}>
        {/* Outer crisp sticker outline */}
        <g
          fill={s.stroke}
          stroke={s.stroke}
          strokeWidth="10.2"
          strokeLinejoin="round"
          strokeLinecap="round"
        >
          <PawShapes />
        </g>

        {/* Plump milk-cream sticker border */}
        <g
          fill={s.fur}
          stroke={s.fur}
          strokeWidth="6.4"
          strokeLinejoin="round"
          strokeLinecap="round"
        >
          <PawShapes />
        </g>

        {/* Glossy chubby jelly pads */}
        <g fill={`url(#${gradId})`}>
          <PawShapes />
        </g>

        {/* Soft candy specular highlights */}
        <ellipse
          cx="21.0"
          cy="14.5"
          rx="1.6"
          ry="1.1"
          transform="rotate(-22 21.0 14.5)"
          fill="#ffffff"
          opacity="0.78"
        />
        <ellipse
          cx="32.2"
          cy="14.5"
          rx="1.6"
          ry="1.1"
          transform="rotate(-12 32.2 14.5)"
          fill="#ffffff"
          opacity="0.78"
        />
        <ellipse
          cx="11.5"
          cy="22.4"
          rx="1.4"
          ry="1.0"
          transform="rotate(-30 11.5 22.4)"
          fill="#ffffff"
          opacity="0.72"
        />
        <ellipse
          cx="42.2"
          cy="22.4"
          rx="1.4"
          ry="1.0"
          transform="rotate(-10 42.2 22.4)"
          fill="#ffffff"
          opacity="0.72"
        />
        <ellipse
          cx="23.0"
          cy="32.8"
          rx="3.3"
          ry="1.8"
          transform="rotate(-22 23.0 32.8)"
          fill="#ffffff"
          opacity="0.7"
        />
      </g>

      {/* Golden star sparkles for hidden Lv.6 */}
      {s.isGold && (
        <>
          <path
            d="M47 6 L48.3 9.4 L51.7 10.7 L48.3 12.0 L47 15.4 L45.7 12.0 L42.3 10.7 L45.7 9.4 Z"
            fill="#fef08a"
            stroke="#92400e"
            strokeWidth="0.9"
            strokeLinejoin="round"
          />
          <circle cx="9.5" cy="10.5" r="1.9" fill="#fde047" stroke="#92400e" strokeWidth="0.8" />
        </>
      )}
    </svg>
  );
}
