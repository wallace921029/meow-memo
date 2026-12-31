import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { ClipboardPaste, Globe } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import {
  ensureKnowledgeBase,
  parseKnowledgeTags,
  resolvePreferredBaseId,
  setLastKnowledgeBaseId,
} from "@/lib/knowledge";
import type { KnowledgeBase } from "@/types/api";
import { useIsMobile } from "@/hooks/use-mobile";
import { BaseSelect } from "@/components/knowledge/base-select";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { requiredText } from "@/lib/validation";

const schema = z.object({ urls: requiredText() });

export function ImportUrlSheet({
  open,
  bases,
  initialBaseId,
  onClose,
  onBaseCreated,
  onAdded,
}: {
  open: boolean;
  bases: KnowledgeBase[];
  initialBaseId: string | null;
  onClose: () => void;
  onBaseCreated: (base: KnowledgeBase) => void;
  onAdded: (baseId: string) => void;
}) {
  const { t } = useTranslation();
  const isMobile = useIsMobile();
  const [baseId, setBaseId] = useState<string | null>(() =>
    resolvePreferredBaseId(bases, initialBaseId),
  );
  const [urls, setUrls] = useState("");
  const [tags, setTags] = useState("");
  const [urlErrors, setUrlErrors] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);

  const form = useValidation(schema, { urls });

  const pasteClipboard = async () => {
    try {
      const clip = (await navigator.clipboard.readText()).trim();
      if (!clip) {
        toast.add({ title: t("knowledge.clipboardEmpty"), type: "info" });
        return;
      }
      setUrls((prev) => (prev.trim() ? `${prev.trimEnd()}\n${clip}` : clip));
    } catch {
      toast.add({ title: t("knowledge.clipboardDenied"), type: "error" });
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const lines = [...new Set(urls.split(/\s+/).filter(Boolean))];
    if (submitting || !form.validate()) return;
    setSubmitting(true);
    try {
      const { base, created } = await ensureKnowledgeBase(
        bases,
        baseId,
        t("knowledge.defaultBaseName"),
      );
      if (created) onBaseCreated(base);
      setLastKnowledgeBaseId(base.id);

      const failed: string[] = [];
      const errors: string[] = [];
      const parsedTags = parseKnowledgeTags(tags);
      for (const url of lines) {
        try {
          await api.post("/knowledge/documents/url", {
            base_id: base.id,
            url,
            tags: parsedTags,
          });
        } catch (err) {
          failed.push(url);
          errors.push(`${url}: ${getApiError(err)}`);
        }
      }
      setUrls(failed.join("\n"));
      setUrlErrors(errors);
      if (failed.length < lines.length) onAdded(base.id);
      if (failed.length) return;
      toast.add({ title: t("knowledge.pagesAdded", { count: lines.length }), type: "success" });
      onClose();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setSubmitting(false);
    }
  };

  const formFields = (
    <div className="space-y-4">
      {bases.length > 0 ? (
        <div className="space-y-1.5">
          <Label htmlFor="knowledge-url-base" className="text-xs">
            {t("knowledge.addTo")}
          </Label>
          <BaseSelect
            id="knowledge-url-base"
            bases={bases}
            value={baseId}
            onChange={(next) => {
              setBaseId(next);
              setLastKnowledgeBaseId(next);
            }}
            disabled={submitting}
          />
        </div>
      ) : (
        <p className="rounded-xl bg-secondary/70 px-3 py-2 text-xs text-muted-foreground">
          {t("knowledge.autoBaseHint", { name: t("knowledge.defaultBaseName") })}
        </p>
      )}

      <Field {...form.group("urls")} className="gap-1.5">
        <div className="flex items-center justify-between gap-2">
          <FieldLabel htmlFor="knowledge-add-urls" className="text-xs">
            {t("knowledge.urlLabel")}
          </FieldLabel>
          <button
            type="button"
            disabled={submitting}
            onClick={() => void pasteClipboard()}
            className="inline-flex items-center gap-1 rounded-lg bg-primary/10 px-2.5 py-1 text-[11.5px] font-medium text-primary transition-colors hover:bg-primary/15 active:scale-[0.98]"
          >
            <ClipboardPaste className="size-3.5" />
            {t("knowledge.pasteClipboard")}
          </button>
        </div>
        <Textarea
          id="knowledge-add-urls"
          rows={3}
          inputMode="url"
          autoFocus={!isMobile}
          value={urls}
          onChange={(e) => setUrls(e.target.value)}
          placeholder="https://example.com/article"
          className="max-h-40 rounded-xl bg-secondary text-sm break-all"
          {...form.field("urls")}
        />
        <FieldError {...form.error("urls")} />
        <FieldError
          className="text-xs break-all"
          errors={urlErrors.map((message) => ({ message }))}
        />
        <p className="px-1 text-[11px] leading-4 text-muted-foreground">
          {t("knowledge.urlHint")}
        </p>
      </Field>

      <div className="space-y-1.5">
        <Label htmlFor="knowledge-url-tags" className="text-xs">
          {t("knowledge.tagsLabel")}
        </Label>
        <Input
          id="knowledge-url-tags"
          value={tags}
          onChange={(e) => setTags(e.target.value)}
          placeholder={t("knowledge.tagsPlaceholder")}
          className="h-9.5 rounded-xl bg-secondary"
        />
      </div>
    </div>
  );

  const actions = (
    <>
      <Button
        type="button"
        variant="outline"
        className="rounded-xl"
        disabled={submitting}
        onClick={onClose}
      >
        {t("common.cancel")}
      </Button>
      <Button type="submit" className="rounded-xl" disabled={submitting}>
        {t(submitting ? "knowledge.submitting" : "knowledge.importWebSubmit")}
      </Button>
    </>
  );

  if (isMobile) {
    return (
      <Sheet open={open} onOpenChange={(next) => !next && !submitting && onClose()}>
        <SheetContent
          side="bottom"
          showCloseButton={!submitting}
          className="max-h-[88dvh] gap-0 rounded-t-[24px] p-0 pb-[calc(env(safe-area-inset-bottom)+14px)]"
        >
          <div className="flex justify-center pt-2.5 pb-1">
            <span className="h-1 w-9 rounded-full bg-foreground/15" />
          </div>
          <form noValidate onSubmit={(e) => void submit(e)} className="flex min-h-0 flex-1 flex-col">
            <SheetHeader className="px-5 pt-2 pb-3 text-left">
              <SheetTitle className="flex items-center gap-2 text-base font-bold">
                <Globe className="size-4 text-primary" />
                {t("knowledge.actionWeb")}
              </SheetTitle>
              <SheetDescription className="text-xs">
                {t("knowledge.actionWebDesc")}
              </SheetDescription>
            </SheetHeader>
            <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-4">{formFields}</div>
            <div className="grid grid-cols-2 gap-2.5 border-t border-border/60 px-5 pt-3">
              {actions}
            </div>
          </form>
        </SheetContent>
      </Sheet>
    );
  }

  return (
    <Dialog open={open} onOpenChange={(next) => !next && !submitting && onClose()}>
      <DialogContent className="rounded-2xl sm:max-w-md" showCloseButton={!submitting}>
        <form noValidate onSubmit={(e) => void submit(e)} className="flex min-h-0 flex-col gap-4">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Globe className="size-4 text-primary" />
              {t("knowledge.actionWeb")}
            </DialogTitle>
            <DialogDescription className="text-xs">
              {t("knowledge.actionWebDesc")}
            </DialogDescription>
          </DialogHeader>
          <DialogBody>{formFields}</DialogBody>
          <DialogFooter>{actions}</DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
