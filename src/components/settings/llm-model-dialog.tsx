import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ExternalLink,
  SlidersHorizontal,
} from "lucide-react";
import { api, getApiError } from "@/lib/api";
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
import { toast } from "@/components/ui/toast";
import type {
  LlmModelItem,
  LlmProvider,
  LlmRemoteModelItem,
  LlmTestResponse,
} from "@/types/api";
import { BAILIAN_REGIONS, LLM_PROVIDER_IDS, LLM_PROVIDERS } from "./llm-providers";
import { ModelPicker } from "./model-picker";
import { WebSearchBadge } from "./web-search-badge";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { httpUrl, numberText, optionalText, requiredText } from "@/lib/validation";

const FIELD = "h-9.5 w-full rounded-xl bg-secondary";
/** 128K for 128000 and for 131072. */
const shortSize = (tokens: number) =>
  tokens >= 1_000_000
    ? `${Math.round(tokens / 100_000) / 10}M`
    : `${Math.round(tokens / (tokens % 1024 ? 1000 : 1024))}K`;
const modelNote = ({ name, context_length: size }: LlmRemoteModelItem) =>
  [name, size && shortSize(size)].filter(Boolean).join(" · ") || null;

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
  const [contextLength, setContextLength] = useState(
    saved?.context_length != null ? String(saved.context_length) : "",
  );
  const [advancedOpen, setAdvancedOpen] = useState(
    () =>
      saved !== null &&
      (saved.temperature != null ||
        saved.top_p != null ||
        saved.max_tokens != null ||
        saved.timeout_seconds != null ||
        saved.context_length != null),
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

  const detectedContext =
    saved?.provider === provider && saved.model === model.trim()
      ? saved.detected_context_length
      : null;

  const sampling = !preset?.fixedSampling;
  const optional = { optional: true };
  const form = useValidation(
    z.object({
      customUrl: provider === "custom" ? httpUrl : z.string(),
      apiKey: provider === "custom" || keepsKey ? optionalText(512) : requiredText(512),
      model: requiredText(255),
      temperature: sampling ? numberText(0, 2, { optional: true, decimal: true }) : z.string(),
      topP: sampling ? numberText(0, 1, { optional: true, decimal: true }) : z.string(),
      maxTokens: numberText(128, 128_000, optional),
      timeoutSeconds: numberText(10, 600, optional),
      contextLength: numberText(2000, 10_000_000, optional),
    }),
    {
      customUrl,
      apiKey,
      model,
      temperature,
      topP,
      maxTokens,
      timeoutSeconds,
      contextLength,
    },
  );
  const validate = () => {
    if (form.validate()) return true;
    if (!form.valid("temperature", "topP", "maxTokens", "timeoutSeconds", "contextLength")) {
      setAdvancedOpen(true);
    }
    return false;
  };

  const handleProviderChange = (next: LlmProvider) => {
    if (next === provider) return;
    setProvider(next);
    setTestResult(null);
    setModel("");
    setContextLength("");
    form.reset();
  };

  const buildPayload = () => {
    const parseNum = (v: string) => (v.trim() ? Number(v) : null);
    return {
      provider,
      base_url: baseUrl || null,
      api_key: apiKey.trim() || null,
      model: model.trim(),
      temperature: preset?.fixedSampling ? null : parseNum(temperature),
      top_p: preset?.fixedSampling ? null : parseNum(topP),
      max_tokens: parseNum(maxTokens),
      timeout_seconds: parseNum(timeoutSeconds),
      context_length: parseNum(contextLength),
    };
  };

  const handleTest = async () => {
    if (!validate()) return;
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
    if (!validate()) return;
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
          <Field {...form.group("customUrl")} className="gap-1.5">
            <FieldLabel className="text-xs">{t("llm.baseUrl")}</FieldLabel>
            <Input
              className={FIELD}
              placeholder={t("llm.baseUrlPlaceholder")}
              value={customUrl}
              onChange={(e) => setCustomUrl(e.target.value)}
              {...form.field("customUrl")}
            />
            <FieldError {...form.error("customUrl")} />
          </Field>
        )}

        <Field {...form.group("apiKey")} className="gap-1.5">
          <div className="flex items-center justify-between gap-2">
            <FieldLabel className="text-xs">{t("llm.apiKey")}</FieldLabel>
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
            {...form.field("apiKey")}
          />
          <FieldError {...form.error("apiKey")} />
        </Field>

        <ModelPicker
          source={provider === "bailian" ? region : provider}
          endpoint="/settings/llm/remote-models"
          request={{
            model_id: saved?.id ?? null,
            provider,
            base_url: baseUrl || null,
            api_key: apiKey.trim() || null,
          }}
          describe={modelNote}
          // The list of OpenRouter is public.
          autoFetch={provider === "openrouter" || keepsKey}
          canFetch={
            provider === "openrouter" ||
            Boolean(provider === "custom" ? customUrl.trim() : apiKey.trim() || keepsKey)
          }
          field={form.field("model")}
          group={form.group("model")}
          error={form.error("model")}
          value={model}
          onChange={setModel}
          onPick={(id) => {
            // The size of one model is wrong for another.
            if (id !== model) setContextLength("");
            setModel(id);
          }}
        />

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
                    <Field {...form.group("temperature")} className="gap-1">
                      <FieldLabel className="text-[11.5px]">{t("llm.temperature")}</FieldLabel>
                      <Input
                        inputMode="decimal"
                        className={FIELD}
                        placeholder={preset?.ownDefaults ? "0–2" : t("llm.temperaturePlaceholder")}
                        value={temperature}
                        onChange={(e) => setTemperature(e.target.value)}
                        {...form.field("temperature")}
                      />
                      <FieldError {...form.error("temperature")} />
                    </Field>
                    <Field {...form.group("topP")} className="gap-1">
                      <FieldLabel className="text-[11.5px]">{t("llm.topP")}</FieldLabel>
                      <Input
                        inputMode="decimal"
                        className={FIELD}
                        placeholder={t("llm.topPPlaceholder")}
                        value={topP}
                        onChange={(e) => setTopP(e.target.value)}
                        {...form.field("topP")}
                      />
                      <FieldError {...form.error("topP")} />
                    </Field>
                  </>
                )}
                <Field {...form.group("maxTokens")} className="gap-1">
                  <FieldLabel className="text-[11.5px]">{t("llm.maxTokens")}</FieldLabel>
                  <Input
                    inputMode="numeric"
                    className={FIELD}
                    placeholder={
                      preset?.ownDefaults ? t("llm.providerDefault") : t("llm.maxTokensPlaceholder")
                    }
                    value={maxTokens}
                    onChange={(e) => setMaxTokens(e.target.value)}
                    {...form.field("maxTokens")}
                  />
                  <FieldError {...form.error("maxTokens")} />
                </Field>
                <Field {...form.group("timeoutSeconds")} className="gap-1">
                  <FieldLabel className="text-[11.5px]">{t("llm.timeoutSeconds")}</FieldLabel>
                  <Input
                    inputMode="numeric"
                    className={FIELD}
                    placeholder={t("llm.timeoutSecondsPlaceholder")}
                    value={timeoutSeconds}
                    onChange={(e) => setTimeoutSeconds(e.target.value)}
                    {...form.field("timeoutSeconds")}
                  />
                  <FieldError {...form.error("timeoutSeconds")} />
                </Field>
                <Field {...form.group("contextLength")} className="gap-1 sm:col-span-2">
                  <FieldLabel className="text-[11.5px]">{t("llm.contextLength")}</FieldLabel>
                  <Input
                    inputMode="numeric"
                    className={FIELD}
                    placeholder={
                      detectedContext
                        ? t("llm.contextLengthDetected", { size: detectedContext })
                        : t("llm.contextLengthPlaceholder")
                    }
                    value={contextLength}
                    onChange={(e) => setContextLength(e.target.value)}
                    {...form.field("contextLength")}
                  />
                  <FieldError {...form.error("contextLength")} />
                  <p className="text-[11px] leading-4 text-muted-foreground">
                    {t(provider === "custom" ? "llm.contextLengthLocalHint" : "llm.contextLengthHint")}
                  </p>
                </Field>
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
          disabled={busy !== null}
          onClick={() => void handleTest()}
        >
          {busy === "test" ? t("llm.testing") : t("llm.test")}
        </Button>
        <Button type="submit" className="rounded-xl" disabled={busy !== null}>
          {t("common.save")}
        </Button>
      </ResponsiveModalFooter>
    </ResponsiveModalForm>
  );
}
