import { useCallback, useEffect, useEffectEvent, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Check, LoaderCircle, RefreshCw, Search } from "lucide-react";
import { AutoHeight } from "@/components/ui/auto-height";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import type { FieldValidation } from "@/hooks/use-validation";
import { api, getApiError } from "@/lib/api";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";

const SHOWN = 80;

export interface ModelOption {
  id: string;
  /** The line below the id. */
  note?: string | null;
}

interface RemoteModels<T> {
  ok: boolean;
  models: T[];
  error: string | null;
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

/** The id of a model, typed or chosen from the list of the provider. */
export function ModelPicker<T extends { id: string }>({
  source,
  endpoint,
  request,
  describe,
  recommended = [],
  autoFetch,
  canFetch,
  value,
  onChange,
  onPick = onChange,
  group,
  field,
  error: fieldError,
}: FieldValidation & {
  /** Names what the list belongs to. A list of a former source is not shown. */
  source: string;
  endpoint: string;
  request: object;
  describe: (model: T) => string | null;
  /** Come first, and are there before the list is. */
  recommended?: ModelOption[];
  /** Fetch the list without being asked, as nothing is missing for it. */
  autoFetch: boolean;
  canFetch: boolean;
  value: string;
  onChange: (id: string) => void;
  onPick?: (id: string) => void;
}) {
  const { t } = useTranslation();
  const [list, setList] = useState<{ source: string; models: T[] } | null>(null);
  const [failure, setFailure] = useState<{ source: string; text: string } | null>(null);
  // Set from the start if the list is fetched right away, see the effect below.
  const [pending, setPending] = useState(autoFetch ? source : null);
  const [filter, setFilter] = useState({ source, text: "" });
  const latest = useRef(0);

  const fetching = pending === source;
  const error = failure?.source === source ? failure.text : null;
  const query = filter.source === source ? filter.text : "";

  const fetchModels = useCallback(
    async () => {
      const id = ++latest.current;
      setPending(source);
      setFailure(null);
      let problem: string | null = null;
      try {
        const { data } = await api.post<RemoteModels<T>>(endpoint, request);
        if (id !== latest.current) return;
        if (data.ok) {
          setList({ source, models: data.models });
          if (!data.models.length) problem = t("llm.noMatchingModels");
        } else {
          problem = data.error || "Failed to fetch /models";
        }
      } catch (err) {
        problem = getApiError(err);
      }
      if (id !== latest.current) return;
      setPending(null);
      if (problem) setFailure({ source, text: problem });
    },
    [source, endpoint, request, t],
  );

  // Typing credentials must not fetch a new list. Only the source triggers auto-discovery.
  const getRequest = useEffectEvent(() => autoFetch ? { endpoint, request } : null);
  const [previousSource, setPreviousSource] = useState(source);
  if (previousSource !== source) {
    setPreviousSource(source);
    setPending(autoFetch ? source : null);
    setFailure(null);
  }
  useEffect(() => {
    const params = getRequest();
    const id = ++latest.current;
    if (!params) return;
    const controller = new AbortController();
    api.post<RemoteModels<T>>(params.endpoint, params.request, { signal: controller.signal })
      .then(({ data }) => {
        if (id === latest.current && data.ok) setList({ source, models: data.models });
      })
      .catch(() => { /* Automatic discovery is optional. A manual retry shows errors. */ })
      .finally(() => {
        if (id === latest.current && !controller.signal.aborted) setPending(null);
      });
    return () => controller.abort();
  }, [source]);

  const options = useMemo<ModelOption[]>(() => {
    const known = new Set(recommended.map((option) => option.id));
    const others = list?.source === source ? list.models.filter((m) => !known.has(m.id)) : [];
    return [...recommended, ...others.map((m) => ({ id: m.id, note: describe(m) }))];
  }, [recommended, list, source, describe]);

  const shown = useMemo(() => {
    const words = query.trim().toLowerCase();
    return options
      .filter(({ id, note }) => !words || `${id}\n${note ?? ""}`.toLowerCase().includes(words))
      .slice(0, SHOWN);
  }, [options, query]);

  return (
    <div>
      <Field {...group}>
        <div className="flex items-center justify-between gap-2">
          <FieldLabel htmlFor="model-id" className="text-xs">
            {t("llm.model")}
          </FieldLabel>
          <button
            type="button"
            disabled={!canFetch || fetching}
            onClick={() => void fetchModels()}
            className="inline-flex items-center gap-1 rounded-lg px-1.5 py-0.5 text-[11.5px] font-medium text-primary transition-colors hover:bg-primary/10 disabled:opacity-45"
          >
            {fetching ? (
              <LoaderCircle className="size-3 animate-spin" />
            ) : (
              <RefreshCw className="size-3" />
            )}
            {fetching ? t("llm.fetchingModels") : t("llm.fetchModels")}
          </button>
        </div>

        <Input
          id="model-id"
          className="h-9.5 w-full rounded-xl bg-secondary"
          placeholder={t("llm.modelPlaceholder")}
          maxLength={255}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          {...field}
        />

        <FieldError {...fieldError} />
        <FieldError className="text-xs">{error}</FieldError>
      </Field>
      <AutoHeight>
        {options.length > 0 ? (
          <div
            className={`mt-2 overflow-hidden rounded-xl border border-border/70 bg-secondary/45 transition-opacity duration-300 animate-in fade-in-0 ${
              fetching ? "opacity-60" : ""
            }`}
          >
            <div className="flex items-center gap-2 border-b border-border/60 bg-background/60 px-2.5 py-1.5">
              <Search className="size-3.5 shrink-0 text-muted-foreground" />
              <input
                type="text"
                value={query}
                onChange={(e) => setFilter({ source, text: e.target.value })}
                placeholder={t("llm.searchModelsPlaceholder")}
                aria-label={t("llm.searchModelsPlaceholder")}
                className="min-w-0 flex-1 bg-transparent text-xs outline-none placeholder:text-muted-foreground/70"
              />
              <span className="shrink-0 font-mono text-[10.5px] text-muted-foreground">
                {options.length}
              </span>
            </div>
            <div className="max-h-44 overflow-y-auto overscroll-contain p-1">
              {shown.length === 0 ? (
                <p className="py-3 text-center text-[11.5px] text-muted-foreground">
                  {t("llm.noMatchingModels")}
                </p>
              ) : (
                shown.map(({ id, note }) => {
                  const selected = value.trim() === id;
                  return (
                    <button
                      key={id}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => onPick(id)}
                      className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs transition-colors ${
                        selected
                          ? "bg-primary/12 text-primary"
                          : "text-foreground/85 hover:bg-background/80"
                      }`}
                    >
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-mono text-[12px] font-medium">{id}</div>
                        {note && (
                          <div className="truncate text-[10.5px] text-muted-foreground">{note}</div>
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
          fetching && <ModelListSkeleton />
        )}
      </AutoHeight>
    </div>
  );
}
