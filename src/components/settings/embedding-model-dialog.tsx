import { useState, type FormEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { AlertCircle, CheckCircle2, ExternalLink } from "lucide-react";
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
import type { EmbeddingModel, EmbeddingProvider, EmbeddingTestResponse } from "@/types/api";
import { BAILIAN_REGIONS, PROVIDER_IDS, PROVIDERS } from "./embedding-providers";

const OTHER = "other";
const FIELD = "h-9.5 rounded-xl bg-secondary";

interface EmbeddingModelDialogProps {
  open: boolean;
  /** The model to edit; null adds a new one. */
  model: EmbeddingModel | null;
  onOpenChange: (open: boolean) => void;
  onSaved: () => void;
}

export function EmbeddingModelDialog({
  open,
  model,
  onOpenChange,
  onSaved,
}: EmbeddingModelDialogProps) {
  return (
    <ResponsiveModal
      open={open}
      onOpenChange={onOpenChange}
      mobileVariant="sheet"
      desktopClassName="sm:max-w-md"
    >
      <EmbeddingModelForm saved={model} onClose={() => onOpenChange(false)} onSaved={onSaved} />
    </ResponsiveModal>
  );
}

function DocLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="inline-flex shrink-0 items-center gap-1 text-[11px] text-primary hover:underline"
    >
      {children}
      <ExternalLink className="size-3" />
    </a>
  );
}

