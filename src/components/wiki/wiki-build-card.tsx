import { useState } from "react";
import { useTranslation } from "react-i18next";
import { LoaderCircle, Sparkles, Square } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { describeCompiling } from "@/lib/wiki-automation";
import { Button } from "@/components/ui/button";
import { toast } from "@/components/ui/toast";
import type { AutomationStatus } from "@/types/api";

interface WikiBuildProps {
  status: AutomationStatus;
  /** Load the status again. */
  onChanged: () => void;
}

/** Builds what is not in the Wiki yet, once. Automatic building is a setting of its own. */
export function WikiBuildButton({ status, onChanged }: WikiBuildProps) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const building = status.wiki_build_requested;
  if (!status.has_active_llm) return null;
  // Automatic building is at work already, unless something has failed.
  if (!building && (status.wiki_running || status.wiki_unbuilt_count === 0)) return null;

  const change = async () => {
    setBusy(true);
    try {
      if (building) await api.delete("/wiki/build");
      else await api.post("/wiki/build");
      onChanged();
      // The worker begins a moment later.
      window.setTimeout(onChanged, 1000);
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Button
      size="sm"
      variant={building ? "outline" : "default"}
      className="h-8 shrink-0 rounded-xl text-xs"
      disabled={busy}
      onClick={() => void change()}
    >
      {building ? <Square className="size-3" /> : <Sparkles className="size-3.5" />}
      {t(building ? "wiki.buildStop" : "wiki.buildStart")}
    </Button>
  );
}

export function WikiBuildCard({ status, onChanged }: WikiBuildProps) {
  const { t } = useTranslation();
  const left = status.wiki_unbuilt_count;
  // An external agent can build the Wiki too, so that there is nothing to say without a model.
  if (!status.has_active_llm) return null;
  // Nor if everything is built.
  if (!status.wiki_running && !status.wiki_build_requested && left === 0) return null;

  return (
    <div className="glass-card flex items-center gap-3 rounded-2xl px-4 py-3 text-xs">
      {status.wiki_running ? (
        <LoaderCircle className="size-4 shrink-0 animate-spin text-primary" />
      ) : (
        <Sparkles className="size-4 shrink-0 text-primary" />
      )}
      <span className="min-w-0 flex-1 leading-5">
        {status.wiki_running
          ? describeCompiling(t, status)
          : t("wiki.buildLeft", { count: left })}
      </span>
      <WikiBuildButton status={status} onChanged={onChanged} />
    </div>
  );
}
