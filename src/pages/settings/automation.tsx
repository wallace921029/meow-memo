import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import { AlertCircle, Bot, FolderTree, LoaderCircle, RefreshCw, Sparkles, Zap } from "lucide-react";
import dayjs from "dayjs";
import { api, getApiError } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Switch } from "@/components/ui/switch";
import { toast } from "@/components/ui/toast";
import { HeldSources } from "@/components/wiki/held-sources";
import { WikiWorkbenchDialog } from "@/components/wiki/wiki-workbench-dialog";
import { describeCompiling } from "@/lib/wiki-automation";
import type { AutomationStatus } from "@/types/api";
import { useSettingsData } from "./use-settings-data";

const SAVING_KEYS = {
  auto_embedding: "embedding",
  auto_wiki_compile: "wiki",
  auto_wiki_organize: "organize",
} as const;

const clock = (time: string) => dayjs(time).format("HH:mm");

function WorkerError({
  message,
  next,
  disabled,
  onRetry,
}: {
  message: string;
  /** What happens without the user. */
  next: string | null;
  disabled: boolean;
  onRetry: () => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex items-start gap-2 rounded-xl bg-destructive/10 px-3 py-2 text-xs text-destructive">
      <AlertCircle className="mt-0.5 size-3.5 shrink-0" />
      <div className="min-w-0 flex-1 space-y-1">
        <p className="break-all">{message}</p>
        {next && <p className="text-muted-foreground">{next}</p>}
      </div>
      <Button
        size="sm"
        variant="outline"
        className="h-7 shrink-0 rounded-[9px] px-2.5 text-xs text-foreground"
        disabled={disabled}
        onClick={onRetry}
      >
        {t("automation.retryNow")}
      </Button>
    </div>
  );
}

