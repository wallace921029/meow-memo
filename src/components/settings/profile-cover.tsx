import { useId } from "react";

export function ProfileCover() {
  const star = useId();
  return (
    <div
      aria-hidden="true"
      className="relative h-21 overflow-hidden bg-linear-to-br from-[#beb6ff] via-[#dcd6ff] to-[#ffdfdf] @lg:h-28 dark:from-[#382f70] dark:via-[#564992] dark:to-[#98648c]"
    >
      <svg viewBox="0 0 360 112" className="absolute right-0 bottom-0 h-full w-auto @max-xs:h-[88%]">
        <defs>
          <path id={star} d="M0-7 Q1-1 6 0 Q1 1 0 7 Q-1 1-6 0 Q-1-1 0-7" />
        </defs>
        <g fill="#fff" opacity=".9">
          <use href={`#${star}`} x="110" y="49" />
          <use href={`#${star}`} x="216" y="21" />
          <use href={`#${star}`} x="321" y="51" />
          <circle cx="151" cy="69" r="2.2" />
          <circle cx="311" cy="18" r="1.8" />
          <circle cx="64" cy="24" r="2.4" />
          <circle cx="247" cy="32" r="1.6" />
          <circle cx="334" cy="29" r="1.5" />
        </g>
          <path d="M171 15a19 19 0 1 0 18 27 21 21 0 0 1-18-27" fill="#fff5c7" className="@max-[275px]:hidden" />
        <path d="M0 112 Q20 85 79 93 Q117 64 154 91 Q202 74 244 98 Q266 67 302 77 Q329 46 360 66 V112Z" className="fill-white/40 dark:fill-[#9689d5]/70" />

        {/* A sleeping kitten with its tail curled around its paws. */}
        <g stroke="#7863aa" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
          <path d="M218 95 C221 46 277 41 291 74 Q296 89 283 98Z" fill="#fff9ef" />
          <path d="M254 55 Q273 49 286 67 Q264 84 254 55" fill="#b8a1ed" stroke="none" />
          <path d="M272 94 C313 102 314 70 302 70 S310 89 272 83 Q261 90 272 94Z" fill="#b8a1ed" />
          <path d="M188 70 L188 49 Q190 44 205 55 Q215 52 226 56 Q244 45 244 52 L242 72 C252 104 177 105 188 70Z" fill="#fffaf4" />
          <path d="M190 64 L190 49 L205 57 Q199 70 190 64 M224 57 L242 51 L241 65 Q226 72 224 57" fill="#b8a1ed" stroke="none" />
          <path d="M192 53 L193 60 L199 57 M239 55 L238 61 L233 58" fill="#f59caf" stroke="none" />
          <g fill="#f8b6be" stroke="none">
            <ellipse cx="197" cy="80" rx="4.8" ry="2.6" />
            <ellipse cx="232" cy="80" rx="4.8" ry="2.6" />
          </g>
          <path d="M199 74 q5 5 10 0 M220 74 q5 5 10 0 M210 80 q2 4 5 0 q3 4 5 0" fill="none" />
          <ellipse cx="198" cy="93" rx="10" ry="6" fill="#fffaf4" />
          <ellipse cx="232" cy="93" rx="10" ry="6" fill="#fffaf4" />
        </g>
        <path d="M95 112 Q128 90 160 102 Q186 87 219 100 Q272 83 316 100 Q343 81 360 87 V112Z" className="fill-white/75 dark:fill-[#b2a6e2]" />
      </svg>
      <div className="absolute -bottom-16 -left-12 h-28 w-2/3 rounded-[100%] bg-white/25 dark:bg-white/10" />
    </div>
  );
}
