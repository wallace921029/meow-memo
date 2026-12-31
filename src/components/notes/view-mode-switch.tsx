import { useTranslation } from "react-i18next";
import { motion } from "motion/react";
import { Columns2, Edit3, Eye, Rows2 } from "lucide-react";
import { SPRING_SNAPPY } from "@/lib/motion";
import { cn } from "@/lib/utils";

export type EditorViewMode = "edit" | "split" | "preview";

/** The two halves of the split view: side by side, or on top of each other on a phone. */
export const SPLIT_EDITOR_CLASS =
  "h-1/2 min-h-0 w-full border-b border-border/60 md:h-full md:w-1/2 md:border-r md:border-b-0";
export const SPLIT_PREVIEW_CLASS = "h-1/2 min-h-0 w-full px-5 py-5 sm:px-8 sm:py-6 md:h-full md:w-1/2";

interface ViewModeSwitchProps {
  value: EditorViewMode;
  onChange: (mode: EditorViewMode) => void;
  /** Different for each switch on a page. */
  layoutId: string;
  /** For a phone: only the active mode has its name next to the icon. */
  compact?: boolean;
}

export function ViewModeSwitch({ value, onChange, layoutId, compact }: ViewModeSwitchProps) {
  const { t } = useTranslation();
  const modes = [
    { id: "edit", label: t("notes.viewEdit"), icon: Edit3 },
    { id: "split", label: t("notes.viewSplit"), icon: compact ? Rows2 : Columns2 },
    { id: "preview", label: t("notes.viewPreview"), icon: Eye },
  ] as const;
  return (
    <div className="glass-pill flex shrink-0 rounded-[11px] p-0.5">
      {modes.map(({ id, label, icon: Icon }) => {
        const active = value === id;
        return (
          <button
            key={id}
            type="button"
            aria-label={label}
            title={label}
            aria-pressed={active}
            onClick={() => onChange(id)}
            className={cn(
              "relative inline-flex items-center gap-1 rounded-[8px] px-2 py-1 text-[11.5px] font-medium transition-colors",
              compact ? "min-h-6.5" : "@2xl/toolbar:px-2.5",
              active ? "text-foreground" : "text-muted-foreground hover:text-foreground",
            )}
          >
            {active && (
              <motion.span
                layoutId={layoutId}
                transition={SPRING_SNAPPY}
                className="glass-active-row absolute inset-0 rounded-[8px]"
              />
            )}
            <Icon className="relative z-10 size-3" />
            <span
              className={cn(
                "relative z-10",
                compact ? !active && "hidden" : "hidden @2xl/toolbar:inline",
              )}
            >
              {label}
            </span>
          </button>
        );
      })}
    </div>
  );
}