export default function AutomationSettingsPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [statusData, setStatusData] = useState<AutomationStatus | null>(null);
  const [savingKey, setSavingKey] = useState<"embedding" | "wiki" | "organize" | null>(null);
  const [wikiOpen, setWikiOpen] = useState(false);

  const reload = useSettingsData("/wiki/automation", setStatusData);

  const refresh = useCallback(async () => {
    try {
      await reload();
    } catch {
      // silent background poll
    }
  }, [reload]);

  // Live poll while background gradual workers are actively processing items
  const activeRunning = Boolean(statusData?.embedding_running || statusData?.wiki_running);
  useEffect(() => {
    if (!activeRunning) return;
    const timer = window.setInterval(() => {
      void refresh();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [activeRunning, refresh]);

  const toggleSwitch = async (field: keyof typeof SAVING_KEYS, checked: boolean) => {
    setSavingKey(SAVING_KEYS[field]);
    try {
      await api.put("/wiki/config", { [field]: checked });
      toast.add({
        title: checked ? t("automation.enabledToast") : t("automation.disabledToast"),
        type: "success",
      });
      await reload();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setSavingKey(null);
    }
  };

  const retryWiki = async () => {
    setSavingKey("wiki");
    try {
      // Turning it on again, even if it is on, puts failed items back in the queue.
      await api.put("/wiki/config", { auto_wiki_compile: true });
      await reload();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setSavingKey(null);
    }
  };

  const computeVectors = async () => {
    setSavingKey("embedding");
    try {
      await api.post("/settings/embedding/catch-up");
      await reload();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setSavingKey(null);
    }
  };

  const embPct =
    statusData && statusData.embedding_total_count > 0
      ? Math.round((statusData.embedding_indexed_count / statusData.embedding_total_count) * 100)
      : 0;

  const wikiTotalDocs =
    (statusData?.wiki_compiled_docs ?? 0) + (statusData?.wiki_uncompiled_docs ?? 0);
  const wikiPct =
    wikiTotalDocs > 0 ? Math.round(((statusData?.wiki_compiled_docs ?? 0) / wikiTotalDocs) * 100) : 0;

  return (
    <div className="space-y-5">
      <div className="flex items-start justify-between gap-4 border-b border-border/60 pb-4">
        <div>
          <h2 className="flex items-center gap-2 text-base font-semibold">
            <Zap className="size-4 text-primary" />
            {t("automation.title")}
          </h2>
          <p className="mt-1 text-xs leading-5 text-muted-foreground">{t("automation.desc")}</p>
        </div>
        <Button
          size="icon-sm"
          variant="ghost"
          className="shrink-0 rounded-xl text-muted-foreground"
          onClick={() => void refresh()}
          aria-label={t("common.refresh")}
        >
          <RefreshCw className={`size-4 ${activeRunning ? "animate-spin text-primary" : ""}`} />
        </Button>
      </div>

      {statusData && (
        <div className="space-y-4">
          {/* Card 1: Auto Embedding */}
          <section className="space-y-3.5 rounded-2xl border border-border/70 bg-card/70 p-4 sm:p-5">
            <div className="flex items-start justify-between gap-4">
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Sparkles className="size-4 text-cyan-600 dark:text-cyan-400" />
                  <h3 className="text-sm font-semibold">{t("automation.autoEmbeddingTitle")}</h3>
                  {statusData.has_active_embedding && statusData.active_embedding_model ? (
                    <Badge variant="secondary" className="rounded-md font-mono text-[10.5px]">
                      {t("automation.modelActive", { model: statusData.active_embedding_model })}
                    </Badge>
                  ) : (
                    <Badge variant="outline" className="rounded-md text-[10.5px] text-amber-600">
                      {t("automation.modelMissing")}
                    </Badge>
                  )}
                </div>
                <p className="text-xs leading-5 text-muted-foreground">
                  {t("automation.autoEmbeddingDesc")}
                </p>
              </div>
              <Switch
                checked={statusData.auto_embedding}
                disabled={savingKey === "embedding"}
                onCheckedChange={(checked) => void toggleSwitch("auto_embedding", checked)}
                aria-label={t("automation.autoEmbeddingTitle")}
              />
            </div>

            <div className="space-y-1.5 rounded-xl bg-secondary/50 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-medium text-foreground/85">
                  {t("automation.embeddingProgress", {
                    done: statusData.embedding_indexed_count,
                    total: statusData.embedding_total_count,
                  })}
                </span>
                {statusData.embedding_running && (
                  <span className="inline-flex items-center gap-1.5 text-[11.5px] font-medium text-primary">
                    <LoaderCircle className="size-3.5 animate-spin" />
                    {t("automation.embeddingRunning")}
                  </span>
                )}
              </div>
              <Progress value={embPct} className="h-1.5" />
            </div>

            {statusData.embedding_last_error && !statusData.embedding_running && (
              <WorkerError
                message={statusData.embedding_last_error}
                next={
                  statusData.embedding_retry_at &&
                  t("automation.retryAt", { time: clock(statusData.embedding_retry_at) })
                }
                disabled={savingKey === "embedding"}
                onRetry={() => void computeVectors()}
              />
            )}

            {!statusData.has_active_embedding ? (
              <Button
                size="sm"
                variant="outline"
                className="h-8 rounded-xl text-xs"
                onClick={() => navigate("/settings/ai#embedding")}
              >
                {t("automation.goConfigureEmbedding")}
              </Button>
            ) : (
              !statusData.auto_embedding &&
              !statusData.embedding_running &&
              !statusData.embedding_last_error &&
              statusData.embedding_indexed_count < statusData.embedding_total_count && (
                <Button
                  size="sm"
                  variant="outline"
                  className="h-8 rounded-xl text-xs"
                  disabled={savingKey === "embedding"}
                  onClick={() => void computeVectors()}
                >
                  <Sparkles className="size-3.5" />
                  {t("automation.manualEmbedding")}
                </Button>
              )
            )}
          </section>

          {/* Card 2: Auto LLM Wiki */}
          <section className="space-y-3.5 rounded-2xl border border-border/70 bg-card/70 p-4 sm:p-5">
            <div className="flex items-start justify-between gap-4">
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Bot className="size-4 text-violet-600 dark:text-violet-400" />
                  <h3 className="text-sm font-semibold">{t("automation.autoWikiTitle")}</h3>
                  {statusData.has_active_llm && statusData.active_llm_model ? (
                    <Badge variant="secondary" className="rounded-md font-mono text-[10.5px]">
                      {t("automation.modelActive", { model: statusData.active_llm_model })}
                    </Badge>
                  ) : (
                    <Badge variant="outline" className="rounded-md text-[10.5px] text-amber-600">
                      {t("automation.modelMissing")}
                    </Badge>
                  )}
                </div>
                <p className="text-xs leading-5 text-muted-foreground">
                  {t("automation.autoWikiDesc")}
                </p>
              </div>
              <Switch
                checked={statusData.auto_wiki_compile}
                disabled={savingKey === "wiki"}
                onCheckedChange={(checked) => void toggleSwitch("auto_wiki_compile", checked)}
                aria-label={t("automation.autoWikiTitle")}
              />
            </div>

            <div className="space-y-1.5 rounded-xl bg-secondary/50 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-medium text-foreground/85">
                  {t("automation.wikiProgress", {
                    done: statusData.wiki_compiled_docs,
                    pending: statusData.wiki_uncompiled_docs,
                  })}
                </span>
                {statusData.wiki_running && (
                  <span className="inline-flex items-center gap-1.5 text-[11.5px] font-medium text-primary">
                    <LoaderCircle className="size-3.5 animate-spin" />
                    {describeCompiling(t, statusData)}
                  </span>
                )}
              </div>
              <Progress value={wikiPct} className="h-1.5" />
            </div>

            <HeldSources
              status={statusData}
              onDecided={(status) => {
                setStatusData(status);
                // The worker begins a moment later.
                window.setTimeout(() => void refresh(), 1000);
              }}
            />

            {statusData.wiki_last_error && (
              <WorkerError
                message={statusData.wiki_last_error}
                next={
                  statusData.wiki_retry_at
                    ? t("automation.retryAt", { time: clock(statusData.wiki_retry_at) })
                    : t("automation.wikiGivenUp", { count: statusData.wiki_failed_count })
                }
                disabled={savingKey === "wiki"}
                onRetry={() => void retryWiki()}
              />
            )}

            {(!statusData.has_active_llm || !statusData.auto_wiki_compile) && (
              <div className="flex flex-wrap gap-2">
                {!statusData.has_active_llm ? (
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-8 rounded-xl text-xs"
                    onClick={() => navigate("/settings/ai")}
                  >
                    {t("automation.goConfigureLlm")}
                  </Button>
                ) : (
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-8 rounded-xl text-xs"
                    onClick={() => setWikiOpen(true)}
                  >
                    <Sparkles className="size-3.5" />
                    {t("automation.manualWiki")}
                  </Button>
                )}
              </div>
            )}
          </section>

          {/* Card 3: Daily topic sorting */}
          <section className="space-y-3.5 rounded-2xl border border-border/70 bg-card/70 p-4 sm:p-5">
            <div className="flex items-start justify-between gap-4">
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <FolderTree className="size-4 text-emerald-600 dark:text-emerald-400" />
                  <h3 className="text-sm font-semibold">{t("automation.organizeTitle")}</h3>
                  {!statusData.has_active_llm && (
                    <Badge variant="outline" className="rounded-md text-[10.5px] text-amber-600">
                      {t("automation.modelMissing")}
                    </Badge>
                  )}
                </div>
                <p className="text-xs leading-5 text-muted-foreground">
                  {t("automation.organizeDesc")}
                </p>
                <p className="text-[11.5px] text-muted-foreground/80">
                  {statusData.wiki_organized_at
                    ? t("automation.organizeLast", {
                        time: dayjs(statusData.wiki_organized_at).format("YYYY-MM-DD HH:mm"),
                      })
                    : t("automation.organizeNever")}
                </p>
              </div>
              <Switch
                checked={statusData.auto_wiki_organize}
                disabled={savingKey === "organize"}
                onCheckedChange={(checked) => void toggleSwitch("auto_wiki_organize", checked)}
                aria-label={t("automation.organizeTitle")}
              />
            </div>
          </section>
        </div>
      )}

      <WikiWorkbenchDialog
        open={wikiOpen}
        onOpenChange={setWikiOpen}
        initialTab="compile"
        onWikiMutated={() => void refresh()}
      />
    </div>
  );
}
