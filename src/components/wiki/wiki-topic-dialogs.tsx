import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Check, LoaderCircle } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import type { WikiTopic } from "@/lib/wiki-topics";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import {
  ResponsiveModal,
  ResponsiveModalBody,
  ResponsiveModalDescription,
  ResponsiveModalFooter,
  ResponsiveModalForm,
  ResponsiveModalHeader,
  ResponsiveModalTitle,
} from "@/components/ui/responsive-modal";
import { toast } from "@/components/ui/toast";
import type { WikiTopicSuggestions } from "@/types/api";
import { Field, FieldError } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { requiredText } from "@/lib/validation";

const MAX_NAME_LENGTH = 30;
const schema = z.object({ name: requiredText(MAX_NAME_LENGTH) });

/** The number of entries by the name of the topic. */
export type TopicCounts = ReadonlyMap<string, number>;

interface DialogProps {
  onClose: () => void;
  onChanged: () => void;
}

interface MoveTarget {
  id: string;
  title: string;
  topic: WikiTopic | null;
}

export function MoveToTopicDialog({
  target,
  topics,
  onClose,
  onChanged,
}: DialogProps & { target: MoveTarget | null; topics: WikiTopic[] }) {
  return (
    <ResponsiveModal open={target !== null} onOpenChange={(open) => !open && onClose()}>
      {target && (
        <MoveToTopicForm
          key={target.id}
          target={target}
          topics={topics}
          onClose={onClose}
          onChanged={onChanged}
        />
      )}
    </ResponsiveModal>
  );
}

function MoveToTopicForm({
  target,
  topics,
  onClose,
  onChanged,
}: DialogProps & { target: MoveTarget; topics: WikiTopic[] }) {
  const { t } = useTranslation();
  const [newName, setNewName] = useState("");
  const [saving, setSaving] = useState(false);

  const form = useValidation(schema, { name: newName });

  const move = async (topic: string | null) => {
    if (saving) return;
    setSaving(true);
    try {
      await api.post("/wiki/topics/assign", {
        assignments: [{ note_id: target.id, topic, pinned: true }],
      });
      toast.add({
        title: topic ? t("wiki.movedToTopic", { topic }) : t("wiki.movedOutOfTopic"),
        type: "success",
      });
      onChanged();
      onClose();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
      setSaving(false);
    }
  };

  const choice = (topic: WikiTopic | null) => {
    const current = (topic?.id ?? null) === (target.topic?.id ?? null);
    return (
      <button
        key={topic?.id ?? "none"}
        type="button"
        disabled={current || saving}
        onClick={() => void move(topic?.name ?? null)}
        className={`flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-[13px] font-medium transition-colors ${
          current ? "bg-primary/10 text-primary" : "hover:bg-foreground/[0.045]"
        }`}
      >
        <span className="min-w-0 flex-1 truncate">{topic?.name ?? t("wiki.noTopic")}</span>
        {current && <Check className="size-3.5 shrink-0" />}
      </button>
    );
  };

  return (
    <ResponsiveModalForm
      onSubmit={(e) => {
        e.preventDefault();
        if (form.validate()) void move(newName.trim());
      }}
    >
      <ResponsiveModalHeader>
        <ResponsiveModalTitle>{t("wiki.moveToTopic")}</ResponsiveModalTitle>
        <ResponsiveModalDescription className="truncate">{target.title}</ResponsiveModalDescription>
      </ResponsiveModalHeader>
      <ResponsiveModalBody className="max-h-72 space-y-0.5">
        {topics.map(choice)}
        {choice(null)}
      </ResponsiveModalBody>
      <ResponsiveModalFooter className="items-start">
        <Field {...form.group("name")} className="min-w-0 flex-1 gap-1">
          <Input
            value={newName}
            maxLength={MAX_NAME_LENGTH}
            onChange={(e) => setNewName(e.target.value)}
            placeholder={t("wiki.newTopicPlaceholder")}
            aria-label={t("wiki.newTopicPlaceholder")}
            className="h-9 rounded-xl text-xs"
            {...form.field("name")}
          />
          <FieldError {...form.error("name")} />
        </Field>
        <Button
          type="submit"
          size="sm"
          className="h-9 shrink-0 rounded-xl text-xs"
          disabled={saving}
        >
          {t("wiki.createAndMove")}
        </Button>
      </ResponsiveModalFooter>
    </ResponsiveModalForm>
  );
}

