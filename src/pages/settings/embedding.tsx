import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { Pencil, Plus, RefreshCw, Sparkles, Trash2 } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { EmbeddingModelDialog } from "@/components/settings/embedding-model-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Progress } from "@/components/ui/progress";
import { toast } from "@/components/ui/toast";
import type { EmbeddingModel, EmbeddingOverview, ReindexResponse } from "@/types/api";
import { useSettingsData } from "./use-settings-data";

// Items per request while indexing: small enough to show progress and stay below proxy timeouts.
const INDEX_STEP = 20;

export default function EmbeddingPage() {
  const { t } = useTranslation();
  const [overview, setOverview] = useState<EmbeddingOverview | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<EmbeddingModel | null>(null);
  const [switchTarget, setSwitchTarget] = useState<EmbeddingModel | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<EmbeddingModel | null>(null);
  const [saving, setSaving] = useState(false);
  // Items handled so far while the index is being built.
  const [progress, setProgress] = useState<number | null>(null);
  const leaving = useRef<AbortController | null>(null);

  const reload = useSettingsData("/settings/embedding", setOverview);

  useEffect(() => {
    const controller = new AbortController();
    leaving.current = controller;
    return () => controller.abort();
  }, []);

  const models = overview?.models ?? [];
  const active = models.find((m) => m.is_active) ?? null;
  const total = overview?.indexable_count ?? 0;
  const missing = Math.max(0, total - (overview?.indexed_count ?? 0));
  const busy = saving || progress !== null;

  const refresh = useCallback(async () => {
    try {
      await reload();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    }
  }, [reload]);

  const buildIndex = async () => {
    const signal = leaving.current?.signal;
    let cursor: string | null = null;
    let done = 0;
    let failed = 0;
    let reason: string | null = null;
    let stopped = false;
    setProgress(0);
    try {
      do {
        const { data }: { data: ReindexResponse } = await api.post<ReindexResponse>(
          "/settings/embedding/reindex",
          null,
          { params: { limit: INDEX_STEP, cursor: cursor ?? undefined }, signal },
        );
        done += data.indexed_notes + data.indexed_memories + data.indexed_documents + data.skipped + data.errors;
        failed += data.errors;
        reason = data.error ?? reason;
        stopped = data.stopped;
        cursor = data.next_cursor;
        setProgress(done);
      } while (cursor && !signal?.aborted);
      toast.add(
        stopped
          ? { title: t("embedding.indexStopped", { reason }), type: "error" }
          : failed > 0
            ? { title: t("embedding.indexFailed", { failed, reason }), type: "error" }
            : { title: t("embedding.indexDone"), type: "success" },
      );
    } catch (err) {
      if (signal?.aborted) return;
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setProgress(null);
      if (!signal?.aborted) await refresh();
    }
  };

  const setActive = async (model: EmbeddingModel | null) => {
    setSaving(true);
    try {
      const { data } = await api.put<EmbeddingOverview>("/settings/embedding/active", {
        model_id: model?.id ?? null,
      });
      setOverview(data);
      if (!model) toast.add({ title: t("embedding.turnedOff"), type: "success" });
      return data;
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
      return null;
    } finally {
      setSaving(false);
    }
  };

  const handleSwitch = async (model: EmbeddingModel) => {
    const data = await setActive(model);
    if (data && data.indexed_count < data.indexable_count) await buildIndex();
  };

  const handleDelete = async (model: EmbeddingModel) => {
    setSaving(true);
    try {
      await api.delete(`/settings/embedding/models/${model.id}`);
      toast.add({ title: t("embedding.deletedToast"), type: "success" });
      await refresh();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setSaving(false);
    }
  };

  const openDialog = (model: EmbeddingModel | null) => {
    setEditing(model);
    setDialogOpen(true);
  };

  return (
    <div className="space-y-5">
      <div className="flex items-start justify-between gap-4 border-b border-border/60 pb-4">
        <div>
          <h2 className="text-base font-semibold">{t("embedding.title")}</h2>
          <p className="mt-1 text-xs leading-5 text-muted-foreground">{t("embedding.desc")}</p>
        </div>
        {models.length > 0 && (
          <Button className="shrink-0 rounded-xl" disabled={busy} onClick={() => openDialog(null)}>
            <Plus className="size-4" />
            {t("embedding.add")}
          </Button>
        )}
      </div>

      {overview && models.length === 0 && (
        <div className="flex flex-col items-center gap-3 rounded-2xl border border-dashed border-border px-6 py-12 text-center">
          <Sparkles className="size-6 text-primary" />
          <div className="space-y-1">
            <p className="text-sm font-medium">{t("embedding.emptyTitle")}</p>
            <p className="text-xs leading-5 text-muted-foreground">{t("embedding.emptyDesc")}</p>
          </div>
          <Button className="rounded-xl" onClick={() => openDialog(null)}>
            <Plus className="size-4" />
            {t("embedding.add")}
          </Button>
        </div>
      )}

      {models.length > 0 && (
        <div className="rounded-2xl border border-border/70 bg-card/80 p-3.5">
          {active ? (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0 flex-1 basis-56 space-y-0.5">
                  <p className="text-[13px] font-medium tabular-nums">
                    {progress !== null
                      ? t("embedding.indexing", { done: Math.min(progress, total), total })
                      : t("embedding.indexed", { indexed: overview?.indexed_count, total })}
                  </p>
                  <p className="text-xs leading-5 text-muted-foreground">
                    {progress !== null
                      ? t("embedding.indexingHint")
                      : missing > 0
                        ? t("embedding.indexMissing", { missing })
                        : t("embedding.indexComplete")}
                    {progress === null &&
                      active.last_indexed_at &&
                      ` ${t("embedding.lastIndexed", {
                        time: dayjs(active.last_indexed_at).format("YYYY-MM-DD HH:mm"),
                      })}`}
                  </p>
                </div>
                <Button
                  variant={missing > 0 ? "default" : "outline"}
                  className="rounded-xl"
                  disabled={busy || total === 0}
                  onClick={() => void buildIndex()}
                >
                  <RefreshCw className={`size-3.5 ${progress !== null ? "animate-spin" : ""}`} />
                  {t(missing > 0 ? "embedding.buildIndex" : "embedding.checkIndex")}
                </Button>
              </div>
              {progress !== null && total > 0 && (
                <Progress
                  aria-label={t("embedding.buildIndex")}
                  value={Math.min(100, (progress / total) * 100)}
                />
              )}
            </div>
          ) : (
            <p className="text-xs leading-5 text-muted-foreground">{t("embedding.offHint")}</p>
          )}
        </div>
      )}

      {models.length > 0 && (
        <ul className="space-y-2.5">
          {models.map((m) => (
            <li
              key={m.id}
              className={`flex flex-wrap items-center justify-between gap-x-4 gap-y-2.5 rounded-2xl border bg-card/80 p-3.5 ${
                m.is_active ? "border-primary/40" : "border-border/70"
              }`}
            >
              <div className="min-w-0 flex-1 basis-56 space-y-1">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="text-[13.5px] font-medium break-all">{m.model}</span>
                  {m.is_active && <Badge>{t("embedding.inUse")}</Badge>}
                </div>
                <p className="text-xs leading-5 break-all text-muted-foreground">
                  {[
                    m.provider === "custom" ? m.base_url : t(`embedding.${m.provider}`),
                    m.api_key_masked ?? t("embedding.noKey"),
                    m.dimensions && t("embedding.dimensionsValue", { dimensions: m.dimensions }),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-1">
                <Button
                  variant="outline"
                  size="sm"
                  className="rounded-lg"
                  disabled={busy}
                  onClick={() => (m.is_active ? void setActive(null) : setSwitchTarget(m))}
                >
                  {t(m.is_active ? "embedding.stop" : "embedding.use")}
                </Button>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  aria-label={t("embedding.editTitle")}
                  disabled={busy}
                  onClick={() => openDialog(m)}
                >
                  <Pencil className="size-3.5" />
                </Button>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  className="hover:text-destructive"
                  aria-label={t("common.delete")}
                  disabled={busy}
                  onClick={() => setDeleteTarget(m)}
                >
                  <Trash2 className="size-3.5" />
                </Button>
              </div>
            </li>
          ))}
        </ul>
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
          if (switchTarget) void handleSwitch(switchTarget);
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
    </div>
  );
}
