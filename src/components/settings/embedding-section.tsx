import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import { useTranslation } from "react-i18next";
import { Sparkles } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { EmbeddingModelDialog } from "@/components/settings/embedding-model-dialog";
import { ModelCard, ModelSection } from "@/components/settings/model-section";
import { Badge } from "@/components/ui/badge";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { toast } from "@/components/ui/toast";
import type { EmbeddingModel, EmbeddingOverview } from "@/types/api";
import { useSettingsData } from "@/pages/settings/use-settings-data";

export function EmbeddingSection({ onLoaded }: { onLoaded: () => void }) {
  const { t } = useTranslation();
  const [overview, setOverview] = useState<EmbeddingOverview | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<EmbeddingModel | null>(null);
  const [switchTarget, setSwitchTarget] = useState<EmbeddingModel | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<EmbeddingModel | null>(null);
  const [busy, setBusy] = useState(false);
  const reload = useSettingsData("/settings/embedding", setOverview);

  const loaded = overview !== null;
  useEffect(() => {
    if (loaded) onLoaded();
  }, [loaded, onLoaded]);

  const models = overview?.models ?? [];
  const active = models.find((m) => m.is_active) ?? null;
  const total = overview?.indexable_count ?? 0;
  const missing = Math.max(0, total - (overview?.indexed_count ?? 0));

  const refresh = useCallback(async () => {
    try {
      await reload();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    }
  }, [reload]);

  const setActive = async (model: EmbeddingModel | null) => {
    setBusy(true);
    try {
      const { data } = await api.put<EmbeddingOverview>("/settings/embedding/active", {
        model_id: model?.id ?? null,
      });
      setOverview(data);
      toast.add({
        title: t(model ? "embedding.turnedOn" : "embedding.turnedOff"),
        type: "success",
      });
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (model: EmbeddingModel) => {
    setBusy(true);
    try {
      await api.delete(`/settings/embedding/models/${model.id}`);
      toast.add({ title: t("embedding.deletedToast"), type: "success" });
      await refresh();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setBusy(false);
    }
  };

  const openDialog = (model: EmbeddingModel | null) => {
    setEditing(model);
    setDialogOpen(true);
  };

  return (
    <ModelSection
      id="embedding"
      icon={Sparkles}
      title={t("embedding.title")}
      description={t("embedding.desc")}
      count={overview && models.length}
      emptyTitle={t("embedding.emptyTitle")}
      emptyDescription={t("embedding.emptyDesc")}
      addLabel={t("embedding.add")}
      busy={busy}
      onAdd={() => openDialog(null)}
    >
      {models.length > 0 && !active && (
        <p className="text-xs leading-5 text-muted-foreground">{t("embedding.offHint")}</p>
      )}
      {active && missing > 0 && (
        <p className="text-xs leading-5 text-muted-foreground">
          {t("embedding.indexMissing", { missing })}{" "}
          <Link to="/settings/automation" className="text-primary hover:underline">
            {t("embedding.viewProgress")}
          </Link>
        </p>
      )}

      {models.length > 0 && (
        <div className="space-y-2.5">
          {models.map((m) => (
            <ModelCard
              key={m.id}
              name={m.model}
              active={m.is_active}
              busy={busy}
              onToggle={() => (m.is_active ? void setActive(null) : setSwitchTarget(m))}
              onEdit={() => openDialog(m)}
              onDelete={() => setDeleteTarget(m)}
              badges={
                <Badge variant="secondary" className="rounded-md text-[10.5px]">
                  {t(`embedding.${m.provider}`)}
                </Badge>
              }
            >
              <div className="truncate font-mono text-[11px] text-muted-foreground">
                {[
                  m.base_url,
                  m.api_key_masked ?? t("embedding.noKey"),
                  m.dimensions && t("embedding.dimensionsValue", { dimensions: m.dimensions }),
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </div>
            </ModelCard>
          ))}
        </div>
      )}

      <EmbeddingModelDialog
        open={dialogOpen}
        model={editing}
        onOpenChange={setDialogOpen}
        onSaved={() => void refresh()}
      />
      <ConfirmDialog
        open={switchTarget !== null}
        onOpenChange={(open) => !open && setSwitchTarget(null)}
        title={t("embedding.switchTitle", { model: switchTarget?.model })}
        description={t("embedding.switchDesc", { total })}
        confirmLabel={t("embedding.switchConfirm")}
        onConfirm={() => {
          if (switchTarget) void setActive(switchTarget);
        }}
      />
      <ConfirmDialog
        open={deleteTarget !== null}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title={t("embedding.deleteTitle", { model: deleteTarget?.model })}
        description={t(
          deleteTarget?.is_active ? "embedding.deleteActiveDesc" : "embedding.deleteDesc",
        )}
        confirmLabel={t("common.delete")}
        destructive
        onConfirm={() => {
          if (deleteTarget) void handleDelete(deleteTarget);
        }}
      />
    </ModelSection>
  );
}
