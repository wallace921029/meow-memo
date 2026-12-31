import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api, getApiError } from "@/lib/api";
import { sourceLink, toQuote, type ExcerptSource } from "@/lib/excerpt";
import type { MemoryTier, Note } from "@/types/api";
import { LinkedNotePicker } from "@/components/memories/linked-note-picker";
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
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { requiredText } from "@/lib/validation";

type Destination = "newNote" | "note" | "memory";

const DESTINATIONS = ["newNote", "note", "memory"] as const;
const TIERS = ["short", "mid", "long"] as const;
const tierLabels = {
  short: "memories.tierShortLabel",
  mid: "memories.tierMidLabel",
  long: "memories.tierLongLabel",
} as const;

function Choice<T extends string>({
  values,
  selected,
  label,
  onSelect,
}: {
  values: readonly T[];
  selected: T;
  label: (value: T) => string;
  onSelect: (value: T) => void;
}) {
  return (
    <div className="grid grid-cols-3 gap-0.5 rounded-xl bg-muted/70 p-0.5">
      {values.map((value) => (
        <button
          key={value}
          type="button"
          aria-pressed={selected === value}
          onClick={() => onSelect(value)}
          className="rounded-[10px] py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground aria-pressed:bg-card aria-pressed:text-foreground aria-pressed:shadow-2xs"
        >
          {label(value)}
        </button>
      ))}
    </div>
  );
}

export function ExcerptDialog({
  source,
  text: quoted,
  onClose,
}: {
  source: ExcerptSource;
  text: string;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [destination, setDestination] = useState<Destination>("newNote");
  const [text, setText] = useState(quoted.trim());
  const [comment, setComment] = useState("");
  const [title, setTitle] = useState(source.title);
  const [noteId, setNoteId] = useState("");
  const [tier, setTier] = useState<MemoryTier>("mid");
  const [saving, setSaving] = useState(false);

  const label = source.page
    ? t("knowledge.sourcePage", { title: source.title, page: source.page })
    : t("knowledge.sourceTitle", { title: source.title });

  const form = useValidation(
    z.object({
      title: destination === "newNote" ? requiredText(255) : z.string(),
      noteId:
        destination === "note"
          ? z.string().min(1, { error: () => t("validation.note") })
          : z.string(),
      text: requiredText(),
    }),
    { title, noteId, text },
  );

  const save = async () => {
    const link = sourceLink(source, label);
    const thoughts = comment.trim();
    if (destination === "memory") {
      const content = [text.trim(), thoughts, `${t("knowledge.source")}${link}`];
      await api.post("/memories", {
        tier,
        content: content.filter(Boolean).join("\n\n"),
        tags: source.tags,
      });
      return t("knowledge.excerptMemorySaved");
    }
    const quote = [toQuote(text), `— ${link}`, thoughts].filter(Boolean).join("\n\n");
    if (destination === "newNote") {
      const { data } = await api.post<Note>("/notes", {
        title: title.trim(),
        content: quote,
        tags: source.tags,
      });
      return t("knowledge.excerptNoteSaved", { title: data.title });
    }
    // Read it now, so that nothing written in the meantime is lost.
    const { data: note } = await api.get<Note>(`/notes/${noteId}`);
    const addition =
      note.note_type === "txt" ? [text.trim(), `— ${label}`, thoughts].filter(Boolean).join("\n\n") : quote;
    await api.patch(`/notes/${noteId}`, {
      content: note.content.trim() ? `${note.content.trimEnd()}\n\n${addition}\n` : addition,
      expected_version: note.version,
    });
    return t("knowledge.excerptNoteSaved", { title: note.title });
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!form.validate()) return;
    setSaving(true);
    try {
      toast.add({ title: await save(), type: "success" });
      onClose();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setSaving(false);
    }
  };

  return (
    <ResponsiveModal
      open
      onOpenChange={(next) => !next && !saving && onClose()}
      mobileVariant="sheet"
      desktopClassName="sm:max-w-lg"
    >
      <ResponsiveModalForm onSubmit={(e) => void submit(e)}>
        <ResponsiveModalHeader>
          <ResponsiveModalTitle>{t("knowledge.excerpt")}</ResponsiveModalTitle>
          <ResponsiveModalDescription className="truncate text-xs">
            {t("knowledge.source")}
            {label}
          </ResponsiveModalDescription>
        </ResponsiveModalHeader>
        <ResponsiveModalBody className="space-y-4">
            <Choice
              values={DESTINATIONS}
              selected={destination}
              onSelect={(next) => {
                setDestination(next);
                form.reset();
              }}
              label={(value) =>
                t(
                  value === "newNote"
                    ? "knowledge.toNewNote"
                    : value === "note"
                      ? "knowledge.toNote"
                      : "knowledge.toMemory",
                )
              }
            />
            {destination === "newNote" && (
              <Field {...form.group("title")} className="gap-1.5">
                <FieldLabel htmlFor="excerpt-title" className="text-xs">
                  {t("knowledge.noteTitle")}
                </FieldLabel>
                <Input
                  id="excerpt-title"
                  maxLength={255}
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  className="h-9.5 rounded-xl bg-secondary"
                  {...form.field("title")}
                />
                <FieldError {...form.error("title")} />
              </Field>
            )}
            {destination === "note" && (
              <LinkedNotePicker
                required
                label={t("knowledge.appendTo")}
                value={noteId}
                onChange={setNoteId}
                group={form.group("noteId")}
                field={form.field("noteId")}
                error={form.error("noteId")}
              />
            )}
            {destination === "memory" && (
              <Choice
                values={TIERS}
                selected={tier}
                onSelect={setTier}
                label={(value) => t(tierLabels[value])}
              />
            )}
            <Field {...form.group("text")} className="gap-1.5">
              <FieldLabel htmlFor="excerpt-text" className="text-xs">
                {t("knowledge.excerptText")}
              </FieldLabel>
              <Textarea
                id="excerpt-text"
                rows={6}
                value={text}
                onChange={(e) => setText(e.target.value)}
                className="max-h-56 rounded-xl bg-secondary text-sm"
                {...form.field("text")}
              />
              <FieldError {...form.error("text")} />
            </Field>
            <div className="space-y-1.5">
              <Label htmlFor="excerpt-comment" className="text-xs">
                {t("knowledge.comment")}
              </Label>
              <Textarea
                id="excerpt-comment"
                rows={2}
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                className="max-h-40 rounded-xl bg-secondary text-sm"
              />
            </div>
        </ResponsiveModalBody>
        <ResponsiveModalFooter>
          <Button
            type="button"
            variant="outline"
            className="rounded-xl"
            disabled={saving}
            onClick={onClose}
          >
            {t("common.cancel")}
          </Button>
          <Button type="submit" className="rounded-xl" disabled={saving}>
            {t(saving ? "common.saving" : "common.save")}
          </Button>
        </ResponsiveModalFooter>
      </ResponsiveModalForm>
    </ResponsiveModal>
  );
}