function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: Array<{ value: T; label: string }>;
  onChange: (value: T) => void;
}) {
  return (
    <div className="space-y-1.5">
      <Label className="text-xs">{label}</Label>
      <div role="group" aria-label={label} className="flex gap-1 rounded-xl bg-secondary p-1">
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            aria-pressed={value === option.value}
            onClick={() => onChange(option.value)}
            className="h-8 flex-1 rounded-lg px-2 text-xs font-medium whitespace-nowrap text-muted-foreground transition-colors hover:text-foreground aria-pressed:bg-card aria-pressed:text-foreground aria-pressed:shadow-xs"
          >
            {option.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function EmbeddingModelForm({
  saved,
  onClose,
  onSaved,
}: {
  saved: EmbeddingModel | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useTranslation();
  const [provider, setProvider] = useState<EmbeddingProvider>(saved?.provider ?? "openrouter");
  const [region, setRegion] = useState<string>(
    saved?.provider === "bailian" ? saved.base_url : BAILIAN_REGIONS[0].url,
  );
  const [customUrl, setCustomUrl] = useState(saved?.provider === "custom" ? saved.base_url : "");
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState(saved?.model ?? PROVIDERS.openrouter.models[0].id);
  const [otherModel, setOtherModel] = useState(
    () =>
      saved !== null &&
      saved.provider !== "custom" &&
      !PROVIDERS[saved.provider].models.some((m) => m.id === saved.model),
  );
  const [dimensions, setDimensions] = useState(saved?.dimensions ? String(saved.dimensions) : "");
  const [busy, setBusy] = useState<"save" | "test" | null>(null);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);

  const preset = provider === "custom" ? null : PROVIDERS[provider];
  const presetModels =
    preset?.models.filter((m) => provider !== "bailian" || !m.region || m.region === region) ?? [];
  const baseUrl =
    provider === "bailian" ? region : provider === "custom" ? customUrl.trim() : undefined;
  // A stored key stays with the address it was entered for.
  const keepsKey =
    saved !== null &&
    saved.has_api_key &&
    saved.provider === provider &&
    (baseUrl === undefined || baseUrl.replace(/\/+$/, "") === saved.base_url);

  const changeProvider = (next: EmbeddingProvider) => {
    if (next === provider) return;
    setProvider(next);
    setModel(next === "custom" ? "" : PROVIDERS[next].models[0].id);
    setOtherModel(false);
    setDimensions("");
    setApiKey("");
    setResult(null);
  };

  const changeRegion = (next: string) => {
    setRegion(next);
    if (PROVIDERS.bailian.models.some((m) => m.id === model && m.region && m.region !== next)) {
      setModel(PROVIDERS.bailian.models[0].id);
      setDimensions("");
    }
  };

  const payload = {
    provider,
    base_url: baseUrl,
    api_key: apiKey.trim() || null,
    model: model.trim(),
    dimensions: dimensions.trim() ? Number(dimensions) : null,
  };

  const run = async (action: "save" | "test") => {
    if (busy) return;
    setBusy(action);
    setResult(null);
    try {
      if (action === "test") {
        const { data } = await api.post<EmbeddingTestResponse>("/settings/embedding/test", {
          ...payload,
          model_id: saved?.id,
        });
        setResult({
          ok: data.ok,
          text: data.latency_ms
            ? t("embedding.testLatency", { message: data.message, ms: data.latency_ms })
            : data.message,
        });
      } else {
        if (saved) await api.put(`/settings/embedding/models/${saved.id}`, payload);
        else await api.post("/settings/embedding/models", payload);
        onSaved();
        onClose();
      }
    } catch (err) {
      setResult({ ok: false, text: getApiError(err) });
    } finally {
      setBusy(null);
    }
  };

  return (
    <ResponsiveModalForm
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        void run("save");
      }}
    >
      <ResponsiveModalHeader>
        <ResponsiveModalTitle>
          {t(saved ? "embedding.editTitle" : "embedding.addTitle")}
        </ResponsiveModalTitle>
        <ResponsiveModalDescription>
          {t(saved?.is_active ? "embedding.editActiveDesc" : "embedding.dialogDesc")}
        </ResponsiveModalDescription>
      </ResponsiveModalHeader>
      <ResponsiveModalBody className="space-y-4">
        <Segmented
          label={t("embedding.provider")}
          value={provider}
          options={PROVIDER_IDS.map((id) => ({ value: id, label: t(`embedding.${id}`) }))}
          onChange={changeProvider}
        />

        {provider === "bailian" && (
          <Segmented
            label={t("embedding.region")}
            value={region}
            options={BAILIAN_REGIONS.map((r) => ({ value: r.url, label: t(`embedding.${r.id}`) }))}
            onChange={changeRegion}
          />
        )}

        {provider === "custom" && (
          <div className="space-y-1.5">
            <Label htmlFor="emb-url" className="text-xs">
              {t("embedding.baseUrl")}
            </Label>
            <Input
              id="emb-url"
              type="url"
              required
              maxLength={512}
              value={customUrl}
              onChange={(e) => setCustomUrl(e.target.value)}
              placeholder="https://example.com/v1"
              className={FIELD}
            />
            <p className="text-[11px] leading-5 text-muted-foreground">
              {t("embedding.baseUrlHint")}
            </p>
          </div>
        )}

        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <Label htmlFor="emb-key" className="text-xs">
              {t(provider === "custom" ? "embedding.apiKeyOptional" : "embedding.apiKey")}
            </Label>
            {preset && <DocLink href={preset.keysUrl}>{t("embedding.getKey")}</DocLink>}
          </div>
          <Input
            id="emb-key"
            type="password"
            autoComplete="off"
            required={provider !== "custom" && !keepsKey}
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            placeholder={
              keepsKey
                ? t("embedding.keepKey", { masked: saved.api_key_masked })
                : preset?.keyPlaceholder
            }
            className={FIELD}
          />
        </div>

        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <Label htmlFor={preset ? undefined : "emb-model"} className="text-xs">
              {t("embedding.model")}
            </Label>
            {preset && <DocLink href={preset.modelsUrl}>{t("embedding.allModels")}</DocLink>}
          </div>
          {preset && (
            <Select
              value={otherModel ? OTHER : model}
              onValueChange={(value) => {
                if (!value) return;
                setOtherModel(value === OTHER);
                setModel(value === OTHER ? "" : value);
                // A size chosen for one model is often invalid for another.
                setDimensions("");
              }}
            >
              <SelectTrigger
                aria-label={t("embedding.model")}
                className="h-9.5 w-full rounded-xl bg-secondary px-3 text-[13px]"
              >
                <SelectValue>{otherModel ? t("embedding.otherModel") : model}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                {presetModels.map((m) => (
                  <SelectItem key={m.id} value={m.id}>
                    <span className="flex flex-col py-0.5">
                      <span className="text-[13px]">{m.id}</span>
                      <span className="text-[11px] text-muted-foreground">{t(m.hintKey)}</span>
                    </span>
                  </SelectItem>
                ))}
                <SelectItem value={OTHER}>{t("embedding.otherModel")}</SelectItem>
              </SelectContent>
            </Select>
          )}
          {(!preset || otherModel) && (
            <Input
              id="emb-model"
              aria-label={t("embedding.model")}
              required
              maxLength={255}
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder={t("embedding.modelPlaceholder")}
              className={FIELD}
            />
          )}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="emb-dimensions" className="text-xs">
            {t("embedding.dimensions")}
          </Label>
          <Input
            id="emb-dimensions"
            type="number"
            min={1}
            max={8192}
            value={dimensions}
            onChange={(e) => setDimensions(e.target.value)}
            placeholder={t("embedding.dimensionsPlaceholder")}
            className={FIELD}
          />
          <p className="text-[11px] leading-5 text-muted-foreground">
            {t("embedding.dimensionsHint")}
          </p>
        </div>

        {result && (
          <p
            role="status"
            className={`flex items-start gap-2 rounded-xl px-3 py-2 text-xs leading-5 ${
              result.ok
                ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                : "bg-destructive/8 text-destructive"
            }`}
          >
            {result.ok ? (
              <CheckCircle2 className="mt-0.5 size-4 shrink-0" />
            ) : (
              <AlertCircle className="mt-0.5 size-4 shrink-0" />
            )}
            {result.text}
          </p>
        )}
      </ResponsiveModalBody>
      <ResponsiveModalFooter>
        <Button
          type="button"
          variant="outline"
          className="rounded-xl sm:mr-auto"
          disabled={busy !== null}
          onClick={(e) => {
            if (e.currentTarget.form?.reportValidity()) void run("test");
          }}
        >
          {t(busy === "test" ? "embedding.testing" : "embedding.test")}
        </Button>
        <Button type="button" variant="outline" className="hidden rounded-xl sm:inline-flex" onClick={onClose}>
          {t("common.cancel")}
        </Button>
        <Button type="submit" className="rounded-xl" disabled={busy !== null}>
          {busy === "save" ? t("common.saving") : t(saved ? "common.save" : "embedding.addSubmit")}
        </Button>
      </ResponsiveModalFooter>
    </ResponsiveModalForm>
  );
}
