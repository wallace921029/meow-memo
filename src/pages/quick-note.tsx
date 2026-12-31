import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import { useUnsavedChanges } from "@/hooks/use-unsaved-changes";
import { api, getApiError } from "@/lib/api";
import { deriveTitleFromContent, parseFrontmatter } from "@/lib/frontmatter";
import { FieldError } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { requiredText } from "@/lib/validation";

const schema = z.object({ body: requiredText() });

// A shortcut URL may be opened repeatedly or by a link preview. Only submit writes a note.
export default function QuickNotePage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [body, setBody] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const changes = useUnsavedChanges(!!body.trim(), () => setBody(""));

  const form = useValidation(schema, { body });

  async function save(event: FormEvent) {
    event.preventDefault();
    if (saving || !form.validate()) return;
    setSaving(true);
    try {
      const { data } = await api.post<{ id: string }>("/notes", {
        title: deriveTitleFromContent(body) || t("notes.untitled"),
        content: body,
        tags: parseFrontmatter(body).tags,
      });
      changes.release();
      void navigate(`/notes?id=${data.id}`, { replace: true });
    } catch (err) {
      setError(getApiError(err, t("notes.createFailed")));
      setSaving(false);
    }
  }

  return (
    <form
      noValidate
      className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-4 p-4 pb-[max(1rem,env(safe-area-inset-bottom))]"
      onSubmit={save}
    >
      <header className="flex items-center justify-between">
        <Button
          type="button"
          variant="ghost"
          disabled={saving}
          onClick={() => navigate("/notes", { replace: true })}
        >
          {t("common.cancel")}
        </Button>
        <h1 className="font-semibold">{t("notes.newNote")}</h1>
        <Button type="submit" disabled={saving}>
          {t(saving ? "common.saving" : "common.save")}
        </Button>
      </header>
      {error && (
        <FieldError>{error}</FieldError>
      )}
      <textarea
        autoFocus
        readOnly={saving}
        aria-label={t("notes.newNote")}
        placeholder={t("install.write")}
        value={body}
        onChange={(e) => setBody(e.target.value)}
        className="min-h-0 flex-1 resize-none rounded-2xl bg-card/70 p-5 text-base leading-7 outline-none focus:ring-1 focus:ring-primary/40 aria-invalid:ring-2 aria-invalid:ring-destructive/40"
        {...form.field("body")}
      />
      <FieldError {...form.error("body")} />
      {changes.dialog}
    </form>
  );
}
