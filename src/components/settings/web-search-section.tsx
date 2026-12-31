import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { AlertCircle, CheckCircle2, ExternalLink, Globe, Pencil, Plus, Trash2 } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  ResponsiveModal,
  ResponsiveModalBody,
  ResponsiveModalDescription,
  ResponsiveModalFooter,
  ResponsiveModalForm,
  ResponsiveModalHeader,
  ResponsiveModalTitle,
} from "@/components/ui/responsive-modal";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { toast } from "@/components/ui/toast";
import type { LlmModelItem, WebSearchProvider, WebSearchSettings, WebSearchTestResult } from "@/types/api";
import { searchNeedsActivation } from "./llm-providers";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { optionalText, requiredText } from "@/lib/validation";

const FIELD = "h-9.5 w-full rounded-xl bg-secondary";

const SERVICES: Record<WebSearchProvider, { name: string; keysUrl: string }> = {
  tavily: { name: "Tavily", keysUrl: "https://app.tavily.com" },
  exa: { name: "Exa", keysUrl: "https://dashboard.exa.ai/api-keys" },
  querit: { name: "Querit", keysUrl: "https://www.querit.ai" },
  firecrawl: { name: "Firecrawl", keysUrl: "https://www.firecrawl.dev/app/api-keys" },
};
const PROVIDERS = Object.keys(SERVICES) as WebSearchProvider[];

/** Who searches the web: the provider of the model, or a service with a key of its own. */
export function WebSearchSection({
  activeModel,
  onLoaded,
}: {
  activeModel: LlmModelItem | null;
  onLoaded: () => void;
}) {
  const { t } = useTranslation();
  const activeModelId = activeModel?.id ?? null;
  const activeProvider = activeModel?.provider;
  const [settings, setSettings] = useState<WebSearchSettings | null>(null);
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState(false);

  // Whether the model searches by itself changes with the model in use.
  useEffect(() => {
    const controller = new AbortController();
    api
      .get<WebSearchSettings>("/settings/web-search", { signal: controller.signal })
      .then(({ data }) => setSettings(data))
      .catch((err) => {
        if (!controller.signal.aborted) toast.add({ title: getApiError(err), type: "error" });
      });
    return () => controller.abort();
  }, [activeModelId, activeProvider]);

  const loaded = settings !== null;
  useEffect(() => {
    if (loaded) onLoaded();
  }, [loaded, onLoaded]);

  const closeDialog = useCallback(() => setEditing(false), []);

  const remove = async () => {
    try {
      await api.delete("/settings/web-search");
      setSettings((prev) => prev && { ...prev, provider: null, api_key_hint: null });
      toast.add({ title: t("webSearch.removed"), type: "success" });
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    }
  };

  if (!settings) return null;
  const name = settings.provider ? SERVICES[settings.provider].name : "";
  const status = !activeModel
    ? t("webSearch.noModel")
    : settings.built_in
      ? searchNeedsActivation(activeModel.provider)
        ? t("llm.searchActivationHint")
        : t("webSearch.builtIn")
      : settings.provider
        ? t("webSearch.service", { name })
        : t("webSearch.missing");

  return (
    <section className="space-y-3 rounded-2xl border border-border/70 bg-card/70 p-4">
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <h3 className="flex items-center gap-2 text-sm font-semibold">
            <Globe className="size-4 text-primary" />
            {t("webSearch.title")}
          </h3>
          <p className="mt-1 text-xs leading-5 text-muted-foreground">{status}</p>
        </div>
        {!settings.provider && (
          <Button
            size="sm"
            variant={settings.built_in || !activeModelId ? "outline" : "default"}
            className="h-8 shrink-0 rounded-xl text-xs"
            onClick={() => setEditing(true)}
          >
            <Plus className="size-3.5" />
            {t("webSearch.configure")}
          </Button>
        )}
      </div>

      {settings.provider && (
        <div className="flex items-center justify-between gap-3 border-t border-border/60 pt-3">
          <div className="min-w-0">
            <div className="truncate text-sm font-medium">{name}</div>
            <div className="truncate font-mono text-[11px] text-muted-foreground">
              {settings.api_key_hint}
            </div>
            {settings.built_in && (
              <div className="text-[11px] text-muted-foreground">{t("webSearch.standby")}</div>
            )}
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            <Button
              size="icon-sm"
              variant="ghost"
              className="rounded-xl"
              onClick={() => setEditing(true)}
              aria-label={t("webSearch.edit")}
            >
              <Pencil className="size-3.5" />
            </Button>
            <Button
              size="icon-sm"
              variant="ghost"
              className="rounded-xl text-muted-foreground hover:text-destructive"
              onClick={() => setRemoving(true)}
              aria-label={t("common.delete")}
            >
              <Trash2 className="size-3.5" />
            </Button>
          </div>
        </div>
      )}

      <ResponsiveModal
        open={editing}
        onOpenChange={setEditing}
        mobileVariant="sheet"
        desktopClassName="sm:max-w-md"
      >
        <WebSearchForm saved={settings.provider} onClose={closeDialog} onSaved={setSettings} />
      </ResponsiveModal>

      <ConfirmDialog
        open={removing}
        onOpenChange={setRemoving}
        title={t("webSearch.removeTitle")}
        description={t("webSearch.removeDesc", { name })}
        destructive
        onConfirm={() => void remove()}
      />
    </section>
  );
}

