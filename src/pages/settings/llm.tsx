import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { Bot, Check, Pencil, Plus, Power, Trash2 } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { LlmModelDialog } from "@/components/settings/llm-model-dialog";
import { WebSearchBadge } from "@/components/settings/web-search-badge";
import { WebSearchSection } from "@/components/settings/web-search-section";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { toast } from "@/components/ui/toast";
import type { LlmModelItem, LlmOverview } from "@/types/api";
import { useSettingsData } from "./use-settings-data";

export default function LlmSettingsPage() {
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
    <div className="space-y-5">
      <div className="flex items-start justify-between gap-4 border-b border-border/60 pb-4">
        <div>
          <h2 className="text-base font-semibold">{t("llm.title")}</h2>
          <p className="mt-1 text-xs leading-5 text-muted-foreground">{t("llm.desc")}</p>
        </div>
        {models.length > 0 && (
          <Button className="shrink-0 rounded-xl" disabled={busy} onClick={() => openDialog(null)}>
            <Plus className="size-4" />
            {t("llm.add")}
          </Button>
        )}
      </div>

      {models.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-border/80 bg-card/50 px-6 py-12 text-center">
          <span className="mb-3 grid size-11 place-items-center rounded-2xl bg-primary/10 text-primary">
            <Bot className="size-5" />
          </span>
          <h3 className="text-sm font-semibold">{t("llm.emptyTitle")}</h3>
          <p className="mt-1.5 max-w-md text-xs leading-5 text-muted-foreground">
            {t("llm.emptyDesc")}
          </p>
          <Button className="mt-4 rounded-xl" onClick={() => openDialog(null)}>
            <Plus className="size-4" />
            {t("llm.add")}
          </Button>
        </div>
      ) : (
        <div className="space-y-2.5">
          {models.map((item) => (
            <div
              key={item.id}
              className={`flex flex-col gap-3 rounded-2xl border p-4 transition-colors sm:flex-row sm:items-center sm:justify-between ${
                item.is_active
                  ? "border-primary/40 bg-primary/[0.04]"
                  : "border-border/70 bg-card/70"
              }`}
            >
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="truncate font-mono text-sm font-semibold">{item.model}</span>
                  <Badge variant="secondary" className="rounded-md text-[10.5px]">
                    {t(`llm.providers.${item.provider}`)}
                  </Badge>
                  <WebSearchBadge
                    provider={item.provider}
                    supported={overview?.web_search_providers ?? []}
                  />
                  {item.is_active && (
                    <Badge className="rounded-md bg-primary/15 text-[10.5px] text-primary hover:bg-primary/15">
                      <Check className="mr-1 size-3" />
                      {t("llm.activeBadge")}
                    </Badge>
                  )}
                </div>
                <div className="truncate font-mono text-[11px] text-muted-foreground">
                  {item.base_url}
                  {item.api_key_hint ? ` · ${item.api_key_hint}` : ""}
                </div>
                {(item.temperature != null ||
                  item.top_p != null ||
                  item.max_tokens != null ||
                  item.timeout_seconds != null) && (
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
                  </div>
                )}
                {item.last_tested_at && (
                  <div className="text-[11px] text-muted-foreground">
                    {t("llm.lastTested", {
                      time: dayjs(item.last_tested_at).format("YYYY-MM-DD HH:mm"),
                    })}
                  </div>
                )}
              </div>

              <div className="flex shrink-0 items-center gap-1.5">
                {item.is_active ? (
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-8 rounded-xl text-xs"
                    disabled={busy}
                    onClick={() => void setActive(null)}
                  >
                    <Power className="size-3.5" />
                    {t("llm.disable")}
                  </Button>
                ) : (
                  <Button
                    size="sm"
                    variant="secondary"
                    className="h-8 rounded-xl text-xs"
                    disabled={busy}
                    onClick={() => void setActive(item)}
                  >
                    <Check className="size-3.5" />
                    {t("llm.useThis")}
                  </Button>
                )}
                <Button
                  size="icon-sm"
                  variant="ghost"
                  className="rounded-xl"
                  disabled={busy}
                  onClick={() => openDialog(item)}
                  aria-label={t("llm.edit")}
                >
                  <Pencil className="size-3.5" />
                </Button>
                <Button
                  size="icon-sm"
                  variant="ghost"
                  className="rounded-xl text-muted-foreground hover:text-destructive"
                  disabled={busy}
                  onClick={() => setDeleteTarget(item)}
                  aria-label={t("common.delete")}
                >
                  <Trash2 className="size-3.5" />
                </Button>
              </div>
            </div>
          ))}
        </div>
      )}

      {overview && (
        <WebSearchSection activeModel={models.find((item) => item.is_active) ?? null} />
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
    </div>
  );
}
