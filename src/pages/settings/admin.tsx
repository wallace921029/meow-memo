import { useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { Check, CheckCircle2, Copy, Crown, RefreshCw } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { toast } from "@/components/ui/toast";
import { Button } from "@/components/ui/button";
import { useCopyText } from "@/hooks/use-copy-text";
import type { InviteCodeInfo } from "@/types/api";
import { useSettingsData } from "./use-settings-data";

export default function AdminPage() {
  const { t } = useTranslation();
  const { copiedId, copyText } = useCopyText();

  const [inviteInfo, setInviteInfo] = useState<InviteCodeInfo | null>(null);
  const [refreshingInvite, setRefreshingInvite] = useState(false);
  const [inviteMsg, setInviteMsg] = useState<string | null>(null);

  const [refreshInviteConfirmOpen, setRefreshInviteConfirmOpen] = useState(false);

  useSettingsData<InviteCodeInfo>("/admin/invite-code", setInviteInfo);

  const handleRefreshInviteCode = async () => {
    setRefreshingInvite(true);
    setInviteMsg(null);
    try {
      const res = await api.post<InviteCodeInfo>("/admin/invite-code/refresh");
      setInviteInfo(res.data);
      setInviteMsg(t("settings.adminRefreshedMsg"));
      toast.add({ title: t("settings.adminRefreshedToast"), type: "success" });
    } catch (err) {
      const msg = getApiError(err, t("settings.adminRefreshFailed"));
      setInviteMsg(msg);
      toast.add({ title: msg, type: "error" });
    } finally {
      setRefreshingInvite(false);
    }
  };

  return (
    <>
      <div className="space-y-5">
        <div className="border-b border-border/60 pb-4">
          <h2 className="flex items-center gap-2 text-base font-semibold">
            <Crown className="size-4 text-primary" />
            {t("settings.adminTitle")}
          </h2>
          <p className="mt-1 text-xs leading-5 text-muted-foreground">
            {t("settings.adminDesc")}
          </p>
        </div>

        <div className="glass-card flex flex-col justify-between gap-4 rounded-2xl border-primary/25 p-5 sm:flex-row sm:items-center">
          <div>
            <div className="text-[11px] font-medium text-accent-foreground/80">
              {t("settings.adminCurrentCode")}
            </div>
            <div className="mt-1 font-mono text-xl font-bold tracking-wider sm:text-2xl">
              {inviteInfo?.invite_code || t("common.loading")}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              className="rounded-xl bg-card"
              disabled={!inviteInfo}
              onClick={() =>
                inviteInfo && void copyText("invite-code", inviteInfo.invite_code)
              }
            >
              {copiedId === "invite-code" ? (
                <Check className="size-3.5 text-emerald-600" />
              ) : (
                <Copy className="size-3.5" />
              )}
              {t("settings.adminCopyCode")}
            </Button>
            <Button
              size="sm"
              className="rounded-xl"
              disabled={refreshingInvite}
              onClick={() => setRefreshInviteConfirmOpen(true)}
            >
              <RefreshCw className={`size-3.5 ${refreshingInvite ? "animate-spin" : ""}`} />
              {refreshingInvite ? t("settings.adminRefreshing") : t("settings.adminRefreshCode")}
            </Button>
          </div>
        </div>

        {inviteMsg && (
          <Alert className="rounded-xl border-emerald-500/20 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300">
            <CheckCircle2 className="size-4" />
            <AlertDescription className="text-xs text-emerald-700 dark:text-emerald-300">
              {inviteMsg}
            </AlertDescription>
          </Alert>
        )}

        {inviteInfo && (
          <div className="flex flex-wrap items-center gap-5 text-xs text-muted-foreground">
            <span>{t("settings.adminUsageCount", { count: inviteInfo.usage_count })}</span>
            <span>
              {t("settings.adminUpdatedAt", {
                time: dayjs(inviteInfo.updated_at).format("YYYY-MM-DD HH:mm:ss"),
              })}
            </span>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={refreshInviteConfirmOpen}
        onOpenChange={setRefreshInviteConfirmOpen}
        title={t("settings.adminRefreshConfirmTitle")}
        description={t("settings.adminRefreshConfirmDesc")}
        confirmLabel={t("settings.adminConfirmRefresh")}
        onConfirm={handleRefreshInviteCode}
      />
    </>
  );
}
