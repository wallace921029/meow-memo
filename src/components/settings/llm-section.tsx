import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { Bot } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { LlmModelDialog } from "@/components/settings/llm-model-dialog";
import { ModelCard, ModelSection } from "@/components/settings/model-section";
import { WebSearchBadge } from "@/components/settings/web-search-badge";
import { WebSearchSection } from "@/components/settings/web-search-section";
import { Badge } from "@/components/ui/badge";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { toast } from "@/components/ui/toast";
import type { LlmModelItem, LlmOverview } from "@/types/api";
import { useSettingsData } from "@/pages/settings/use-settings-data";

export function LlmSection({ onLoaded }: { onLoaded: () => void }) {
  const { t } = useTranslation();
  const [overview, setOverview] = useState<LlmOverview | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<LlmModelItem | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<LlmModelItem | null>(null);
  const [busy, setBusy] = useState(false);

  const reload = useSettingsData("/settings/llm", setOverview);
  const models = overview?.models ?? [];

  const refresh = useCallback(async () => {
    try {
      await reload();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    }
  }, [reload]);

  const setActive = async (model: LlmModelItem | null) => {
    setBusy(true);
    try {
      const { data } = await api.put<LlmOverview>("/settings/llm/active", {
        model_id: model?.id ?? null,
      });
      setOverview(data);
      toast.add({
        title: model ? t("llm.activatedToast") : t("llm.disabledToast"),
        type: "success",
      });
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (model: LlmModelItem) => {
    setBusy(true);
    try {
      await api.delete(`/settings/llm/models/${model.id}`);
      toast.add({ title: t("llm.deletedToast"), type: "success" });
      await refresh();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setBusy(false);
    }
  };

  const openDialog = (model: LlmModelItem | null) => {
    setEditing(model);
    setDialogOpen(true);
  };

  return (
    <ModelSection
      id="llm"
      icon={Bot}
      title={t("llm.title")}
      description={t("llm.desc")}
      count={overview && models.length}
      emptyTitle={t("llm.emptyTitle")}
      emptyDescription={t("llm.emptyDesc")}
      addLabel={t("llm.add")}
      busy={busy}
      onAdd={() => openDialog(null)}
    >
      {models.length > 0 && (
        <div className="space-y-2.5">
          {models.map((item) => (
            <ModelCard
              key={item.id}
              name={item.model}
              active={item.is_active}
              busy={busy}
              onToggle={() => void setActive(item.is_active ? null : item)}
              onEdit={() => openDialog(item)}
              onDelete={() => setDeleteTarget(item)}
              badges={
                <>
                  <Badge variant="secondary" className="rounded-md text-[10.5px]">
                    {t(`llm.providers.${item.provider}`)}
                  </Badge>
                  <WebSearchBadge
                    provider={item.provider}
                    supported={overview?.web_search_providers ?? []}
                  />
                </>
              }
            >
              <div className="truncate font-mono text-[11px] text-muted-foreground">
                {item.base_url}
                {item.api_key_hint ? ` · ${item.api_key_hint}` : ""}
              </div>
              {(item.temperature != null ||
                item.top_p != null ||
                item.max_tokens != null ||
                item.timeout_seconds != null ||
                item.context_length != null) && (
                <div className="flex flex-wrap gap-1.5 pt-0.5 font-mono text-[10.5px] text-muted-foreground">
                  {item.temperature != null && (
                    <span className="rounded bg-muted/70 px-1.5 py-0.5">
                      temp={item.temperature}
                    </span>
                  )}
                  {item.top_p != null && (
                    <span className="rounded bg-muted/70 px-1.5 py-0.5">
                      top_p={item.top_p}
                    </span>
                  )}
                  {item.max_tokens != null && (
                    <span className="rounded bg-muted/70 px-1.5 py-0.5">
                      max_tokens={item.max_tokens}
                    </span>
                  )}
                  {item.timeout_seconds != null && (
                    <span className="rounded bg-muted/70 px-1.5 py-0.5">
                      timeout={item.timeout_seconds}s
                    </span>
                  )}
                  {item.context_length != null && (
                    <span className="rounded bg-muted/70 px-1.5 py-0.5">
                      context={item.context_length}
                    </span>
                  )}
                </div>
              )}
              {item.last_tested_at && (
                <div className="text-[11px] text-muted-foreground">
                  {t("llm.lastTested", {
                    time: dayjs(item.last_tested_at).format("YYYY-MM-DD HH:mm"),
                  })}
                </div>
              )}
            </ModelCard>
          ))}
        </div>
      )}

      {overview && (
        <WebSearchSection
          activeModel={models.find((item) => item.is_active) ?? null}
          onLoaded={onLoaded}
        />
      )}

      <LlmModelDialog
        open={dialogOpen}
        model={editing}
        webSearchProviders={overview?.web_search_providers ?? []}
        onOpenChange={setDialogOpen}
        onSaved={() => void refresh()}
      />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
        title={t("llm.deleteTitle")}
        description={t("llm.deleteDesc", { model: deleteTarget?.model ?? "" })}
        destructive
        onConfirm={() => {
          if (deleteTarget) void handleDelete(deleteTarget);
        }}
      />
    </ModelSection>
  );
}