export function RenameTopicDialog({
  topic,
  onClose,
  onChanged,
}: DialogProps & { topic: WikiTopic | null }) {
  return (
    <ResponsiveModal open={topic !== null} onOpenChange={(open) => !open && onClose()}>
      {topic && (
        <RenameTopicForm key={topic.id} topic={topic} onClose={onClose} onChanged={onChanged} />
      )}
    </ResponsiveModal>
  );
}

function RenameTopicForm({ topic, onClose, onChanged }: DialogProps & { topic: WikiTopic }) {
  const { t } = useTranslation();
  const [name, setName] = useState(topic.name);
  const [saving, setSaving] = useState(false);

  const form = useValidation(schema, { name });

  const save = async () => {
    if (saving || !form.validate()) return;
    setSaving(true);
    try {
      await api.patch(`/wiki/topics/${topic.id}`, { name: name.trim() });
      onChanged();
      onClose();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
      setSaving(false);
    }
  };

  return (
    <ResponsiveModalForm
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <ResponsiveModalHeader>
        <ResponsiveModalTitle>{t("wiki.renameTopic")}</ResponsiveModalTitle>
      </ResponsiveModalHeader>
      <ResponsiveModalBody>
        <Field {...form.group("name")}>
          <Input
            autoFocus
            value={name}
            maxLength={MAX_NAME_LENGTH}
            aria-label={t("wiki.renameTopic")}
            onChange={(e) => setName(e.target.value)}
            className="h-9 rounded-xl text-sm"
            {...form.field("name")}
          />
          <FieldError {...form.error("name")} />
        </Field>
      </ResponsiveModalBody>
      <ResponsiveModalFooter>
        <Button type="button" variant="outline" size="sm" className="rounded-xl" onClick={onClose}>
          {t("common.cancel")}
        </Button>
        <Button
          type="submit"
          size="sm"
          className="rounded-xl"
          disabled={saving || name.trim() === topic.name}
        >
          {saving ? t("common.saving") : t("common.save")}
        </Button>
      </ResponsiveModalFooter>
    </ResponsiveModalForm>
  );
}

/** Lets the model go over the topics. Entries are moved only once the user has confirmed. */
export function OrganizeTopicsDialog({
  open,
  counts,
  onClose,
  onChanged,
}: DialogProps & { open: boolean; counts: TopicCounts }) {
  return (
    <ResponsiveModal
      open={open}
      onOpenChange={(next) => !next && onClose()}
      desktopClassName="sm:max-w-xl"
    >
      {open && <OrganizeTopicsForm counts={counts} onClose={onClose} onChanged={onChanged} />}
    </ResponsiveModal>
  );
}

