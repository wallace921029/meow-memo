import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { ChevronLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DialogBody, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { DEFAULT_SHORT_DAYS, MAX_TTL_DAYS, MemoryExpiry, TTL_NEVER } from "./memory-expiry";
import { LinkedNotePicker } from "./linked-note-picker";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import { api, getApiError } from "@/lib/api";
import type { Memory, MemoryTier } from "@/types/api";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { numberText, optionalText, requiredText } from "@/lib/validation";

interface MemoryEditorProps {
  page?: boolean;
  memory?: Memory;
  defaultTier: MemoryTier;
  onCancel: () => void;
  onSaved: () => void;
}

const schema = z.object({
  summary: optionalText(255),
  content: requiredText(),
  ttlDays: numberText(1, MAX_TTL_DAYS).nullable(),
});

const tierLabels = {
  short: "memories.tierShortLabel",
  mid: "memories.tierMidLabel",
  long: "memories.tierLongLabel",
} as const;

export function MemoryEditor({ page, memory, defaultTier, onCancel, onSaved }: MemoryEditorProps) {
  const { t } = useTranslation();
  const [tier, setTier] = useState(memory?.tier ?? defaultTier);
  const [summary, setSummary] = useState(memory?.summary ?? "");
  const [content, setContent] = useState(memory?.content ?? "");
  const [importance, setImportance] = useState(memory?.importance ?? 3);
  const [tags, setTags] = useState(memory?.tags.join(", ") ?? "");
  const [ttlDays, setTtlDays] = useState<string | null>(null);
  const [linkedNoteId, setLinkedNoteId] = useState(memory?.linked_note_id ?? "");
  const [saving, setSaving] = useState(false);

  const form = useValidation(schema, {
    summary,
    content,
    ttlDays: ttlDays === TTL_NEVER ? null : ttlDays,
  });

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving || !form.validate()) return;
    const element = event.currentTarget;
    const payload = {
      tier: memory?.tier === tier ? undefined : tier,
      summary: summary.trim() || null,
      content: content.trim(),
      importance,
      tags: tags.split(/[,，]/).map((tag) => tag.trim()).filter(Boolean),
      linked_note_id: (memory?.linked_note_id ?? "") === linkedNoteId ? undefined : linkedNoteId || null,
      ttl_days: ttlDays === TTL_NEVER ? 0 : ttlDays !== null ? Number(ttlDays)
        : tier === "short" && memory?.tier !== tier ? DEFAULT_SHORT_DAYS : undefined,
    };
    setSaving(true);
    try {
      if (memory) await api.patch(`/memories/${memory.id}`, payload);
      else await api.post("/memories", payload);
      toast.add({ title: t(memory ? "memories.updatedToast" : "memories.createdToast"), type: "success" });
      if (element.isConnected) onSaved();
    } catch (err) {
      toast.add({ title: getApiError(err, t("memories.saveFailed")), type: "error" });
    } finally {
      setSaving(false);
    }
  }

  const title = t(memory ? "memories.editDialogTitle" : "memories.createDialogTitle");
  const saveButton = (
    <Button type="submit" className="rounded-xl px-4" disabled={saving}>
      {saving ? t("common.saving") : t("common.save")}
    </Button>
  );
  const writing = (
    <div className="space-y-4">
      <Field {...form.group("summary")}>
        <FieldLabel htmlFor="memory-summary" className="md:text-xs">{t("memories.summaryLabel")}</FieldLabel>
        <Input
          id="memory-summary"
          value={summary}
          onChange={(event) => setSummary(event.target.value)}
          placeholder={t("memories.summaryPlaceholder")}
          className="h-11 rounded-xl bg-card md:h-9.5 md:bg-secondary"
          {...form.field("summary")}
        />
        <FieldError {...form.error("summary")} />
      </Field>
      <Field {...form.group("content")}>
        <FieldLabel htmlFor="memory-content" className="md:text-xs">{t("memories.contentLabel")}</FieldLabel>
        <Textarea
          id="memory-content"
          rows={4}
          value={content}
          onChange={(event) => setContent(event.target.value)}
          placeholder={t("memories.contentPlaceholder")}
          className="min-h-36 rounded-xl bg-card leading-relaxed max-md:resize-none md:min-h-20 md:bg-secondary"
          {...form.field("content")}
        />
        <FieldError {...form.error("content")} />
      </Field>
    </div>
  );

  const levels = (
    <div className="grid gap-4 sm:grid-cols-2">
      <fieldset className="min-w-0">
        <legend className="mb-2 text-sm font-medium md:text-xs">{t("memories.tierLabel")}</legend>
        <div className="grid grid-cols-3 gap-1 rounded-xl bg-secondary p-1">
          {(["short", "mid", "long"] as const).map((value) => (
            <button
              key={value}
              type="button"
              aria-pressed={tier === value}
              onClick={() => {
                if (value === tier) return;
                setTier(value);
                setTtlDays(null);
              }}
              className="rounded-lg py-2 text-sm font-medium text-muted-foreground transition-colors aria-pressed:bg-card aria-pressed:text-foreground aria-pressed:shadow-xs md:py-1.5 md:text-xs"
            >
              {t(tierLabels[value])}
            </button>
          ))}
        </div>
        <MemoryExpiry key={tier} tier={tier} memory={memory} days={ttlDays} onChange={setTtlDays}
          group={form.group("ttlDays")} field={form.field("ttlDays")} error={form.error("ttlDays")}
          onConfirm={() => form.validate("ttlDays")} />
      </fieldset>
      <fieldset className="min-w-0">
        <legend className="mb-2 text-sm font-medium md:text-xs">{t("memories.importanceLabel")}</legend>
        <div className="grid grid-cols-5 gap-1 rounded-xl bg-secondary p-1">
          {[1, 2, 3, 4, 5].map((value) => (
            <button
              key={value}
              type="button"
              aria-pressed={importance === value}
              onClick={() => setImportance(value)}
              className="rounded-lg py-2 text-sm font-semibold text-muted-foreground transition-colors aria-pressed:bg-primary aria-pressed:text-primary-foreground aria-pressed:shadow-xs md:py-1.5 md:text-xs"
            >
              {value}
            </button>
          ))}
        </div>
      </fieldset>
    </div>
  );

  const Body = page ? "div" : DialogBody;

  return (
    <form noValidate onSubmit={save} className={page ? "flex min-h-0 flex-1 flex-col" : "flex min-h-0 flex-col gap-4"}>
      {page ? (
        <header className="relative flex h-13 shrink-0 items-center justify-center border-b border-border/60">
          <button
            type="button"
            aria-label={t("memories.backToList")}
            onClick={onCancel}
            disabled={saving}
            className="absolute left-1 grid size-11 place-items-center rounded-xl text-primary active:bg-accent"
          >
            <ChevronLeft className="size-6" />
          </button>
          <h1 className="text-base font-semibold">{title}</h1>
          <div className="absolute right-3">{saveButton}</div>
        </header>
      ) : (
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{t("memories.editorDialogDesc")}</DialogDescription>
        </DialogHeader>
      )}
      <Body
        className={
          page
            ? "min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pt-5 pb-[calc(2rem+env(safe-area-inset-bottom))]"
            : undefined
        }
      >
        <div className="mx-auto max-w-xl space-y-5 md:space-y-4">
          {page ? writing : levels}
          {page ? levels : writing}
          <div className="space-y-2">
            <Label htmlFor="memory-tags" className="md:text-xs">{t("memories.tagsLabel")}</Label>
            <Input
              id="memory-tags"
              value={tags}
              onChange={(event) => setTags(event.target.value)}
              placeholder="preference, coding"
              className="h-11 rounded-xl bg-card md:h-9.5 md:bg-secondary"
            />
          </div>
          <LinkedNotePicker value={linkedNoteId} onChange={setLinkedNoteId} />
        </div>
      </Body>
      {!page && (
        <DialogFooter>
          <Button type="button" variant="outline" className="rounded-xl" onClick={onCancel}>
            {t("common.cancel")}
          </Button>
          {saveButton}
        </DialogFooter>
      )}
    </form>
  );
}
