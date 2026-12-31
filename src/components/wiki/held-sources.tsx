import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Hourglass } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { toast } from "@/components/ui/toast";
import type { AutomationStatus } from "@/types/api";

/** Sources that are so long that automatic compilation asks first, as every part is a request. */
export function HeldSources({
  status,
  onDecided,
}: {
  status: AutomationStatus;
  onDecided: (status: AutomationStatus) => void;
}) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  if (!status.wiki_held_items.length) return null;

  const decide = async (action: "start" | "skip", id: string) => {
    setBusy(true);
    try {
      const { data } = await api.post<AutomationStatus>("/wiki/compile/held", {
        action,
        ids: [id],
      });
      onDecided(data);
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-2 rounded-xl border border-amber-500/30 bg-amber-500/[0.06] p-3 text-xs">
      <p className="flex items-start gap-1.5 leading-5 text-amber-800 dark:text-amber-200">
        <Hourglass className="mt-0.5 size-3.5 shrink-0" />
        {t("automation.heldTitle")}
      </p>
      <ul className="max-h-48 space-y-1.5 overflow-y-auto">
        {status.wiki_held_items.map((item) => (
          <li key={item.id} className="flex items-center gap-2">
            <div className="min-w-0 flex-1">
              <div className="truncate font-medium">{item.title}</div>
              <div className="text-[11px] text-muted-foreground">
                {t("automation.heldParts", { count: item.parts })}
              </div>
            </div>
            <Button
              size="sm"
              variant="ghost"
              className="h-7 shrink-0 rounded-[9px] px-2.5 text-xs"
              disabled={busy}
              onClick={() => void decide("skip", item.id)}
            >
              {t("automation.heldSkip")}
            </Button>
            <Button
              size="sm"
              variant="outline"
              className="h-7 shrink-0 rounded-[9px] px-2.5 text-xs"
              disabled={busy}
              onClick={() => void decide("start", item.id)}
            >
              {t("automation.heldStart")}
            </Button>
          </li>
        ))}
      </ul>
    </div>
  );
}
