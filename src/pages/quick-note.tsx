import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import { useUnsavedChanges } from "@/hooks/use-unsaved-changes";
import { api, getApiError } from "@/lib/api";
import { deriveTitleFromContent, parseFrontmatter } from "@/lib/frontmatter";

// A shortcut URL may be opened repeatedly or by a link preview. Only submit writes a note.
export default function QuickNotePage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [body, setBody] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const changes = useUnsavedChanges(!!body.trim(), () => setBody(""));

  async function save(event: FormEvent) {
    event.preventDefault();
    if (saving || !body.trim()) return;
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
        <Button type="submit" disabled={!body.trim() || saving}>
          {t(saving ? "common.saving" : "common.save")}
        </Button>
      </header>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      <textarea
        autoFocus
        readOnly={saving}
        aria-label={t("notes.newNote")}
        placeholder={t("install.write")}
        value={body}
        onChange={(e) => setBody(e.target.value)}
        className="min-h-0 flex-1 resize-none rounded-2xl bg-card/70 p-5 text-base leading-7 outline-none focus:ring-1 focus:ring-primary/40"
      />
      {changes.dialog}
    </form>
  );
}
