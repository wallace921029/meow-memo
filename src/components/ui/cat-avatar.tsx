import { useId } from "react";
import type { AvatarPreset } from "@/types/api";

interface CatStyle {
  sky: string;
  fur: string;
  ink: string;
  collar: string;
  eyes?: "happy" | "sleepy" | "wink";
}

const styles: Record<AvatarPreset, CatStyle> = {
  lilac:    { sky: "#e8e2ff", fur: "#8872ef", ink: "#fffaff", collar: "#634abd" },
  ginger:   { sky: "#ffe6c6", fur: "#ffb556", ink: "#633c30", collar: "#309b98", eyes: "happy" },
  snow:     { sky: "#cfedff", fur: "#fffdfa", ink: "#51577b", collar: "#7796ed", eyes: "sleepy" },
  midnight: { sky: "#dcdcff", fur: "#393757", ink: "#fff1ac", collar: "#8773d4" },
  calico:   { sky: "#ffdfd6", fur: "#fff9ed", ink: "#543d40", collar: "#de6671", eyes: "wink" },
  mint:     { sky: "#d6f5e7", fur: "#85d6bf", ink: "#29565b", collar: "#309982", eyes: "wink" },
  peach:    { sky: "#ffe1ef", fur: "#ffaec2", ink: "#7b3853", collar: "#e66484", eyes: "happy" },
  mocha:    { sky: "#f5e3d4", fur: "#ffdfbc", ink: "#422d38", collar: "#9b6457" },
  tux:      { sky: "#c2e9e7", fur: "#343849", ink: "#434053", collar: "#c7445c" },
  berry:    { sky: "#ffdae3", fur: "#fff6ed", ink: "#7a4058", collar: "#fb596e", eyes: "wink" },
  latte:    { sky: "#ffecd0", fur: "#db9a6c", ink: "#4f2d33", collar: "#396c69" },
  sunny:    { sky: "#ffefad", fur: "#fff8de", ink: "#694337", collar: "#7bae5c", eyes: "happy" },
  sailor:   { sky: "#bce8fc", fur: "#7495c6", ink: "#242f56", collar: "#305693", eyes: "wink" },
  panda:    { sky: "#dbf2c1", fur: "#fffdf5", ink: "#373441", collar: "#5fa77a" },
  cherry:   { sky: "#ffdbea", fur: "#75445e", ink: "#fff9d4", collar: "#f57c9c", eyes: "happy" },
  honey:    { sky: "#fff1bf", fur: "#ffce5d", ink: "#613934", collar: "#623f39" },
  pumpkin:  { sky: "#e0d5ff", fur: "#543663", ink: "#ffe79d", collar: "#ee8140", eyes: "wink" },
  cloud:    { sky: "#d7dffc", fur: "#fffaff", ink: "#4e4b88", collar: "#7380cc", eyes: "sleepy" },
  lucky:    { sky: "#ffd6be", fur: "#fffdf4", ink: "#643434", collar: "#d53530", eyes: "happy" },
  melon:    { sky: "#c8f5cf", fur: "#ff9290", ink: "#653443", collar: "#3da274" },
  cookie:   { sky: "#ffe2c5", fur: "#c58760", ink: "#4b2931", collar: "#703e3d", eyes: "sleepy" },
  pearl:    { sky: "#bfeef5", fur: "#b29fea", ink: "#413471", collar: "#348799" },
  frog:     { sky: "#e8f5bf", fur: "#fff6d9", ink: "#325840", collar: "#5fb172", eyes: "happy" },
  royal:    { sky: "#ffe8ae", fur: "#6160ae", ink: "#fff6dc", collar: "#ce4c65" },
};

const face = "M12 27 Q10 17 13 9 Q15 6 26 16 Q36 13 46 16 Q57 6 59 9 Q62 17 60 27 Q65 32 64 39 L67 43 L63 44 Q64 47 65 48 L60 48 Q55 58 36 58 Q17 58 12 48 L7 48 L9 44 L5 43 L8 39 Q7 32 12 27Z";

