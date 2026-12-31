import { cn } from "cn";
import type { KnowledgeDocument } from "@/types/api";

export type KnowledgeIconKind = "pdf" | "docx" | "md" | "txt" | "web" | "text" | "file";

export function detectKnowledgeFileKind(
  filename?: string | null,
  mimeType?: string | null,
): KnowledgeIconKind {
  const lower = (filename ?? "").toLowerCase();
  const mime = (mimeType ?? "").toLowerCase();
  if (lower.endsWith(".pdf") || mime === "application/pdf") return "pdf";
  if (
    lower.endsWith(".docx") ||
    lower.endsWith(".doc") ||
    mime.includes("wordprocessingml") ||
    mime === "application/msword"
  ) {
    return "docx";
  }
  if (lower.endsWith(".md") || lower.endsWith(".markdown") || mime === "text/markdown") {
    return "md";
  }
  if (lower.endsWith(".txt") || mime === "text/plain") return "txt";
  return "file";
}

export function getKnowledgeDocKind(
  document: Pick<KnowledgeDocument, "kind" | "file">,
): KnowledgeIconKind {
  if (document.kind === "web") return "web";
  if (document.kind === "text") return "text";
  return detectKnowledgeFileKind(document.file?.filename, document.file?.mime_type);
}

const FILE_BADGE: Record<
  "pdf" | "docx" | "md" | "txt",
  { label: string; ribbon: string; fold: string; foldDark: string; line: string }
> = {
  pdf: {
    label: "PDF",
    ribbon: "#E11D48",
    fold: "#FECDD3",
    foldDark: "#881337",
    line: "#FDA4AF",
  },
  docx: {
    label: "DOC",
    ribbon: "#2563EB",
    fold: "#BFDBFE",
    foldDark: "#1E3A8A",
    line: "#93C5FD",
  },
  md: {
    label: "MD",
    ribbon: "#7C3AED",
    fold: "#DDD6FE",
    foldDark: "#4C1D95",
    line: "#C4B5FD",
  },
  txt: {
    label: "TXT",
    ribbon: "#475569",
    fold: "#CBD5E1",
    foldDark: "#334155",
    line: "#94A3B8",
  },
};