function OrganizeTopicsForm({ counts, onClose, onChanged }: DialogProps & { counts: TopicCounts }) {
  const { t } = useTranslation();
  const [proposal, setProposal] = useState<WikiTopicSuggestions | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  // The choices of the user by entry, where "" leaves it without a topic.
  const [choices, setChoices] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    // The delay keeps a remount from asking the model twice.
    const timer = window.setTimeout(async () => {
      try {
        const { data } = await api.post<WikiTopicSuggestions>("/wiki/topics/suggest", null, {
          signal: controller.signal,
        });
        setProposal(data);
      } catch (err) {
        if (!controller.signal.aborted) setError(getApiError(err));
      }
    }, 50);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [attempt]);

  const suggestions = useMemo(
    () =>
      // Entries for one topic next to each other, those without a proposal at the end.
      [...(proposal?.suggestions ?? [])].sort((a, b) =>
        a.topic && b.topic ? a.topic.localeCompare(b.topic) : Number(!a.topic) - Number(!b.topic),
      ),
    [proposal],
  );
  const names = useMemo(
    () => [...new Set([...counts.keys(), ...suggestions.flatMap((s) => (s.topic ? [s.topic] : []))])],
    [counts, suggestions],
  );

  const rows = suggestions.map((s) => ({
    ...s,
    chosen: (choices[s.note_id] ?? s.topic) || null,
    pinned: s.note_id in choices,
  }));
  const moves = rows.filter((row) => row.chosen !== row.current);
  // A row that the user put back is sent too, so that it is not proposed again.
  const assignments = rows
    .filter((row) => row.pinned || row.chosen !== row.current)
    .map(({ note_id, chosen, pinned }) => ({ note_id, topic: chosen, pinned }));

  const removed = [...counts].flatMap(([name, count]) =>
    moves.filter((row) => row.current === name).length === count &&
    !moves.some((row) => row.chosen === name)
      ? [name]
      : [],
  );

  const apply = async () => {
    if (saving || assignments.length === 0) return;
    setSaving(true);
    try {
      const { data } = await api.post<{ changed: number }>("/wiki/topics/assign", {
        assignments,
        reviewed: true,
      });
      toast.add({ title: t("wiki.organized", { count: data.changed }), type: "success" });
      onChanged();
      onClose();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
      setSaving(false);
    }
  };

  return (
    <>
      <ResponsiveModalHeader>
        <ResponsiveModalTitle>{t("wiki.organizeTitle")}</ResponsiveModalTitle>
        <ResponsiveModalDescription>{t("wiki.organizeDesc")}</ResponsiveModalDescription>
      </ResponsiveModalHeader>
      <ResponsiveModalBody className="max-h-[60vh] space-y-1">
        {error ? (
          <div className="space-y-3 py-8 text-center">
            <p className="text-xs text-destructive">{error}</p>
            <Button
              size="sm"
              variant="outline"
              className="rounded-xl"
              onClick={() => {
                setError(null);
                setAttempt((n) => n + 1);
              }}
            >
              {t("wiki.organizeRetry")}
            </Button>
          </div>
        ) : !proposal ? (
          <div className="flex items-center justify-center gap-2 py-10 text-xs text-muted-foreground">
            <LoaderCircle className="size-4 animate-spin" />
            {t("wiki.organizing")}
          </div>
        ) : suggestions.length === 0 ? (
          <p className="py-10 text-center text-xs text-muted-foreground">
            {t("wiki.organizeNothing")}
          </p>
        ) : (
          <>
            {rows.map((s) => (
              <div key={s.note_id} className="flex items-center gap-3 py-0.5">
                <span className="min-w-0 flex-1 truncate text-[13px] font-medium">{s.title}</span>
                {s.current && (
                  <span className="max-w-28 shrink-0 truncate text-[11px] text-muted-foreground">
                    {s.current} →
                  </span>
                )}
                <NativeSelect
                  size="sm"
                  aria-label={s.title}
                  className="w-44 shrink-0"
                  value={s.chosen ?? ""}
                  onChange={(e) =>
                    setChoices((prev) => ({ ...prev, [s.note_id]: e.target.value }))
                  }
                >
                  {names.map((name) => (
                    <NativeSelectOption key={name} value={name}>
                      {counts.has(name) ? name : t("wiki.newTopicOption", { topic: name })}
                    </NativeSelectOption>
                  ))}
                  <NativeSelectOption value="">{t("wiki.noTopic")}</NativeSelectOption>
                </NativeSelect>
              </div>
            ))}
            {removed.length > 0 && (
              <p className="pt-2 text-[11px] text-muted-foreground">
                {t("wiki.organizeRemoved", { topics: removed.join("、") })}
              </p>
            )}
            {proposal.remaining > 0 && (
              <p className="pt-2 text-[11px] text-muted-foreground">
                {t("wiki.organizeRemaining", { count: proposal.remaining })}
              </p>
            )}
          </>
        )}
      </ResponsiveModalBody>
      <ResponsiveModalFooter>
        <Button variant="outline" size="sm" className="rounded-xl" onClick={onClose}>
          {t("common.cancel")}
        </Button>
        <Button
          size="sm"
          className="rounded-xl"
          disabled={saving || assignments.length === 0}
          onClick={() => void apply()}
        >
          {saving ? t("common.saving") : t("wiki.organizeApply", { count: moves.length })}
        </Button>
      </ResponsiveModalFooter>
    </>
  );
}