export function CatAvatar({ preset = "lilac", className }: { preset?: AvatarPreset; className?: string }) {
  const mask = useId();
  const { sky, fur, ink, collar, eyes } = styles[preset] ?? styles.lilac;
  const eyeColor = preset === "panda" ? "white" : ink;
  const glint = preset === "panda" ? ink : ["lilac", "midnight", "royal", "pumpkin"].includes(preset) ? fur : "white";
  return (
    <svg viewBox="0 0 72 72" className={`shrink-0 rounded-full ${className ?? ""}`} aria-hidden="true">
      <defs>
        <clipPath id={mask}><path d={face} /></clipPath>
      </defs>
      <circle cx="36" cy="36" r="36" fill={sky} />
      <ellipse cx="36" cy="72" rx="21" ry="23" fill={fur} />
      <path d="M20 54 Q36 62 52 54" stroke={collar} strokeWidth="5" fill="none" />
      <circle cx="36" cy="62" r="4" fill="#ffd569" />
      <circle cx="35" cy="61" r="1.3" fill="#fff4bc" />
      <path d={face} fill={fur} />
      <g clipPath={`url(#${mask})`}>
        {preset === "tux" && (
          <path d="M5 43 Q12 32 23 30 Q32 28 36 18 Q40 28 49 30 Q60 32 67 43 V60 H5Z" fill="#fffdfa" />
        )}
        {preset === "panda" && (
          <g fill="#373441">
            <path d="M8 28 L29 11 H43 L64 28 V3 H8Z" />
            <ellipse cx="24" cy="36" rx="8" ry="10" transform="rotate(30 24 36)" />
            <ellipse cx="48" cy="36" rx="8" ry="10" transform="rotate(-30 48 36)" />
          </g>
        )}
        {preset === "lucky" && (
          <path d="M8 28 L29 11 H43 L64 28 V3 H8Z" fill="#f6ab39" />
        )}
        {preset === "melon" && (
          <>
            <path d="M4 35 Q36 8 68 35 V4 H4Z" fill="#fff7c0" />
            <path d="M4 32 Q36 5 68 32 V4 H4Z" fill="#5dd397" />
            <path d="M27 14 L28 20 M36 12 V18 M45 14 L44 20" stroke="#2c9666" strokeWidth="4" />
            <path d="M31 26 V28 M41 26 V28 M36 31 V33" stroke={ink} strokeWidth="2.6" strokeLinecap="round" />
          </>
        )}
        {preset === "honey" && (
          <path d="M8 31 L15 34 M64 31 L57 34 M8 39 L13 40 M64 39 L59 40" fill="none" stroke={ink} strokeWidth="5" />
        )}
        {preset === "cookie" && (
          <g fill="#754137">
            <circle cx="15" cy="26" r="8" />
            <circle cx="29" cy="21" r="3" />
            <circle cx="52" cy="47" r="4" />
            <circle cx="19" cy="51" r="2.6" />
          </g>
        )}
        {preset === "calico" && <>
          <circle cx="10" cy="13" r="24" fill="#fca35e" />
          <circle cx="62" cy="9" r="22" fill="#555166" />
          <circle cx="57" cy="49" r="5" fill="#ffbe82" />
        </>}
        {preset === "mocha" && <>
          <path d="M5 34 L29 12 H43 L67 34 V4 H5Z" fill="#8e5b4c" />
          <ellipse cx="36" cy="39" rx="21" ry="16" fill="#bb8063" />
        </>}
        {(preset === "ginger" || preset === "mint") && (
          <path d="M27 14 L29 22 M36 13 V24 M45 14 L43 22 M6 33 L14 36 M66 33 L58 36"
            stroke={ink} strokeOpacity=".35" strokeWidth="4.5" strokeLinecap="round" />
        )}
        {["ginger", "mocha", "lilac", "latte", "sailor", "cookie", "pearl"].includes(preset) && (
          <ellipse cx="36" cy="57" rx="20" ry="14" fill="white" opacity={preset === "lilac" ? .15 : .68} />
        )}
      </g>
      <g fill={ink} strokeLinecap="round">
        {[0, 1].map((side) => (
          <g key={side} transform={side ? "translate(72 0) scale(-1 1)" : undefined}>
            <path d="M15 24 L16 13 Q20 15 23 19Z" fill="#ff8fa4" opacity=".8" />
            <ellipse cx="18" cy="43" rx="4.3" ry="2.4" fill="#f8849b" opacity=".8" />
            {eyes === "happy" || eyes === "sleepy" || (eyes === "wink" && side === 1) ? (
              <path d={eyes === "sleepy" ? "M21 37 Q25 42 29 37" : "M21 39 Q25 32 29 39"}
                fill="none" stroke={ink} strokeWidth="3" />
            ) : (
              <>
                <ellipse cx="25" cy="37" rx="3.5" ry="4.3" fill={eyeColor} />
                <circle cx="24" cy="35.5" r="1.2" fill={glint} />
              </>
            )}
          </g>
        ))}
        <path d="M34 41 Q36 40 38 41 L36 43Z" />
        <path d="M31 43 Q33 47 36 43 Q39 47 41 43" stroke={ink} strokeWidth="2.2" fill="none" />
      </g>
      <Accessory preset={preset} />
    </svg>
  );
}

