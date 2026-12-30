import { useState } from "react";
import { useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import {
  Check,
  Copy,
  ExternalLink,
  Eye,
  FileText,
  Globe,
  Lock,
  Trash2,
} from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { useCopyText } from "@/hooks/use-copy-text";
import type { NoteShare } from "@/types/api";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { MeowEmptyCat } from "@/components/ui/meow-logo";
import { Switch } from "@/components/ui/switch";
import { toast } from "@/components/ui/toast";
import { useSettingsData } from "./use-settings-data";

export default function SharesSettingsPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { copiedId, copyText } = useCopyText();

  const [shares, setShares] = useState<NoteShare[]>([]);
  const [deleteTarget, setDeleteTarget] = useState<NoteShare | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const loadShares = useSettingsData<NoteShare[]>("/note-shares", setShares);

  async function handleToggle(item: NoteShare, nextEnabled: boolean) {
    setBusyId(item.id);
    try {
      const res = await api.put<NoteShare>(`/notes/${item.note_id}/share`, {
        is_enabled: nextEnabled,
      });
      setShares((prev) => prev.map((s) => (s.id === item.id ? res.data : s)));
      toast.add({
        title: nextEnabled ? t("share.enabledToast") : t("share.disabledToast"),
        type: "success",
      });
    } catch (err) {
      toast.add({ title: getApiError(err, t("share.opFailed")), type: "error" });
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(item: NoteShare) {
    setBusyId(item.id);
    try {
      await api.delete(`/notes/${item.note_id}/share`);
      setShares((prev) => prev.filter((s) => s.id !== item.id));
      toast.add({ title: t("share.deletedToast"), type: "info" });
      await loadShares();
    } catch (err) {
      toast.add({ title: getApiError(err, t("share.opFailed")), type: "error" });
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h2 className="text-base font-semibold tracking-tight">{t("share.manageTitle")}</h2>
        <p className="text-xs leading-relaxed text-muted-foreground">{t("share.manageDesc")}</p>
      </div>

      {shares.length === 0 ? (
        <div className="flex flex-col items-center rounded-3xl border border-dashed border-border bg-secondary/35 px-6 py-14 text-center">
          <MeowEmptyCat variant="writing" size={64} className="mb-3" />
          <div className="text-sm font-semibold">{t("share.manageEmptyTitle")}</div>
          <p className="mt-1.5 max-w-sm text-xs leading-5 text-muted-foreground">
            {t("share.manageEmptyDesc")}
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {shares.map((item) => {
            const url = `${window.location.origin}/s/${item.share_token}`;
            const isActive = item.is_enabled && !item.is_expired;
            return (
              <div
                key={item.id}
                className="glass-card flex flex-col gap-3 rounded-2xl p-4 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0 flex-1 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <Globe
                      className={`size-4 shrink-0 ${
                        isActive ? "text-emerald-500" : "text-muted-foreground"
                      }`}
                    />
                    <button
                      type="button"
                      onClick={() => navigate(`/notes?id=${item.note_id}`)}
                      className="truncate text-left text-sm font-semibold hover:text-primary"
                    >
                      {item.note_title}
                    </button>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10.5px] font-medium ${
                        item.is_expired
                          ? "bg-rose-500/12 text-rose-600 dark:text-rose-400"
                          : item.is_enabled
                            ? "bg-emerald-500/12 text-emerald-600 dark:text-emerald-400"
                            : "bg-muted text-muted-foreground"
                      }`}
                    >
                      {item.is_expired
                        ? t("share.expiredBadge")
                        : item.is_enabled
                          ? t("share.statusActive")
                          : t("share.statusDisabled")}
                    </span>
                    {item.has_password && (
                      <span className="inline-flex items-center gap-0.5 rounded-full bg-amber-500/12 px-2 py-0.5 text-[10.5px] font-medium text-amber-600 dark:text-amber-400">
                        <Lock className="size-2.5" />
                        {t("share.passwordProtectedBadge")}
                      </span>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11.5px] text-muted-foreground">
                    <span className="font-mono text-[11px]">{item.share_path}</span>
                    <span className="inline-flex items-center gap-1 tabular-nums">
                      <Eye className="size-3" />
                      {t("share.viewCount", { count: item.view_count })}
                    </span>
                    {item.expires_at && (
                      <span>
                        {t("share.expiresAtHint", {
                          time: dayjs(item.expires_at).format("YYYY-MM-DD"),
                        })}
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-1.5">
                  <Switch
                    disabled={busyId === item.id}
                    checked={item.is_enabled}
                    onCheckedChange={(checked) => void handleToggle(item, checked)}
                  />
                  <Button
                    type="button"
                    variant="outline"
                    size="xs"
                    className="h-8 rounded-lg px-2.5 text-xs"
                    onClick={() => void copyText(item.id, url)}
                  >
                    {copiedId === item.id ? (
                      <Check className="size-3" />
                    ) : (
                      <Copy className="size-3" />
                    )}
                    {t("share.copyLink")}
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    disabled={!isActive}
                    aria-label={t("share.openPreview")}
                    className="size-8 rounded-lg text-muted-foreground"
                    onClick={() => window.open(url, "_blank", "noopener,noreferrer")}
                  >
                    <ExternalLink className="size-3.5" />
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    aria-label={t("share.openNote")}
                    className="size-8 rounded-lg text-muted-foreground"
                    onClick={() => navigate(`/notes?id=${item.note_id}`)}
                  >
                    <FileText className="size-3.5" />
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    disabled={busyId === item.id}
                    aria-label={t("share.deleteShare")}
                    className="size-8 rounded-lg text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                    onClick={() => setDeleteTarget(item)}
                  >
                    <Trash2 className="size-3.5" />
                  </Button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title={t("share.deleteShareConfirmTitle")}
        description={t("share.deleteShareConfirmDesc", { title: deleteTarget?.note_title || "" })}
        confirmLabel={t("share.deleteShare")}
        destructive
        onConfirm={() => {
          if (deleteTarget) void handleDelete(deleteTarget);
        }}
      />
    </div>
  );
}
