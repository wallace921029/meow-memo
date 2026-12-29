import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Clock, Infinity as InfinityIcon } from "lucide-react";
import { Input } from "@/components/ui/input";
import type { Memory, MemoryTier } from "@/types/api";

interface MemoryExpiryProps {
  tier: MemoryTier;
  memory?: Memory;
  days: string | null;
  onChange: (days: string | null) => void;
}

export const DEFAULT_SHORT_DAYS = 7;

export function MemoryExpiry({ tier, memory, days, onChange }: MemoryExpiryProps) {
  const { t, i18n } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [previous, setPrevious] = useState<string | null>(null);
  const unchanged = memory?.tier === tier && days === null;
  const date = unchanged && memory.expires_at ? new Date(memory.expires_at) : null;
  const duration = days === null ? (tier === "short" ? DEFAULT_SHORT_DAYS : 0) : Number(days);
  const permanent = tier === "long" || (unchanged ? !date : duration === 0);

  if (editing) {
    return (
      <div className="mt-2 space-y-1">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Input
            id="memory-ttl"
            aria-label={t("memories.ttlLabel")}
            className="h-10 w-22 rounded-xl bg-card md:h-8"
            type="number"
            inputMode="numeric"
            min={1}
            max={3650}
            required
            value={days ?? ""}
            placeholder="1–3650"
            onChange={(event) => onChange(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                if (event.currentTarget.reportValidity()) setEditing(false);
              }
            }}
          />
          <span>{t("memories.ttlUnit")}</span>
          <button
            type="button"
            className="py-2 font-medium text-primary"
            onClick={(event) => {
              if (event.currentTarget.form?.querySelector<HTMLInputElement>("#memory-ttl")?.reportValidity()) {
                setEditing(false);
              }
            }}
          >
            {t("common.confirm")}
          </button>
        </div>
        <div className="flex gap-4 text-xs">
          {tier === "mid" && (
            <button type="button" className="py-1 text-primary" onClick={() => {
              onChange("0");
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
      </div>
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
