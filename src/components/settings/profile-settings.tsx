import { useState, type FormEvent } from "react";
import { Check } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useAuth } from "@/context/auth-context";
import { getApiError } from "@/lib/api";
import { AVATAR_PRESETS, type User } from "@/types/api";
import { AccountSummary } from "@/components/settings/account-summary";
import { Button } from "@/components/ui/button";
import { CatAvatar } from "@/components/ui/cat-avatar";
import { Input } from "@/components/ui/input";
import { toast } from "@/components/ui/toast";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { optionalText } from "@/lib/validation";

const schema = z.object({ nickname: optionalText(32) });

interface ProfileSettingsProps {
  user: User;
  onFinish?: () => void;
}

export function ProfileSettings({ user, onFinish }: ProfileSettingsProps) {
  const { t } = useTranslation();
  const { updateProfile } = useAuth();
  const [nickname, setNickname] = useState(user.nickname ?? "");
  const [avatar, setAvatar] = useState(user.avatar);
  const [saving, setSaving] = useState(false);
  const name = nickname.trim() || null;
  const changed = name !== user.nickname || avatar !== user.avatar;

  const form = useValidation(schema, { nickname });

  const nicknameField = form.field("nickname");

  function cancel() {
    if (onFinish) return onFinish();
    setNickname(user.nickname ?? "");
    setAvatar(user.avatar);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!changed || saving || !form.validate()) return;
    const element = event.currentTarget;
    setSaving(true);
    try {
      await updateProfile({ nickname: name, avatar });
      if (!element.isConnected) return;
      setNickname(name ?? "");
      onFinish?.();
      toast.add({ title: t("settings.profileSaved"), type: "success" });
    } catch (error) {
      toast.add({ title: getApiError(error), type: "error" });
    } finally {
      setSaving(false);
    }
  }

  return (
    <form noValidate onSubmit={save} className="@container space-y-4 sm:space-y-7">
      <div className="rounded-2xl border border-primary/10 bg-linear-to-r from-primary/10 to-card/70 px-4 py-4 sm:px-5">
        <AccountSummary user={{ ...user, avatar, nickname: name }} />
      </div>

      <Field {...form.group("nickname")} className="max-w-md gap-2.5">
        <FieldLabel htmlFor="nickname">{t("settings.nickname")}</FieldLabel>
        <div className="relative">
          <Input
            id="nickname"
            autoComplete="nickname"
            value={nickname}
            onChange={(e) => setNickname(e.target.value)}
            placeholder={user.username}
            maxLength={32}
            disabled={saving}
            className="h-10 rounded-xl bg-card/60 pr-14"
            {...nicknameField}
            aria-describedby={nicknameField["aria-describedby"] ?? "nickname-hint"}
          />
          <span className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-xs tabular-nums text-muted-foreground">
            {nickname.length}/32
          </span>
        </div>
        <FieldError {...form.error("nickname")} />
        <p id="nickname-hint" className="text-xs text-muted-foreground">{t("settings.nicknameHint")}</p>
      </Field>

      <fieldset disabled={saving} className="min-w-0">
        <legend className="mb-3 text-sm font-medium">{t("settings.avatar")}</legend>
        <div className="grid grid-cols-4 gap-x-2 gap-y-2 sm:gap-y-4 @2xl:grid-cols-8">
          {AVATAR_PRESETS.map((id) => (
            <label key={id} className="group flex cursor-pointer flex-col items-center gap-2 py-1">
              <input
                type="radio"
                className="peer sr-only"
                name="avatar"
                value={id}
                checked={avatar === id}
                onChange={() => setAvatar(id)}
              />
              <span className="relative w-full max-w-14 rounded-full transition-transform group-hover:-translate-y-0.5 peer-checked:ring-2 peer-checked:ring-primary peer-checked:ring-offset-2 peer-checked:ring-offset-background peer-focus-visible:outline-2 peer-focus-visible:outline-offset-6 peer-focus-visible:outline-ring @sm:max-w-16">
                <CatAvatar preset={id} className="w-full" />
                {avatar === id && (
                  <span className="absolute right-0 bottom-0 grid size-4.5 place-items-center rounded-full bg-primary text-primary-foreground ring-2 ring-card">
                    <Check className="size-3" strokeWidth={3} />
                  </span>
                )}
              </span>
              <span className="text-xs text-muted-foreground peer-checked:font-semibold peer-checked:text-primary">
                {t(`settings.avatars.${id}`)}
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      <div className="flex justify-end gap-2 border-t border-border/60 pt-3 sm:pt-5">
        {(onFinish || changed) && (
          <Button type="button" variant="ghost" disabled={saving} onClick={cancel}>
            {t("common.cancel")}
          </Button>
        )}
        <Button type="submit" disabled={!changed || saving} className="px-4">
          {saving ? t("common.saving") : t("settings.saveProfile")}
        </Button>
      </div>
    </form>
  );
}