function Accessory({ preset }: { preset: AvatarPreset }) {
  switch (preset) {
    case "midnight":
      return <path d="M39 18 A6 6 0 1 0 43 26 A6 6 0 0 1 39 18" fill="#ffe58a" />;
    case "lilac":
      return <path d="M51 13 L53 19 L59 21 L53 23 L51 29 L49 23 L43 21 L49 19Z" fill="#ffe787" />;
    case "mint":
      return <path d="M36 17 Q24 17 26 7 Q35 6 36 14 Q38 4 47 6 Q47 16 36 17" fill="#4aab66" />;
    case "peach":
      return (
        <g fill="#fff6ef">
          {[0, 72, 144, 216, 288].map((angle) => (
            <circle key={angle} cx="52" cy="18" r="3.6" transform={`rotate(${angle} 52 22)`} />
          ))}
          <circle cx="52" cy="22" r="3" fill="#ffbf42" />
        </g>
      );
    case "tux":
      return (
        <g fill="#f54f6d">
          <path d="M36 61 Q21 49 24 67 Q28 68 36 63 Q51 73 48 56 Q44 54 36 61" />
          <circle cx="36" cy="62" r="4" fill="#bd2848" />
        </g>
      );
    case "berry":
      return (
        <g>
          <path d="M23 18 Q23 5 36 7 Q49 5 49 18 Q36 23 23 18" fill="#f34c64" />
          <path d="M36 8 Q27 2 26 10 L34 10 L36 14 L39 10 L46 10 Q45 3 38 7 L38 3 H35Z" fill="#409766" />
          <path d="M29 13 V15 M43 13 V15 M36 16 V17" stroke="#fff4b4" strokeWidth="2" strokeLinecap="round" />
        </g>
      );
    case "latte":
      return (
        <g stroke="#582f37" strokeWidth="2" fill="#fff3cf" fillOpacity=".16">
          <circle cx="24" cy="37" r="8.5" />
          <circle cx="48" cy="37" r="8.5" />
          <path d="M32 36 Q36 32 40 36 M15 36 L10 33 M57 36 L62 33" fill="none" />
        </g>
      );
    case "sunny":
      return (
        <g>
          {Array.from({ length: 10 }, (_, i) => (
            <ellipse key={i} cx="51" cy="14" rx="3" ry="5" fill="#ffbe13" transform={`rotate(${36 * i} 51 21)`} />
          ))}
          <circle cx="51" cy="21" r="6" fill="#95502e" />
          <circle cx="49" cy="19" r="1.5" fill="#df9353" />
        </g>
      );
    case "sailor":
      return (
        <g>
          <ellipse cx="36" cy="12" rx="16" ry="8" fill="white" />
          <path d="M23 14 Q36 11 49 14 L47 21 Q36 18 25 21Z" fill="#244577" />
          <circle cx="36" cy="16" r="2.5" fill="#ffcf62" />
        </g>
      );
    case "cherry":
      return (
        <g fill="#fe4164">
          <path d="M40 20 Q44 15 43 7 Q51 12 51 21" stroke="#68b54c" strokeWidth="2.5" fill="none" />
          <path d="M43 8 Q33 3 31 10 Q38 14 43 8" fill="#71c858" />
          <circle cx="39" cy="20" r="5.5" />
          <circle cx="51" cy="22" r="5.5" />
          <path d="M37 18 H38 M49 20 H50" stroke="white" strokeLinecap="round" strokeWidth="2.5" />
        </g>
      );
    case "honey":
      return (
        <g fill="#613934">
          <path d="M32 17 Q33 9 26 8 M40 17 Q39 9 46 8" stroke="#613934" strokeWidth="3" />
          <circle cx="26" cy="8" r="4" />
          <circle cx="46" cy="8" r="4" />
        </g>
      );
    case "pumpkin":
      return (
        <g>
          <path d="M35 12 Q33 6 39 4" stroke="#5f994e" strokeWidth="5" fill="none" />
          <ellipse cx="36" cy="16" rx="14" ry="8" fill="#fa7821" />
          <ellipse cx="36" cy="16" rx="7" ry="8" fill="#ffad3e" />
          <path d="M27 16 L30 12 L33 16Z M39 16 L42 12 L45 16Z M32 18 Q36 24 40 18Z" fill="#603046" />
        </g>
      );
    case "cloud":
      return (
        <g>
          <path d="M20 17 Q33 -10 60 23 Q50 20 45 19Z" fill="#7174da" />
          <path d="M22 18 Q35 14 46 19" stroke="#b5bafa" strokeWidth="7" strokeLinecap="round" fill="none" />
          <circle cx="57" cy="23" r="6" fill="white" stroke="#a3a9ec" strokeWidth="1.5" />
          <circle cx="34" cy="10" r="2" fill="#ffe798" />
        </g>
      );
    case "lucky":
      return (
        <g>
          <path d="M30 18 H42 M32 23 H40 M29 28 H43 M36 18 V28" stroke="#e34236" strokeWidth="2.4" strokeLinecap="round" />
          <circle cx="36" cy="62" r="7" fill="#ffdb63" stroke="#ee9e29" strokeWidth="2" />
          <path d="M34 60 H38 V64 H34Z" fill="#ba5a22" />
        </g>
      );
    case "cookie":
      return (
        <g transform="rotate(20 49 18)">
          <path d="M57 21 A10 10 0 1 1 46 9 Q45 14 50 14 Q49 20 57 21" fill="#ffd995" />
          <circle cx="42" cy="18" r="1.8" fill="#834635" />
          <circle cx="47" cy="24" r="2" fill="#834635" />
        </g>
      );
    case "pearl":
      return (
        <g fill="#ffbcd6" stroke="#fff0f8" strokeWidth="1.4">
          <path d="M46 26 Q34 15 42 14 Q43 8 48 12 Q53 7 56 13 Q63 13 54 26Z" />
          <path d="M42 14 L49 24 L48 12 M56 13 L51 24" fill="none" />
          <circle cx="50" cy="24" r="4" fill="white" />
        </g>
      );
    case "frog":
      return (
        <g fill="#75c865">
          <ellipse cx="36" cy="17" rx="15" ry="8" />
          {[28, 44].map((x) => (
            <g key={x}>
              <circle cx={x} cy="12" r="7" />
              <circle cx={x} cy="12" r="4.5" fill="white" />
              <circle cx={x} cy="12" r="2.5" fill="#294f3e" />
            </g>
          ))}
          <path d="M32 19 Q36 23 40 19" stroke="#294f3e" strokeWidth="2" fill="none" />
        </g>
      );
    case "royal":
      return (
        <g>
          <path d="M22 7 L30 13 L36 3 L42 13 L50 7 L47 22 Q36 20 25 22Z" fill="#ffcd47" stroke="#ee9b2f" strokeLinejoin="round" />
          <path d="M36 11 L39 15 L36 19 L33 15Z" fill="#f1466c" />
        </g>
      );
    default:
      return null;
  }
}