export function KnowledgeDocIcon({
  kind,
  size = "md",
  className,
}: {
  kind: KnowledgeIconKind;
  size?: "sm" | "md" | "lg";
  className?: string;
}) {
  const dims = size === "sm" ? "size-7" : size === "lg" ? "size-14" : "size-9";

  if (kind === "web") {
    return (
      <svg
        aria-hidden="true"
        viewBox="0 0 36 36"
        fill="none"
        className={cn("shrink-0 drop-shadow-[0_1px_2px_rgba(15,23,42,0.08)]", dims, className)}
      >
        <rect
          x="3"
          y="5"
          width="30"
          height="26"
          rx="6"
          className="fill-white stroke-cyan-500/30 dark:fill-zinc-900 dark:stroke-cyan-400/30"
          strokeWidth="1.25"
        />
        <path
          d="M3.6 11.5H32.4V10.5C32.4 7.7 30.3 5.6 27.5 5.6H8.5C5.7 5.6 3.6 7.7 3.6 10.5V11.5Z"
          className="fill-cyan-500/12 dark:fill-cyan-400/16"
        />
        <circle cx="7.5" cy="8.6" r="1.05" fill="#06B6D4" fillOpacity="0.65" />
        <circle cx="10.8" cy="8.6" r="1.05" fill="#06B6D4" fillOpacity="0.4" />
        <circle cx="18" cy="21" r="6.4" stroke="#0891B2" strokeWidth="1.5" className="dark:stroke-cyan-400" />
        <ellipse cx="18" cy="21" rx="3.1" ry="6.4" stroke="#0891B2" strokeWidth="1.3" className="dark:stroke-cyan-400" />
        <path d="M11.8 21H24.2" stroke="#0891B2" strokeWidth="1.3" className="dark:stroke-cyan-400" />
      </svg>
    );
  }

  if (kind === "text") {
    return (
      <svg
        aria-hidden="true"
        viewBox="0 0 36 36"
        fill="none"
        className={cn("shrink-0 drop-shadow-[0_1px_2px_rgba(15,23,42,0.08)]", dims, className)}
      >
        <path
          d="M8.5 3.5H20.8L28.5 11.2V29.5C28.5 31.16 27.16 32.5 25.5 32.5H8.5C6.84 32.5 5.5 31.16 5.5 29.5V6.5C5.5 4.84 6.84 3.5 8.5 3.5Z"
          className="fill-white stroke-indigo-500/28 dark:fill-zinc-900 dark:stroke-indigo-400/30"
          strokeWidth="1.25"
        />
        <path
          d="M20.5 3.7V9.2C20.5 10.47 21.53 11.5 22.8 11.5H28.3L20.5 3.7Z"
          className="fill-indigo-200/85 dark:fill-indigo-900/80"
        />
        <rect x="10" y="15" width="13.5" height="2" rx="1" className="fill-indigo-500/55 dark:fill-indigo-400/60" />
        <rect x="10" y="19.5" width="10.5" height="2" rx="1" className="fill-indigo-500/35 dark:fill-indigo-400/40" />
        <rect x="10" y="24" width="7.5" height="2" rx="1" className="fill-indigo-500/25 dark:fill-indigo-400/30" />
        {/* Crisp indigo pen nib accent */}
        <circle cx="26.5" cy="26.5" r="5.5" fill="#4F46E5" className="dark:fill-indigo-500" />
        <path
          d="M24.4 28.6L25 26.5L27.9 23.6C28.25 23.25 28.8 23.25 29.15 23.6L29.4 23.85C29.75 24.2 29.75 24.75 29.4 25.1L26.5 28L24.4 28.6Z"
          fill="white"
        />
      </svg>
    );
  }

  if (kind === "file") {
    return (
      <svg
        aria-hidden="true"
        viewBox="0 0 36 36"
        fill="none"
        className={cn("shrink-0 drop-shadow-[0_1px_2px_rgba(15,23,42,0.08)]", dims, className)}
      >
        <path
          d="M9.5 3.5H21.2L28.5 10.8V29.5C28.5 31.16 27.16 32.5 25.5 32.5H9.5C7.84 32.5 6.5 31.16 6.5 29.5V6.5C6.5 4.84 7.84 3.5 9.5 3.5Z"
          className="fill-white stroke-border dark:fill-zinc-900"
          strokeWidth="1.25"
        />
        <path
          d="M21 3.7V8.8C21 10.07 22.03 11.1 23.3 11.1H28.3L21 3.7Z"
          className="fill-muted"
        />
        <rect x="11" y="16" width="13" height="2" rx="1" className="fill-muted-foreground/35" />
        <rect x="11" y="21" width="9" height="2" rx="1" className="fill-muted-foreground/25" />
      </svg>
    );
  }

  const theme = FILE_BADGE[kind];
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 36 36"
      fill="none"
      className={cn("shrink-0 drop-shadow-[0_1px_2px_rgba(15,23,42,0.09)]", dims, className)}
    >
      {/* Crisp folded-corner document sheet */}
      <path
        d="M10.5 3.5H21.8L29.5 11.2V29.5C29.5 31.16 28.16 32.5 26.5 32.5H10.5C8.84 32.5 7.5 31.16 7.5 29.5V6.5C7.5 4.84 8.84 3.5 10.5 3.5Z"
        className="fill-white stroke-slate-200 dark:fill-zinc-900 dark:stroke-zinc-700/80"
        strokeWidth="1.25"
      />
      {/* Tinted folded corner */}
      <path
        d="M21.5 3.7V9.2C21.5 10.47 22.53 11.5 23.8 11.5H29.3L21.5 3.7Z"
        fill={theme.fold}
        className="dark:hidden"
      />
      <path
        d="M21.5 3.7V9.2C21.5 10.47 22.53 11.5 23.8 11.5H29.3L21.5 3.7Z"
        fill={theme.foldDark}
        className="hidden dark:block"
      />
      {/* Subtle document lines */}
      <rect x="12" y="11" width="6.5" height="1.8" rx="0.9" fill={theme.line} fillOpacity="0.65" />
      <rect x="12" y="14.5" width="12.5" height="1.8" rx="0.9" fill={theme.line} fillOpacity="0.45" />
      {/* Overhanging classic format ribbon */}
      <rect x="3" y="19" width="23" height="10.5" rx="3.2" fill={theme.ribbon} />
      <text
        x="14.5"
        y="26.4"
        textAnchor="middle"
        fill="#FFFFFF"
        fontSize={theme.label.length >= 3 ? "7.4" : "8"}
        fontWeight="800"
        letterSpacing="0.04em"
        fontFamily="ui-sans-serif, system-ui, -apple-system, sans-serif"
      >
        {theme.label}
      </text>
    </svg>
  );
}
