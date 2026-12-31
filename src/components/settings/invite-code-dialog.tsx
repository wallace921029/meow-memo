import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { Check, Copy } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { useCopyText } from "@/hooks/use-copy-text";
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
import { toast } from "@/components/ui/toast";
import type { InviteCode } from "@/types/api";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { numberText, optionalText } from "@/lib/validation";

const MAX_BATCH_SIZE = 100;

type Expiry = "keep" | "never" | "7" | "30" | "90" | "custom";

interface InviteCodeDialogProps {
  open: boolean;
  /** The code to edit; null creates new ones. */
  code: InviteCode | null;
  onOpenChange: (open: boolean) => void;
  onSaved: () => void;
}

export function InviteCodeDialog({ open, code, onOpenChange, onSaved }: InviteCodeDialogProps) {
  return (
    <ResponsiveModal
      open={open}
      onOpenChange={onOpenChange}
      mobileVariant="sheet"
      desktopClassName="sm:max-w-md"
    >
      <InviteCodeForm code={code} onClose={() => onOpenChange(false)} onSaved={onSaved} />
    </ResponsiveModal>
  );
}

function InviteCodeForm({
  code,
  onClose,
  onSaved,
}: {
  code: InviteCode | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useTranslation();
  const [count, setCount] = useState("1");
  const [maxUses, setMaxUses] = useState(code ? String(code.max_uses ?? "") : "1");
  const [expiry, setExpiry] = useState<Expiry>(code?.expires_at ? "keep" : "never");
  const [customDays, setCustomDays] = useState("");
  const [note, setNote] = useState(code?.note ?? "");
  const [submitting, setSubmitting] = useState(false);
  const [created, setCreated] = useState<InviteCode[] | null>(null);

  const form = useValidation(
    z.object({
      count: numberText(1, MAX_BATCH_SIZE),
      maxUses: numberText(1, 100_000, { optional: true }),
      customDays: expiry === "custom" ? numberText(1, 3650) : z.string(),
      note: optionalText(120),
    }),
    { count, maxUses, customDays, note },
  );

  const expiryOptions: Array<{ value: Expiry; label: string }> = [
    ...(code?.expires_at ? [{ value: "keep" as const, label: t("invites.expiryKeep") }] : []),
    { value: "never", label: t("invites.expiryNever") },
    { value: "7", label: t("invites.expiryDays", { days: 7 }) },
    { value: "30", label: t("invites.expiryDays", { days: 30 }) },
    { value: "90", label: t("invites.expiryDays", { days: 90 }) },
    { value: "custom", label: t("invites.expiryCustom") },
  ];

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (submitting || !form.validate()) return;
    setSubmitting(true);
    const payload = {
      max_uses: maxUses.trim() ? Number(maxUses) : null,
      note: note.trim() || null,
      ...(expiry !== "keep" && {
        expires_in_days:
          expiry === "never" ? null : Number(expiry === "custom" ? customDays : expiry),
      }),
    };
    try {
      if (code) {
        await api.patch(`/admin/invite-codes/${code.id}`, payload);
        toast.add({ title: t("invites.updatedToast"), type: "success" });
        onClose();
      } else {
        const res = await api.post<InviteCode[]>("/admin/invite-codes", {
          ...payload,
          count: Number(count),
        });
        setCreated(res.data);
      }
      onSaved();
    } catch (err) {
      toast.add({ title: getApiError(err, t("invites.saveFailed")), type: "error" });
    } finally {
      setSubmitting(false);
    }
  };

  if (created) return <CreatedCodes codes={created} onClose={onClose} />;

  return (
    <ResponsiveModalForm onSubmit={(e) => void handleSubmit(e)}>
      <ResponsiveModalHeader>
        <ResponsiveModalTitle>
          {code ? t("invites.editTitle") : t("invites.createTitle")}
        </ResponsiveModalTitle>
        <ResponsiveModalDescription>
          {code ? <span className="font-mono">{code.code}</span> : t("invites.createDesc")}
        </ResponsiveModalDescription>
      </ResponsiveModalHeader>
      <ResponsiveModalBody className="space-y-4">
        <div className={code ? undefined : "grid grid-cols-2 gap-3"}>
          {!code && (
            <Field {...form.group("count")} className="gap-1.5">
              <FieldLabel htmlFor="invite-count" className="text-xs">
                {t("invites.countLabel")}
              </FieldLabel>
              <Input
                inputMode="numeric"
                id="invite-count"
                value={count}
                onChange={(e) => setCount(e.target.value)}
                className="h-9.5 rounded-xl bg-secondary"
                {...form.field("count")}
              />
              <FieldError {...form.error("count")} />
            </Field>
          )}
          <Field {...form.group("maxUses")} className="gap-1.5">
            <FieldLabel htmlFor="invite-max-uses" className="text-xs">
              {t("invites.maxUsesLabel")}
            </FieldLabel>
            <Input
              inputMode="numeric"
              id="invite-max-uses"
              value={maxUses}
              onChange={(e) => setMaxUses(e.target.value)}
              placeholder={t("invites.maxUsesPlaceholder")}
              className="h-9.5 rounded-xl bg-secondary"
              {...form.field("maxUses")}
            />
            <FieldError {...form.error("maxUses")} />
          </Field>
        </div>
        <p className="-mt-2 text-[11px] leading-4 text-muted-foreground">
          {code ? t("invites.usedHint", { count: code.used_count }) : t("invites.maxUsesHint")}
        </p>

        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <Label className="text-xs">{t("invites.expiryLabel")}</Label>
            {expiry === "keep" && code?.expires_at && (
              <span className="text-[11px] text-muted-foreground tabular-nums">
                {t("invites.expiresAt", {
                  time: dayjs(code.expires_at).format("YYYY-MM-DD HH:mm"),
                })}
              </span>
            )}
          </div>
          <div
            role="group"
            aria-label={t("invites.expiryLabel")}
            className="flex flex-wrap gap-1 rounded-xl bg-secondary p-1"
          >
            {expiryOptions.map((option) => (
              <button
                key={option.value}
                type="button"
                aria-pressed={expiry === option.value}
                onClick={() => setExpiry(option.value)}
                className="h-8 flex-auto rounded-lg px-2.5 text-xs font-medium whitespace-nowrap text-muted-foreground transition-colors hover:text-foreground aria-pressed:bg-card aria-pressed:text-foreground aria-pressed:shadow-xs"
              >
                {option.label}
              </button>
            ))}
          </div>
          {expiry === "custom" && (
            <Input
              inputMode="numeric"
              autoFocus
              value={customDays}
              onChange={(e) => setCustomDays(e.target.value)}
              aria-label={t("invites.customDaysPlaceholder")}
              placeholder={t("invites.customDaysPlaceholder")}
              className="h-9.5 rounded-xl bg-secondary"
              {...form.field("customDays")}
            />
          )}
          {expiry === "custom" && <FieldError {...form.error("customDays")} />}
        </div>

        <Field {...form.group("note")} className="gap-1.5">
          <FieldLabel htmlFor="invite-note" className="text-xs">
            {t("invites.noteLabel")}
          </FieldLabel>
          <Input
            id="invite-note"
            maxLength={120}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder={t("invites.notePlaceholder")}
            className="h-9.5 rounded-xl bg-secondary"
            {...form.field("note")}
          />
          <FieldError {...form.error("note")} />
        </Field>
      </ResponsiveModalBody>
      <ResponsiveModalFooter>
        <Button type="button" variant="outline" className="rounded-xl" onClick={onClose}>
          {t("common.cancel")}
        </Button>
        <Button type="submit" className="rounded-xl" disabled={submitting}>
          {code ? t("common.save") : t("invites.createSubmit")}
        </Button>
      </ResponsiveModalFooter>
    </ResponsiveModalForm>
  );
}

