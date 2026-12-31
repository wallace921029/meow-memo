import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Clock, Infinity as InfinityIcon } from "lucide-react";
import { Input } from "@/components/ui/input";
import type { FieldValidation } from "@/hooks/use-validation";
import type { Memory, MemoryTier } from "@/types/api";
import { Field, FieldError } from "@/components/ui/field";

interface MemoryExpiryProps extends FieldValidation {
  tier: MemoryTier;
  memory?: Memory;
  days: string | null;
  onChange: (days: string | null) => void;
  /** Returns whether the typed days are valid. */
  onConfirm: () => boolean;
}

export const DEFAULT_SHORT_DAYS = 7;
export const MAX_TTL_DAYS = 3650;
export const TTL_NEVER = "never";

export function MemoryExpiry({ tier, memory, days, onChange, onConfirm, group, field, error }: MemoryExpiryProps) {
  const { t, i18n } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [previous, setPrevious] = useState<string | null>(null);
  const unchanged = memory?.tier === tier && days === null;
  const date = unchanged && memory.expires_at ? new Date(memory.expires_at) : null;
  const duration = days === null ? (tier === "short" ? DEFAULT_SHORT_DAYS : 0) : days === TTL_NEVER ? 0 : Number(days);
  const permanent = tier === "long" || (unchanged ? !date : duration === 0);

  if (editing) {
    return (
      <Field {...group} className="mt-2 gap-1">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Input
            id="memory-ttl"
            aria-label={t("memories.ttlLabel")}
            className="h-10 w-22 rounded-xl bg-card md:h-8"
            inputMode="numeric"
            value={days ?? ""}
            placeholder="1–3650"
            onChange={(event) => onChange(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                if (onConfirm()) setEditing(false);
              }
            }}
            {...field}
          />
          <span>{t("memories.ttlUnit")}</span>
          <button
            type="button"
            className="py-2 font-medium text-primary"
            onClick={() => {
              if (onConfirm()) setEditing(false);
            }}
          >
            {t("common.confirm")}
          </button>
        </div>
        <FieldError {...error} />
        <div className="flex gap-4 text-xs">
          {tier === "mid" && (
            <button type="button" className="py-1 text-primary" onClick={() => {
              onChange(TTL_NEVER);
              setEditing(false);
            }}>
              {t("memories.ttlNever")}
            </button>
          )}
          <button type="button" className="py-1 text-muted-foreground" onClick={() => {
            onChange(previous);
            setEditing(false);
          }}>
            {t("common.cancel")}
          </button>
        </div>
      </Field>
    );
  }

  return (
    <div className="mt-1 flex min-h-8 flex-wrap items-center gap-x-1.5 text-[13px] text-muted-foreground md:text-xs">
      {permanent ? <InfinityIcon className="size-4" /> : <Clock className="size-3.5" />}
      <span>
        {permanent ? t("memories.ttlNever") : date
          ? t("memories.ttlDate", { date: date.toLocaleDateString(i18n.language) })
          : t("memories.ttlAfter", { count: duration })}
      </span>
      {tier !== "long" && (
        <button
          type="button"
          className="rounded-lg px-1.5 py-2 font-medium text-primary hover:bg-primary/10"
          onClick={() => {
            setPrevious(days);
            onChange(permanent || unchanged ? "" : String(duration));
            setEditing(true);
          }}
        >
          {t("memories.ttlChange")}
        </button>
      )}
    </div>
  );
}
