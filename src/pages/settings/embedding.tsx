import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { AlertCircle, CheckCircle2, RefreshCw } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import type { EmbeddingConfig, EmbeddingTestResponse, ReindexResponse } from "@/types/api";
import { useSettingsData } from "./use-settings-data";

export default function EmbeddingPage() {
  const { t } = useTranslation();
  const [embConfig, setEmbConfig] = useState<EmbeddingConfig | null>(null);
  const [baseUrl, setBaseUrl] = useState("https://openrouter.ai/api/v1");
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [model, setModel] = useState("openai/text-embedding-3-small");
  const [dimensions, setDimensions] = useState("");
  const [isEnabled, setIsEnabled] = useState(false);
  const [savingEmb, setSavingEmb] = useState(false);
  const [testingEmb, setTestingEmb] = useState(false);
  const [reindexing, setReindexing] = useState(false);
  const [embStatus, setEmbStatus] = useState<{ ok: boolean; text: string } | null>(null);

  const applyConfig = useCallback((config: EmbeddingConfig) => {
    setEmbConfig(config);
    setBaseUrl(config.base_url);
    setModel(config.model);
    setDimensions(config.dimensions ? String(config.dimensions) : "");
    setIsEnabled(config.is_enabled);
    setApiKeyInput("");
  }, []);
  const loadEmbedding = useSettingsData("/settings/embedding", applyConfig);

  const handleSaveEmbedding = async () => {
    setSavingEmb(true);
    setEmbStatus(null);
    try {
      const payload: Record<string, unknown> = {
        base_url: baseUrl.trim(),
        model: model.trim(),
        dimensions: dimensions.trim() ? Number(dimensions) : null,
        is_enabled: isEnabled,
      };
      if (apiKeyInput.trim()) {
        payload.api_key = apiKeyInput.trim();
      }
      const res = await api.put<EmbeddingConfig>("/settings/embedding", payload);
      setEmbConfig(res.data);
      setApiKeyInput("");
      setEmbStatus({
        ok: true,
        text: res.data.is_enabled ? t("settings.embSavedEnabled") : t("settings.embSavedDisabled"),
      });
    } catch (err) {
      setEmbStatus({ ok: false, text: getApiError(err, t("settings.embSaveFailed")) });
    } finally {
      setSavingEmb(false);
    }
  };

  const handleClearEmbeddingKey = async () => {
    try {
      const res = await api.put<EmbeddingConfig>("/settings/embedding", {
        base_url: baseUrl.trim(),
        api_key: "",
        model: model.trim(),
        dimensions: dimensions.trim() ? Number(dimensions) : null,
        is_enabled: false,
      });
      setEmbConfig(res.data);
      setIsEnabled(false);
      setEmbStatus({ ok: true, text: t("settings.embCleared") });
    } catch (err) {
      setEmbStatus({ ok: false, text: getApiError(err, t("settings.embClearFailed")) });
    }
  };

  const handleTestEmbedding = async () => {
    setTestingEmb(true);
    setEmbStatus(null);
    try {
      const res = await api.post<EmbeddingTestResponse>("/settings/embedding/test", {
        base_url: baseUrl.trim(),
        api_key: apiKeyInput.trim() || null,
        model: model.trim(),
        dimensions: dimensions.trim() ? Number(dimensions) : null,
        is_enabled: isEnabled,
      });
      setEmbStatus({
        ok: res.data.ok,
        text: res.data.latency_ms
          ? t("settings.embTestLatency", { message: res.data.message, ms: res.data.latency_ms })
          : res.data.message,
      });
    } catch (err) {
      setEmbStatus({ ok: false, text: getApiError(err, t("settings.embTestFailed")) });
    } finally {
      setTestingEmb(false);
    }
  };

  const handleReindex = async () => {
    setReindexing(true);
    setEmbStatus(null);
    try {
      const res = await api.post<ReindexResponse>("/settings/embedding/reindex");
      setEmbStatus({ ok: res.data.ok, text: res.data.message });
      await loadEmbedding();
    } catch (err) {
      setEmbStatus({ ok: false, text: getApiError(err, t("settings.embReindexFailed")) });
    } finally {
      setReindexing(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex items-start justify-between gap-4 border-b border-border/60 pb-4">
        <div>
          <h2 className="text-base font-semibold">{t("settings.embTitle")}</h2>
          <p className="mt-1 text-xs leading-5 text-muted-foreground">
            {t("settings.embDesc")}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2 pt-0.5">
          <span className="text-xs text-muted-foreground">
            {isEnabled ? t("settings.embEnabled") : t("settings.embDisabled")}
          </span>
          <Switch checked={isEnabled} onCheckedChange={setIsEnabled} />
        </div>
      </div>

      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-muted-foreground">{t("settings.embPresets")}</span>
          <Button
            type="button"
            variant="outline"
            size="xs"
            className="rounded-full"
            onClick={() => {
              setBaseUrl("https://openrouter.ai/api/v1");
              setModel("openai/text-embedding-3-small");
            }}
          >
            OpenRouter
          </Button>
          <Button
            type="button"
            variant="outline"
            size="xs"
            className="rounded-full"
            onClick={() => {
              setBaseUrl("https://api.openai.com/v1");
              setModel("text-embedding-3-small");
            }}
          >
            OpenAI
          </Button>
          <Button
            type="button"
            variant="outline"
            size="xs"
            className="rounded-full"
            onClick={() => {
              setBaseUrl("http://127.0.0.1:11434/v1");
              setModel("nomic-embed-text");
            }}
          >
            {t("settings.embOllamaLocal")}
          </Button>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label className="text-xs">{t("settings.embBaseUrl")}</Label>
            <Input
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="https://openrouter.ai/api/v1"
              className="h-9.5 rounded-xl bg-secondary"
            />
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs">{t("settings.embModel")}</Label>
            <Input
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder="openai/text-embedding-3-small"
              className="h-9.5 rounded-xl bg-secondary"
            />
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <Label className="text-xs">{t("settings.embApiKeyLabel")}</Label>
              {embConfig?.has_api_key && (
                <span className="truncate text-[11px] text-muted-foreground">
                  {t("settings.embApiKeyStored", { masked: embConfig.api_key_masked })}
                </span>
              )}
            </div>
            <Input
              type="password"
              value={apiKeyInput}
              onChange={(e) => setApiKeyInput(e.target.value)}
              placeholder={
                embConfig?.has_api_key
                  ? t("settings.embApiKeyKeepPlaceholder")
                  : t("settings.embApiKeyNewPlaceholder")
              }
              className="h-9.5 rounded-xl bg-secondary"
            />
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs">{t("settings.embDimensionsLabel")}</Label>
            <Input
              type="number"
              value={dimensions}
              onChange={(e) => setDimensions(e.target.value)}
              placeholder={t("settings.embDimensionsPlaceholder")}
              className="h-9.5 rounded-xl bg-secondary"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-2">
          <Button
            className="rounded-xl"
            disabled={savingEmb}
            onClick={() => void handleSaveEmbedding()}
          >
            {savingEmb ? t("common.saving") : t("settings.embSaveConfig")}
          </Button>
          <Button
            variant="outline"
            className="rounded-xl"
            disabled={testingEmb}
            onClick={() => void handleTestEmbedding()}
          >
            {testingEmb ? t("settings.embTesting") : t("settings.embTestConn")}
          </Button>
          <Button
            variant="secondary"
            className="rounded-xl"
            disabled={reindexing}
            onClick={() => void handleReindex()}
          >
            <RefreshCw className={`size-3.5 ${reindexing ? "animate-spin" : ""}`} />
            {reindexing ? t("settings.embReindexing") : t("settings.embReindex")}
          </Button>
          {embConfig?.has_api_key && (
            <Button
              variant="ghost"
              size="sm"
              className="rounded-xl text-muted-foreground hover:text-destructive sm:ml-auto"
              onClick={() => void handleClearEmbeddingKey()}
            >
              {t("settings.embClearKey")}
            </Button>
          )}
        </div>

        {embStatus && (
          <Alert
            variant={embStatus.ok ? "default" : "destructive"}
            className={
              embStatus.ok
                ? "rounded-xl border-emerald-500/20 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                : "rounded-xl border-destructive/25 bg-destructive/8"
            }
          >
            {embStatus.ok ? (
              <CheckCircle2 className="size-4" />
            ) : (
              <AlertCircle className="size-4" />
            )}
            <AlertDescription
              className={`text-xs ${
                embStatus.ok ? "text-emerald-700 dark:text-emerald-300" : ""
              }`}
            >
              {embStatus.text}
            </AlertDescription>
          </Alert>
        )}

        <div className="flex flex-wrap items-center gap-4 border-t border-border/60 pt-3.5 text-xs text-muted-foreground">
          <span>
            {t("settings.embIndexedCount", { count: embConfig?.indexed_count ?? 0 })}
          </span>
          {embConfig?.last_indexed_at && (
            <span>
              {t("settings.embLastReindex", {
                time: dayjs(embConfig.last_indexed_at).format("YYYY-MM-DD HH:mm"),
              })}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
