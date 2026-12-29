import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { AlertCircle, CheckCircle2 } from "lucide-react";
import { useAuth } from "@/context/auth-context";
import { api, getApiError } from "@/lib/api";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export default function AccountPage() {
  const { t } = useTranslation();
  const { user } = useAuth();

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [pwMsg, setPwMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const handleChangePassword = async (e: FormEvent) => {
    e.preventDefault();
    setPwMsg(null);
    try {
      await api.put("/auth/password", {
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword("");
      setNewPassword("");
      setPwMsg({ ok: true, text: t("settings.accountPwSuccess") });
    } catch (err) {
      setPwMsg({ ok: false, text: getApiError(err, t("settings.accountPwFailed")) });
    }
  };

  return (
    <div className="space-y-5">
      <div className="border-b border-border/60 pb-4">
        <h2 className="text-base font-semibold">{t("settings.accountTitle")}</h2>
        <p className="mt-1 text-xs text-muted-foreground">
          {t("settings.accountCurrentEmail", { email: user?.email || "" })}
          {user?.is_superadmin ? t("settings.accountSuperadminTag") : ""}
        </p>
      </div>
      <form onSubmit={handleChangePassword} className="max-w-sm space-y-4">
        <div className="space-y-1.5">
          <Label className="text-xs">{t("settings.accountCurrentPw")}</Label>
          <Input
            type="password"
            required
            value={currentPassword}
            onChange={(e) => setCurrentPassword(e.target.value)}
            className="h-9.5 rounded-xl bg-secondary"
          />
        </div>
        <div className="space-y-1.5">
          <Label className="text-xs">{t("settings.accountNewPw")}</Label>
          <Input
            type="password"
            required
            minLength={6}
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            className="h-9.5 rounded-xl bg-secondary"
          />
        </div>
        <Button type="submit" size="sm" className="rounded-xl px-4">
          {t("settings.accountUpdatePw")}
        </Button>
        {pwMsg && (
          <Alert
            variant={pwMsg.ok ? "default" : "destructive"}
            className={
              pwMsg.ok
                ? "rounded-xl border-emerald-500/20 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                : "rounded-xl border-destructive/25 bg-destructive/8"
            }
          >
            {pwMsg.ok ? (
              <CheckCircle2 className="size-4" />
            ) : (
              <AlertCircle className="size-4" />
            )}
            <AlertDescription
              className={`text-xs ${
                pwMsg.ok ? "text-emerald-700 dark:text-emerald-300" : ""
              }`}
            >
              {pwMsg.text}
            </AlertDescription>
          </Alert>
        )}
      </form>
    </div>
  );
}
