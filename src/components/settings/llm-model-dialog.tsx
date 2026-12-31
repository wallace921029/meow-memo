import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  ChevronDown,
  ExternalLink,
  LoaderCircle,
  RefreshCw,
  Search,
  SlidersHorizontal,
} from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { AutoHeight } from "@/components/ui/auto-height";
import { Button } from "@/components/ui/button";
import {
  ResponsiveModal,
  ResponsiveModalBody,
  ResponsiveModalDescription,
  ResponsiveModalFooter,
  ResponsiveModalForm,
  ResponsiveModalHeader,
  ResponsiveModalTitle,
} from "@/components/ui/responsive-modal";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toast";
import type {
  LlmModelItem,
  LlmProvider,
  LlmRemoteModelItem,
  LlmRemoteModelsResponse,
  LlmTestResponse,
} from "@/types/api";
import { BAILIAN_REGIONS, LLM_PROVIDER_IDS, LLM_PROVIDERS } from "./llm-providers";
import { WebSearchBadge } from "./web-search-badge";

const FIELD = "h-9.5 w-full rounded-xl bg-secondary";

interface LlmModelDialogProps {
  open: boolean;
  model: LlmModelItem | null;
  webSearchProviders: LlmProvider[];
  onOpenChange: (open: boolean) => void;
  onSaved: () => void;
}

export function LlmModelDialog({
  open,
  model,
  webSearchProviders,
  onOpenChange,
  onSaved,
}: LlmModelDialogProps) {
  return (
    <ResponsiveModal
      open={open}
      onOpenChange={onOpenChange}
      mobileVariant="sheet"
      desktopClassName="sm:max-w-md"
    >
      <LlmModelForm
        key={model?.id ?? "new"}
        saved={model}
        webSearchProviders={webSearchProviders}
        onClose={() => onOpenChange(false)}
        onSaved={onSaved}
      />
    </ResponsiveModal>
  );
}

/** Has the size of the list, so that nothing jumps when the models arrive. */
function ModelListSkeleton() {
  return (
    <div
      aria-hidden
      className="mt-2 overflow-hidden rounded-xl border border-border/70 bg-secondary/45 animate-in fade-in-0 duration-300"
    >
      <div className="flex h-7.5 items-center border-b border-border/60 bg-background/60 px-2.5">
        <Skeleton className="h-3 w-24 bg-foreground/12" />
      </div>
      <div className="h-44 space-y-3.5 overflow-hidden px-3.5 pt-3.5">
        {["w-3/5", "w-2/5", "w-1/2", "w-3/4", "w-2/5"].map((width, index) => (
          <div key={index} className="space-y-1.5">
            <Skeleton className={`h-3 bg-foreground/12 ${width}`} />
            <Skeleton className="h-2.5 w-1/3 bg-foreground/8" />
          </div>
        ))}
      </div>
    </div>
  );
}