function CreatedCodes({ codes, onClose }: { codes: InviteCode[]; onClose: () => void }) {
  const { t } = useTranslation();
  const { copiedId, copyText } = useCopyText();
  return (
    <>
      <ResponsiveModalHeader>
        <ResponsiveModalTitle>
          {t("invites.createdTitle", { count: codes.length })}
        </ResponsiveModalTitle>
        <ResponsiveModalDescription>{t("invites.createdDesc")}</ResponsiveModalDescription>
      </ResponsiveModalHeader>
      <ResponsiveModalBody>
        <ul className="divide-y divide-border/50 rounded-xl border border-border/70 bg-secondary/50">
          {codes.map((item) => (
            <li key={item.id} className="flex items-center justify-between gap-2 py-1.5 pr-1.5 pl-3">
              <span className="font-mono text-[13px] font-medium tracking-wide select-all">
                {item.code}
              </span>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label={t("invites.copyCode")}
                onClick={() => void copyText(item.id, item.code)}
              >
                {copiedId === item.id ? (
                  <Check className="size-3.5 text-emerald-600" />
                ) : (
                  <Copy className="size-3.5" />
                )}
              </Button>
            </li>
          ))}
        </ul>
      </ResponsiveModalBody>
      <ResponsiveModalFooter>
        <Button type="button" variant="outline" className="rounded-xl" onClick={onClose}>
          {t("invites.done")}
        </Button>
        <Button
          type="button"
          className="rounded-xl"
          onClick={() => void copyText("all", codes.map((item) => item.code).join("\n"))}
        >
          {copiedId === "all" ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
          {t("invites.copyAll")}
        </Button>
      </ResponsiveModalFooter>
    </>
  );
}
