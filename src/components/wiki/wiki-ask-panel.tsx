import { memo, useEffect, useRef, useState, type ComponentType } from "react";
import { useTranslation } from "react-i18next";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  Check,
  ChevronRight,
  FilePlus2,
  FileText,
  Globe,
  Link2,
  LoaderCircle,
  MessageSquarePlus,
  NotebookText,
  Search,
  Sparkles,
  Square,
  TriangleAlert,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { toast } from "@/components/ui/toast";
import { useStableHandlers } from "@/hooks/use-stable-handlers";
import type { WikiAsk } from "@/hooks/use-wiki-ask";
import type { WikiAskTurn } from "@/lib/wiki-conversation";
import { api, getApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import {
  preprocessWikilinks,
  WIKI_KB_SCHEME,
  WIKI_NOTE_SCHEME,
  wikilinkUrlTransform,
} from "@/lib/wikilinks";
import type { Note, WikiConfig, WikiQueryResult, WikiQueryStep } from "@/types/api";
import { Field, FieldError } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { requiredText } from "@/lib/validation";

type SourceActions = {
  openNote: (noteId: string) => void;
  openDocument: (documentId: string) => void;
  /** The answer became an entry of the Wiki. */
  saved: (note: Note) => void;
};

interface WikiAskPanelProps extends SourceActions {
  ask: WikiAsk;
  config: WikiConfig | null;
  autoFocus?: boolean;
}

const STEP_ICONS: Record<WikiQueryStep["kind"], ComponentType<{ className?: string }>> = {
  search: Search,
  note: NotebookText,
  document: FileText,
  links: Link2,
  web_search: Globe,
  web_page: Globe,
};

/** Input, answers and follow-up questions, for the Wiki page and the workbench. */
export function WikiAskPanel({ ask, config, autoFocus, ...actions }: WikiAskPanelProps) {
  const handlers = useStableHandlers<SourceActions>(actions);
  const lastTurn = useRef<HTMLDivElement>(null);
  const lastId = ask.turns.at(-1)?.id;
  const shownId = useRef(lastId);

  useEffect(() => {
    // A follow-up is asked at the end of a long answer. Its own answer begins at the top.
    if (lastId !== undefined && lastId !== shownId.current && ask.turns.length > 1) {
      lastTurn.current?.scrollIntoView({ block: "start", behavior: "smooth" });
    }
    shownId.current = lastId;
  }, [lastId, ask.turns.length]);

  return (
    <div className="space-y-4">
      {ask.turns.map((turn, index) => {
        const last = index === ask.turns.length - 1;
        return (
          <div key={turn.id} ref={last ? lastTurn : undefined} className="scroll-mt-4">
            <Turn turn={turn} last={last} handlers={handlers} />
          </div>
        );
      })}

      <AskInput
        ask={ask}
        enabled={Boolean(config?.has_active_llm)}
        canSearchWeb={Boolean(config?.supports_web_search)}
        autoFocus={autoFocus}
      />
    </div>
  );
}

/** For the header around the panel, where it takes no room from the conversation. */
export function NewConversationButton({ ask }: { ask: WikiAsk }) {
  const { t } = useTranslation();
  if (!ask.turns.length) return null;
  return (
    <Button
      size="sm"
      variant="ghost"
      className="h-8 shrink-0 rounded-xl px-2 text-xs text-muted-foreground"
      aria-label={t("wiki.newConversation")}
      onClick={ask.reset}
    >
      <MessageSquarePlus className="size-4" />
      <span className="hidden sm:inline">{t("wiki.newConversation")}</span>
    </Button>
  );
}

function AskInput({
  ask,
  enabled,
  canSearchWeb,
  autoFocus,
}: {
  ask: WikiAsk;
  enabled: boolean;
  canSearchWeb: boolean;
  autoFocus?: boolean;
}) {
  const { t } = useTranslation();
  const [text, setText] = useState(ask.readDraft);
  const webOn = ask.useWeb && canSearchWeb;
  const canAsk = enabled && !ask.asking && Boolean(text.trim());

  const change = (value: string) => {
    setText(value);
    ask.keepDraft(value);
  };
  // A question without an answer comes back, to be changed or sent again.
  const [failures, setFailures] = useState(ask.failures);
  if (failures !== ask.failures) {
    setFailures(ask.failures);
    setText(ask.readDraft());
  }
  const submit = () => {
    if (!canAsk) return;
    setText("");
    void ask.ask(text.trim(), webOn);
  };

  return (
    <div className="flex gap-2">
      <div className="relative min-w-0 flex-1">
        <Input
          autoFocus={autoFocus}
          className={cn("h-10.5 rounded-2xl bg-background/85 text-sm", canSearchWeb && "pr-11")}
          placeholder={t(ask.turns.length ? "wiki.followUpPlaceholder" : "wiki.queryPlaceholder")}
          aria-label={t("wiki.queryAction")}
          maxLength={2000}
          value={text}
          onChange={(e) => change(e.target.value)}
          onKeyDown={(e) => {
            // Enter also picks a word of a Chinese input method.
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
          }}
        />
        {canSearchWeb && (
          <SimpleTooltip content={t("wiki.webHint")}>
            <button
              type="button"
              aria-label={t("wiki.useWeb")}
              aria-pressed={webOn}
              disabled={ask.asking}
              onClick={() => ask.setUseWeb(!webOn)}
              className={cn(
                "absolute inset-y-1 right-1 flex w-9 items-center justify-center rounded-xl text-muted-foreground transition-colors outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 disabled:pointer-events-none disabled:opacity-50",
                webOn && "bg-primary/15 text-primary hover:text-primary",
              )}
            >
              <Globe className="size-4" />
            </button>
          </SimpleTooltip>
        )}
      </div>
      {ask.asking ? (
        <Button
          variant="outline"
          className="h-10.5 shrink-0 rounded-2xl px-4"
          aria-label={t("wiki.stopAsking")}
          onClick={ask.stop}
        >
          <Square className="size-3.5 fill-current" />
          <span className="hidden sm:inline">{t("wiki.stopAsking")}</span>
        </Button>
      ) : (
        <Button
          className="h-10.5 shrink-0 rounded-2xl px-4"
          aria-label={t("wiki.queryAction")}
          disabled={!canAsk}
          onClick={submit}
        >
          <Sparkles className="size-4" />
          <span className="hidden sm:inline">{t("wiki.queryAction")}</span>
        </Button>
      )}
    </div>
  );
}

const Turn = memo(function Turn({
  turn,
  last,
  handlers,
}: {
  turn: WikiAskTurn;
  last: boolean;
  handlers: SourceActions;
}) {
  const { t } = useTranslation();
  const { result } = turn;
  return (
    <div className="space-y-3 rounded-2xl border border-border/70 bg-background/80 p-4">
      <p className="text-sm font-semibold break-words">{turn.question}</p>
      {result ? (
        <Collapsible>
          <CollapsibleTrigger className="group/steps flex items-center gap-1 rounded-md text-xs text-muted-foreground transition-colors outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50">
            <ChevronRight className="size-3.5 transition-transform group-data-[panel-open]/steps:rotate-90" />
            {t("wiki.stepsDone", { total: turn.steps.length })}
          </CollapsibleTrigger>
          <CollapsibleContent className="pt-2">
            <Steps steps={turn.steps} />
          </CollapsibleContent>
        </Collapsible>
      ) : (
        <div role="status" className="space-y-1.5">
          <Steps steps={turn.steps} />
          {turn.steps.every((step) => step.status !== "running") && (
            <p className="flex items-center gap-2 text-xs text-muted-foreground">
              <LoaderCircle className="size-3.5 shrink-0 animate-spin" />
              {t("wiki.thinking")}
            </p>
          )}
        </div>
      )}
      {result && (
        <>
          {result.single_pass && (
            <p className="flex items-start gap-1.5 text-xs leading-5 text-amber-700 dark:text-amber-300">
              <TriangleAlert className="mt-0.5 size-3.5 shrink-0" />
              {t("wiki.singlePass")}
            </p>
          )}
          <Answer result={result} handlers={handlers} />
          {(result.shortened || result.incomplete) && (
            <p className="flex items-start gap-1.5 text-xs leading-5 text-amber-700 dark:text-amber-300">
              <TriangleAlert className="mt-0.5 size-3.5 shrink-0" />
              {[
                result.incomplete && t("wiki.answerIncomplete"),
                result.shortened && t("wiki.answerShortened"),
              ]
                .filter(Boolean)
                .join(" ")}
            </p>
          )}
          {result.web_sources.length > 0 && (
            <div className="space-y-1 rounded-xl border border-border/60 bg-muted/30 px-3 py-2 text-xs">
              <p className="flex items-center gap-1.5 font-medium text-muted-foreground">
                <Globe className="size-3.5" />
                {t("wiki.webSources")}
              </p>
              {result.web_sources.map((source) => (
                <a
                  key={source.url}
                  href={source.url}
                  target="_blank"
                  rel="noreferrer"
                  className="block truncate text-primary hover:underline"
                >
                  {source.title}
                </a>
              ))}
            </div>
          )}
          <SaveAnswer result={result} startOpen={last} onSaved={handlers.saved} />
        </>
      )}
    </div>
  );
});

function Steps({ steps }: { steps: WikiQueryStep[] }) {
  const { t } = useTranslation();
  return (
    <ul className="space-y-1.5">
      {steps.map((step) => {
        const Icon = step.status === "running" ? LoaderCircle : STEP_ICONS[step.kind];
        return (
          <li key={step.id} className="flex items-center gap-2 text-xs text-muted-foreground">
            <Icon
              className={cn("size-3.5 shrink-0", step.status === "running" && "animate-spin")}
            />
            <span className="min-w-0 truncate">
              {t(`wiki.step.${step.kind}`, { label: step.label })}
            </span>
            {step.status === "failed" ? (
              <span className="shrink-0 text-amber-700 dark:text-amber-300">
                {t("wiki.stepFailed")}
              </span>
            ) : (
              step.found !== null && (
                <span className="shrink-0">{t("wiki.stepFound", { total: step.found })}</span>
              )
            )}
          </li>
        );
      })}
    </ul>
  );
}

function Answer({ result, handlers }: { result: WikiQueryResult; handlers: SourceActions }) {
  const chip =
    "mx-0.5 inline-flex items-center rounded-md border px-1.5 py-0.5 text-xs leading-4.5 font-medium";
  const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();
  const components: Components = {
    a: ({ href, children }) => {
      if (href?.startsWith(WIKI_KB_SCHEME)) {
        const ref = decodeURIComponent(href.slice(WIKI_KB_SCHEME.length));
        const found = result.cited_documents.find(
          (d) => d.document_id === ref || same(d.title, ref),
        );
        // The model may name something that does not exist.
        if (!found) return <span>{children}</span>;
        return (
          <button
            type="button"
            onClick={() => handlers.openDocument(found.document_id)}
            className={`${chip} border-cyan-500/35 bg-cyan-500/10 text-cyan-700 hover:bg-cyan-500/20 dark:text-cyan-300`}
          >
            {children}
          </button>
        );
      }
      if (href?.startsWith(WIKI_NOTE_SCHEME)) {
        const ref = decodeURIComponent(href.slice(WIKI_NOTE_SCHEME.length));
        const found = result.cited_notes.find((n) => n.note_id === ref || same(n.title, ref));
        if (!found) return <span>{children}</span>;
        return (
          <button
            type="button"
            onClick={() => handlers.openNote(found.note_id)}
            className={`${chip} border-violet-500/35 bg-violet-500/10 text-violet-700 hover:bg-violet-500/20 dark:text-violet-300`}
          >
            {children}
          </button>
        );
      }
      return (
        <a href={href} target="_blank" rel="noreferrer">
          {children}
        </a>
      );
    },
    // Another site is only contacted by a click: its address could contain parts of the notes.
    img: ({ src, alt }) =>
      typeof src === "string" && /^\/(?![/\\])/.test(src) ? <img src={src} alt={alt} /> : alt,
  };
  return (
    <div className="markdown-body text-sm! leading-6.5! break-words [&>*:first-child]:mt-0 [&>*:last-child]:mb-0">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        urlTransform={wikilinkUrlTransform}
        components={components}
      >
        {preprocessWikilinks(result.answer)}
      </ReactMarkdown>
    </div>
  );
}

const answerSchema = z.object({ title: requiredText(255) });

function SaveAnswer({
  result,
  startOpen,
  onSaved,
}: {
  result: WikiQueryResult;
  startOpen: boolean;
  onSaved: (note: Note) => void;
}) {
  const { t } = useTranslation();
  const [title, setTitle] = useState(result.suggested_title);
  const form = useValidation(answerSchema, { title });
  const [opened, setOpened] = useState(false);
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");

  const save = async () => {
    if (state !== "idle" || !form.validate()) return;
    setState("saving");
    try {
      const { data } = await api.post<Note>("/wiki/save-answer", {
        title: title.trim(),
        content: result.answer,
      });
      setState("saved");
      toast.add({ title: t("wiki.savedToWiki"), type: "success" });
      onSaved(data);
    } catch (err) {
      setState("idle");
      toast.add({ title: getApiError(err), type: "error" });
    }
  };

  if (state === "saved") {
    return (
      <p className="flex items-center gap-1.5 border-t border-border/60 pt-3 text-xs text-muted-foreground">
        <Check className="size-3.5 text-primary" />
        {t("wiki.savedToWiki")}
      </p>
    );
  }
  if (!startOpen && !opened) {
    return (
      <Button
        size="sm"
        variant="ghost"
        className="h-8 rounded-xl px-2 text-xs text-muted-foreground"
        onClick={() => setOpened(true)}
      >
        <FilePlus2 className="size-3.5" />
        {t("wiki.saveToWiki")}
      </Button>
    );
  }
  return (
    <div className="flex flex-wrap items-start gap-2 border-t border-border/60 pt-3">
      <Field {...form.group("title")} className="w-auto min-w-44 flex-1 gap-1">
        <Input
          className="h-8.5 rounded-xl bg-secondary text-xs"
          value={title}
          maxLength={255}
          onChange={(e) => setTitle(e.target.value)}
          placeholder={t("wiki.suggestedTitle")}
          aria-label={t("wiki.suggestedTitle")}
          {...form.field("title")}
        />
        <FieldError {...form.error("title")} />
      </Field>
      <Button
        size="sm"
        className="h-8.5 rounded-xl text-xs"
        disabled={state === "saving"}
        onClick={() => void save()}
      >
        <FilePlus2 className="size-3.5" />
        {state === "saving" ? t("wiki.savingToWiki") : t("wiki.saveToWiki")}
      </Button>
    </div>
  );
}