function LlmModelForm({
  saved,
  webSearchProviders,
  onClose,
  onSaved,
}: {
  saved: LlmModelItem | null;
  webSearchProviders: LlmProvider[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useTranslation();
  const [provider, setProvider] = useState<LlmProvider>(saved?.provider ?? "openrouter");
  const [region, setRegion] = useState<string>(
    saved?.provider === "bailian" ? saved.base_url : BAILIAN_REGIONS[0].url,
  );
  const [customUrl, setCustomUrl] = useState(saved?.provider === "custom" ? saved.base_url : "");
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState(saved?.model ?? "");

  // Dynamic /models discovery state
  const [remoteModels, setRemoteModels] = useState<LlmRemoteModelItem[]>([]);
  // Starts with the placeholder if the list is fetched right away, see the effect below.
  const [fetchingModels, setFetchingModels] = useState(
    !saved || saved.provider === "openrouter" || saved.has_api_key,
  );
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [modelSearch, setModelSearch] = useState("");
  // A list that arrives after the provider was changed belongs to the former one.
  const latestFetch = useRef(0);

  // Optional advanced parameters
  const [temperature, setTemperature] = useState(
    saved?.temperature != null ? String(saved.temperature) : "",
  );
  const [topP, setTopP] = useState(saved?.top_p != null ? String(saved.top_p) : "");
  const [maxTokens, setMaxTokens] = useState(
    saved?.max_tokens != null ? String(saved.max_tokens) : "",
  );
  const [timeoutSeconds, setTimeoutSeconds] = useState(
    saved?.timeout_seconds != null ? String(saved.timeout_seconds) : "",
  );
  const [advancedOpen, setAdvancedOpen] = useState(
    () =>
      saved !== null &&
      (saved.temperature != null ||
        saved.top_p != null ||
        saved.max_tokens != null ||
        saved.timeout_seconds != null),
  );
  const [busy, setBusy] = useState<"save" | "test" | null>(null);
  const [testResult, setTestResult] = useState<{ ok: boolean; text: string } | null>(null);

  const preset = provider === "custom" ? null : LLM_PROVIDERS[provider];
  const baseUrl =
    provider === "bailian" ? region : provider === "custom" ? customUrl.trim() : undefined;
  const keepsKey =
    saved !== null &&
    saved.has_api_key &&
    saved.provider === provider &&
    (baseUrl === undefined || baseUrl.replace(/\/+$/, "") === saved.base_url);

  const fetchModels = useCallback(
    async (opts?: { silent?: boolean }) => {
      if (provider === "custom" && !customUrl.trim()) return;
      const id = ++latestFetch.current;
      setFetchingModels(true);
      setFetchError(null);
      try {
        const { data } = await api.post<LlmRemoteModelsResponse>("/settings/llm/remote-models", {
          model_id: saved?.id ?? null,
          provider,
          base_url: baseUrl || null,
          api_key: apiKey.trim() || null,
        });
        if (id !== latestFetch.current) return;
        if (data.ok) {
          setRemoteModels(data.models);
          if (!data.models.length && !opts?.silent) {
            setFetchError(t("llm.noMatchingModels"));
          }
        } else if (!opts?.silent) {
          setFetchError(data.error || "Failed to fetch /models");
        }
      } catch (err) {
        if (!opts?.silent && id === latestFetch.current) setFetchError(getApiError(err));
      } finally {
        if (id === latestFetch.current) setFetchingModels(false);
      }
    },
    [provider, baseUrl, customUrl, apiKey, saved?.id, t],
  );

  // Auto-fetch live model catalog on OpenRouter (public /models) or when editing with a saved key
  useEffect(() => {
    if (provider === "openrouter" || keepsKey) {
      void fetchModels({ silent: true });
    }
    // Only auto-trigger when provider/region changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [provider, region]);

  const handleProviderChange = (next: LlmProvider) => {
    if (next === provider) return;
    latestFetch.current += 1;
    setFetchingModels(false);
    setProvider(next);
    setRemoteModels([]);
    setFetchError(null);
    setModelSearch("");
    setTestResult(null);
    setModel("");
  };

  const filteredModels = useMemo(() => {
    const q = modelSearch.trim().toLowerCase();
    if (!q) return remoteModels.slice(0, 80);
    return remoteModels
      .filter(
        (m) =>
          m.id.toLowerCase().includes(q) || (m.name && m.name.toLowerCase().includes(q)),
      )
      .slice(0, 80);
  }, [remoteModels, modelSearch]);

  const buildPayload = () => {
    const parseNum = (v: string) => {
      const trimmed = v.trim();
      if (!trimmed) return null;
      const n = Number(trimmed);
      return Number.isFinite(n) ? n : null;
    };
    const parseIntVal = (v: string) => {
      const n = parseNum(v);
      return n === null ? null : Math.round(n);
    };
    return {
      provider,
      base_url: baseUrl || null,
      api_key: apiKey.trim() || null,
      model: model.trim(),
      temperature: preset?.fixedSampling ? null : parseNum(temperature),
      top_p: preset?.fixedSampling ? null : parseNum(topP),
      max_tokens: parseIntVal(maxTokens),
      timeout_seconds: parseIntVal(timeoutSeconds),
    };
  };

  const handleTest = async () => {
    if (!model.trim()) return;
    setBusy("test");
    setTestResult(null);
    try {
      const { data } = await api.post<LlmTestResponse>("/settings/llm/test", {
        ...buildPayload(),
        model_id: saved?.id ?? null,
      });
      setTestResult(
        data.ok
          ? {
              ok: true,
              text: t("llm.testOk", { ms: data.latency_ms, reply: data.reply_preview || "OK" }),
            }
          : {
              ok: false,
              text: t("llm.testFail", { ms: data.latency_ms, error: data.error || "Unknown" }),
            },
      );
    } catch (err) {
      setTestResult({ ok: false, text: getApiError(err) });
    } finally {
      setBusy(null);
    }
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!model.trim()) return;
    setBusy("save");
    try {
      if (saved) {
        await api.put(`/settings/llm/models/${saved.id}`, buildPayload());
      } else {
        await api.post("/settings/llm/models", buildPayload());
      }
      toast.add({ title: t("llm.savedToast"), type: "success" });
      onSaved();
      onClose();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setBusy(null);
    }
  };

  const canFetch =
    !fetchingModels &&
    (provider === "openrouter" ||
      (provider === "custom" ? Boolean(customUrl.trim()) : Boolean(apiKey.trim() || keepsKey)));

  return (
    <ResponsiveModalForm onSubmit={handleSubmit}>
      <ResponsiveModalHeader>
        <ResponsiveModalTitle>{saved ? t("llm.edit") : t("llm.add")}</ResponsiveModalTitle>
        <ResponsiveModalDescription>{t("llm.desc")}</ResponsiveModalDescription>
      </ResponsiveModalHeader>

      <ResponsiveModalBody className="space-y-4">
        <div className="space-y-1.5">
          <Label className="text-xs">{t("llm.provider")}</Label>
          <Select value={provider} onValueChange={(v) => v && handleProviderChange(v as LlmProvider)}>
            <SelectTrigger className={FIELD}>
              <SelectValue>
                <span className="truncate">{t(`llm.providers.${provider}`)}</span>
                <WebSearchBadge
                  className="ml-auto"
                  provider={provider}
                  supported={webSearchProviders}
                />
              </SelectValue>
            </SelectTrigger>
            <SelectContent>
              {LLM_PROVIDER_IDS.map((pid) => (
                <SelectItem key={pid} value={pid}>
                  <span className="truncate">{t(`llm.providers.${pid}`)}</span>
                  <WebSearchBadge
                    className="ml-auto"
                    provider={pid}
                    supported={webSearchProviders}
                  />
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {preset?.searchNeedsActivation && (
            <p className="text-[11px] leading-4 text-muted-foreground">
              {t("llm.searchActivationHint")}
            </p>
          )}
        </div>

        {provider === "bailian" && (
          <div className="space-y-1.5">
            <Label className="text-xs">{t("llm.region")}</Label>
            <Select value={region} onValueChange={(v) => v && setRegion(v)}>
              <SelectTrigger className={FIELD}>
                <SelectValue>
                  {region === BAILIAN_REGIONS[0].url
                    ? t("llm.regionBeijing")
                    : t("llm.regionSingapore")}
                </SelectValue>
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={BAILIAN_REGIONS[0].url}>{t("llm.regionBeijing")}</SelectItem>
                <SelectItem value={BAILIAN_REGIONS[1].url}>{t("llm.regionSingapore")}</SelectItem>
              </SelectContent>
            </Select>
          </div>
        )}

        {provider === "custom" && (
          <div className="space-y-1.5">
            <Label className="text-xs">{t("llm.baseUrl")}</Label>
            <Input
              className={FIELD}
              placeholder={t("llm.baseUrlPlaceholder")}
              value={customUrl}
              onChange={(e) => setCustomUrl(e.target.value)}
              required
            />
          </div>
        )}

        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <Label className="text-xs">{t("llm.apiKey")}</Label>
            {preset && (
              <a
                href={preset.keysUrl}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-[11px] text-primary hover:underline"
              >
                API Keys
                <ExternalLink className="size-3" />
              </a>
            )}
          </div>
          <Input
            type="password"
            className={FIELD}
            placeholder={
              keepsKey
                ? t("llm.apiKeyKeep")
                : provider === "custom"
                  ? t("llm.apiKeyOptionalCustom")
                  : preset?.keyPlaceholder || t("llm.apiKeyPlaceholder")
            }
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            required={!keepsKey && provider !== "custom"}
          />
        </div>

        <div>
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <Label className="text-xs">{t("llm.model")}</Label>
              <button
                type="button"
                disabled={!canFetch}
                onClick={() => void fetchModels()}
                className="inline-flex items-center gap-1 rounded-lg px-1.5 py-0.5 text-[11.5px] font-medium text-primary transition-colors hover:bg-primary/10 disabled:opacity-45"
              >
                {fetchingModels ? (
                  <LoaderCircle className="size-3 animate-spin" />
                ) : (
                  <RefreshCw className="size-3" />
                )}
                {fetchingModels ? t("llm.fetchingModels") : t("llm.fetchModels")}
              </button>
            </div>

            <Input
              className={FIELD}
              placeholder={t("llm.modelPlaceholder")}
              value={model}
              onChange={(e) => setModel(e.target.value)}
              required
            />

            {fetchError && (
              <p className="text-[11px] leading-4 text-destructive">{fetchError}</p>
            )}
          </div>
          <AutoHeight>
            {remoteModels.length > 0 ? (
              <div
                className={`mt-2 overflow-hidden rounded-xl border border-border/70 bg-secondary/45 transition-opacity duration-300 animate-in fade-in-0 ${
                  fetchingModels ? "opacity-60" : ""
                }`}
              >
                <div className="flex items-center gap-2 border-b border-border/60 bg-background/60 px-2.5 py-1.5">
                  <Search className="size-3.5 shrink-0 text-muted-foreground" />
                  <input
                    type="text"
                    value={modelSearch}
                    onChange={(e) => setModelSearch(e.target.value)}
                    placeholder={t("llm.searchModelsPlaceholder")}
                    className="min-w-0 flex-1 bg-transparent text-xs outline-none placeholder:text-muted-foreground/70"
                  />
                  <span className="shrink-0 font-mono text-[10.5px] text-muted-foreground">
                    {remoteModels.length}
                  </span>
                </div>
                <div className="max-h-44 overflow-y-auto overscroll-contain p-1">
                  {filteredModels.length === 0 ? (
                    <p className="py-3 text-center text-[11.5px] text-muted-foreground">
                      {t("llm.noMatchingModels")}
                    </p>
                  ) : (
                    filteredModels.map((item) => {
                      const selected = model.trim() === item.id;
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => setModel(item.id)}
                          className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs transition-colors ${
                            selected
                              ? "bg-primary/12 text-primary"
                              : "text-foreground/85 hover:bg-background/80"
                          }`}
                        >
                          <div className="min-w-0 flex-1">
                            <div className="truncate font-mono text-[12px] font-medium">
                              {item.id}
                            </div>
                            {item.name && (
                              <div className="truncate text-[10.5px] text-muted-foreground">
                                {item.name}
                              </div>
                            )}
                          </div>
                          {selected && <Check className="size-3.5 shrink-0 text-primary" />}
                        </button>
                      );
                    })
                  )}
                </div>
              </div>
            ) : (
              fetchingModels && <ModelListSkeleton />
            )}
          </AutoHeight>
        </div>

        <div className="rounded-xl border border-border/60 bg-muted/25">
          <button
            type="button"
            onClick={() => setAdvancedOpen((prev) => !prev)}
            className="flex w-full items-center justify-between gap-2 px-3 py-2.5 text-left text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
          >
            <span className="inline-flex items-center gap-1.5">
              <SlidersHorizontal className="size-3.5" />
              {t("llm.advancedTitle")}
            </span>
            <ChevronDown
              className={`size-3.5 transition-transform ${advancedOpen ? "rotate-180" : ""}`}
            />
          </button>
          {advancedOpen && (
            <div className="space-y-3 border-t border-border/50 px-3 pt-3 pb-3.5">
              <p className="text-[11px] text-muted-foreground">{t("llm.advancedHint")}</p>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {!preset?.fixedSampling && (
                  <>
                    <div className="space-y-1">
                      <Label className="text-[11.5px]">{t("llm.temperature")}</Label>
                      <Input
                        type="number"
                        step="0.1"
                        min="0"
                        max="2"
                        className={FIELD}
                        placeholder={preset?.ownDefaults ? "0–2" : t("llm.temperaturePlaceholder")}
                        value={temperature}
                        onChange={(e) => setTemperature(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label className="text-[11.5px]">{t("llm.topP")}</Label>
                      <Input
                        type="number"
                        step="0.05"
                        min="0"
                        max="1"
                        className={FIELD}
                        placeholder={t("llm.topPPlaceholder")}
                        value={topP}
                        onChange={(e) => setTopP(e.target.value)}
                      />
                    </div>
                  </>
                )}
                <div className="space-y-1">
                  <Label className="text-[11.5px]">{t("llm.maxTokens")}</Label>
                  <Input
                    type="number"
                    step="256"
                    min="128"
                    max="128000"
                    className={FIELD}
                    placeholder={
                      preset?.ownDefaults ? t("llm.providerDefault") : t("llm.maxTokensPlaceholder")
                    }
                    value={maxTokens}
                    onChange={(e) => setMaxTokens(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-[11.5px]">{t("llm.timeoutSeconds")}</Label>
                  <Input
                    type="number"
                    step="10"
                    min="10"
                    max="600"
                    className={FIELD}
                    placeholder={t("llm.timeoutSecondsPlaceholder")}
                    value={timeoutSeconds}
                    onChange={(e) => setTimeoutSeconds(e.target.value)}
                  />
                </div>
              </div>
            </div>
          )}
        </div>

        {testResult && (
          <div
            className={`flex items-start gap-2 rounded-xl px-3 py-2 text-xs ${
              testResult.ok
                ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                : "bg-destructive/10 text-destructive"
            }`}
          >
            {testResult.ok ? (
              <CheckCircle2 className="mt-0.5 size-3.5 shrink-0" />
            ) : (
              <AlertCircle className="mt-0.5 size-3.5 shrink-0" />
            )}
            <span className="break-all">{testResult.text}</span>
          </div>
        )}
      </ResponsiveModalBody>

      <ResponsiveModalFooter>
        <Button
          type="button"
          variant="outline"
          className="rounded-xl sm:mr-auto"
          disabled={busy !== null || !model.trim()}
          onClick={() => void handleTest()}
        >
          {busy === "test" ? t("llm.testing") : t("llm.test")}
        </Button>
        <Button type="submit" className="rounded-xl" disabled={busy !== null || !model.trim()}>
          {t("common.save")}
        </Button>
      </ResponsiveModalFooter>
    </ResponsiveModalForm>
  );
}