function WebSearchForm({
  saved,
  onClose,
  onSaved,
}: {
  saved: WebSearchProvider | null;
  onClose: () => void;
  onSaved: (settings: WebSearchSettings) => void;
}) {
  const { t } = useTranslation();
  const [provider, setProvider] = useState<WebSearchProvider>(saved ?? "tavily");
  const [apiKey, setApiKey] = useState("");
  const [busy, setBusy] = useState<"save" | "test" | null>(null);
  const [tested, setTested] = useState<{ ok: boolean; text: string } | null>(null);

  const keepsKey = provider === saved;
  const form = useValidation(
    z.object({ apiKey: keepsKey ? optionalText(512) : requiredText(512) }),
    { apiKey },
  );
  const payload = { provider, api_key: apiKey.trim() || null };

  const test = async () => {
    if (!form.validate()) return;
    setBusy("test");
    setTested(null);
    try {
      const { data } = await api.post<WebSearchTestResult>("/settings/web-search/test", payload);
      setTested({
        ok: data.ok,
        text: data.ok
          ? t("webSearch.testOk", { ms: data.latency_ms, count: data.results })
          : (data.error ?? ""),
      });
    } catch (err) {
      setTested({ ok: false, text: getApiError(err) });
    } finally {
      setBusy(null);
    }
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy || !form.validate()) return;
    setBusy("save");
    try {
      const { data } = await api.put<WebSearchSettings>("/settings/web-search", payload);
      onSaved(data);
      toast.add({ title: t("webSearch.saved"), type: "success" });
      onClose();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
      setBusy(null);
    }
  };

  return (
    <ResponsiveModalForm onSubmit={submit}>
      <ResponsiveModalHeader>
        <ResponsiveModalTitle>{t("webSearch.dialogTitle")}</ResponsiveModalTitle>
        <ResponsiveModalDescription>{t("webSearch.dialogDesc")}</ResponsiveModalDescription>
      </ResponsiveModalHeader>

      <ResponsiveModalBody className="space-y-4">
        <div className="space-y-1.5">
          <Label className="text-xs">{t("webSearch.provider")}</Label>
          <Select
            value={provider}
            onValueChange={(value) => {
              if (!value) return;
              setProvider(value as WebSearchProvider);
              setApiKey("");
              setTested(null);
              form.reset();
            }}
          >
            <SelectTrigger className={FIELD} aria-label={t("webSearch.provider")}>
              <SelectValue>{SERVICES[provider].name}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              {PROVIDERS.map((id) => (
                <SelectItem key={id} value={id}>
                  {SERVICES[id].name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <Field {...form.group("apiKey")} className="gap-1.5">
          <div className="flex items-center justify-between gap-2">
            <FieldLabel htmlFor="web-search-key" className="text-xs">
              API Key
            </FieldLabel>
            <a
              href={SERVICES[provider].keysUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-[11px] text-primary hover:underline"
            >
              {SERVICES[provider].name}
              <ExternalLink className="size-3" />
            </a>
          </div>
          <Input
            id="web-search-key"
            type="password"
            autoComplete="off"
            className={FIELD}
            placeholder={keepsKey ? t("llm.apiKeyKeep") : "API Key"}
            value={apiKey}
            onChange={(e) => {
              setApiKey(e.target.value);
              setTested(null);
            }}
            {...form.field("apiKey")}
          />
          <FieldError {...form.error("apiKey")} />
        </Field>

        {tested ? (
          <div
            className={`flex items-start gap-2 rounded-xl px-3 py-2 text-xs ${
              tested.ok
                ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                : "bg-destructive/10 text-destructive"
            }`}
          >
            {tested.ok ? (
              <CheckCircle2 className="mt-0.5 size-3.5 shrink-0" />
            ) : (
              <AlertCircle className="mt-0.5 size-3.5 shrink-0" />
            )}
            <span className="break-words">{tested.text}</span>
          </div>
        ) : (
          <p className="text-[11px] text-muted-foreground">{t("webSearch.testHint")}</p>
        )}
      </ResponsiveModalBody>

      <ResponsiveModalFooter>
        <Button
          type="button"
          variant="outline"
          className="rounded-xl sm:mr-auto"
          disabled={busy !== null}
          onClick={() => void test()}
        >
          {busy === "test" ? t("llm.testing") : t("webSearch.test")}
        </Button>
        <Button type="submit" className="rounded-xl" disabled={busy !== null}>
          {t("common.save")}
        </Button>
      </ResponsiveModalFooter>
    </ResponsiveModalForm>
  );
}
