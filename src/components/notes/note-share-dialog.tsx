import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import {
  Check,
  Copy,
  ExternalLink,
  Eye,
  Globe,
  Lock,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { useCopyText } from "@/hooks/use-copy-text";
import type { NoteShare } from "@/types/api";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { toast } from "@/components/ui/toast";

interface NoteShareDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  noteId: string | null;
  noteTitle: string;
  onShareStatusChanged?: (noteId: string, isSharedActive: boolean) => void;
}

export function NoteShareDialog({
  open,
  onOpenChange,
  noteId,
  noteTitle,
  onShareStatusChanged,
}: NoteShareDialogProps) {
  const { t } = useTranslation();
  const { copiedId, copyText } = useCopyText();

  const [share, setShare] = useState<NoteShare | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [passwordInput, setPasswordInput] = useState("");
  const [regenConfirmOpen, setRegenConfirmOpen] = useState(false);

  useEffect(() => {
    if (!open || !noteId) return;
    let cancelled = false;
    setLoading(true);
    setPasswordInput("");
    api
      .get<NoteShare | null>(`/notes/${noteId}/share`)
      .then((res) => {
        if (!cancelled) setShare(res.data);
      })
      .catch((err) => {
        if (!cancelled) {
          toast.add({ title: getApiError(err, t("share.opFailed")), type: "error" });
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, noteId, t]);

  const publicUrl = share ? `${window.location.origin}/s/${share.share_token}` : "";

  const syncStatus = (next: NoteShare | null) => {
    setShare(next);
    if (noteId && onShareStatusChanged) {
      const active = Boolean(next && next.is_enabled && !next.is_expired);
      onShareStatusChanged(noteId, active);
    }
  };

  async function mutateShare(
    payload: {
      is_enabled?: boolean;
      expires_in_days?: number;
      password?: string;
      show_author?: boolean;
      regenerate_token?: boolean;
    },
    successMsg: string,
  ) {
    if (!noteId || busy) return;
    setBusy(true);
    try {
      const res = await api.put<NoteShare>(`/notes/${noteId}/share`, payload);
      syncStatus(res.data);
      toast.add({ title: successMsg, type: "success" });
    } catch (err) {
      toast.add({ title: getApiError(err, t("share.opFailed")), type: "error" });
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteShare() {
    if (!noteId || busy) return;
    setBusy(true);
    try {
      await api.delete(`/notes/${noteId}/share`);
      syncStatus(null);
      setPasswordInput("");
      toast.add({ title: t("share.deletedToast"), type: "info" });
    } catch (err) {
      toast.add({ title: getApiError(err, t("share.opFailed")), type: "error" });
    } finally {
      setBusy(false);
    }
  }

  const expiryLabel = !share?.expires_at
    ? t("share.expiryNever")
    : share.is_expired
      ? t("share.expiredBadge")
      : t("share.expiresAtHint", { time: dayjs(share.expires_at).format("YYYY-MM-DD HH:mm") });

  return (
    <>
      <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent className="max-h-[90dvh] overflow-y-auto rounded-2xl sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Globe className="size-4 text-primary" />
              <span className="truncate">{t("share.dialogTitle")}</span>
            </DialogTitle>
            <DialogDescription className="text-xs leading-relaxed">
              {t("share.dialogDesc")}
            </DialogDescription>
          </DialogHeader>

          {loading ? (
            <div className="py-10 text-center text-xs text-muted-foreground">
              {t("common.loading")}
            </div>
          ) : (
            <div className="space-y-4">
              {/* Target note pill + primary enable toggle */}
              <div className="flex items-center justify-between gap-3 rounded-2xl border border-border/70 bg-secondary/50 px-3.5 py-3">
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-semibold">{noteTitle}</div>
                  <div className="mt-0.5 text-[11.5px] text-muted-foreground">
                    {share?.is_enabled ? t("share.enableHint") : t("share.enableLabel")}
                  </div>
                </div>
                <Switch
                  disabled={busy}
                  checked={Boolean(share?.is_enabled)}
                  onCheckedChange={(checked) =>
                    void mutateShare(
                      { is_enabled: checked },
                      checked ? t("share.enabledToast") : t("share.disabledToast"),
                    )
                  }
                />
              </div>

              {share && (
                <>
                  {/* Public URL + Copy / Preview / Reset */}
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <Label className="text-xs">{t("share.linkLabel")}</Label>
                      <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
                        <span className="inline-flex items-center gap-1 tabular-nums">
                          <Eye className="size-3" />
                          {t("share.viewCount", { count: share.view_count })}
                        </span>
                        {share.has_password && (
                          <span className="inline-flex items-center gap-0.5 rounded-full bg-amber-500/12 px-1.5 py-0.5 text-[10px] font-medium text-amber-600 dark:text-amber-400">
                            <Lock className="size-2.5" />
                            {t("share.passwordProtectedBadge")}
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5">
                      <Input
                        readOnly
                        value={publicUrl}
                        onFocus={(e) => e.currentTarget.select()}
                        className="h-9.5 rounded-xl bg-secondary font-mono text-xs"
                      />
                      <Button
                        type="button"
                        size="sm"
                        className="h-9.5 shrink-0 rounded-xl px-3 text-xs"
                        onClick={() => void copyText("share-url", publicUrl)}
                      >
                        {copiedId === "share-url" ? (
                          <Check className="size-3.5" />
                        ) : (
                          <Copy className="size-3.5" />
                        )}
                        <span>{t("share.copyLink")}</span>
                      </Button>
                    </div>

                    <div className="flex items-center gap-1.5">
                      <Button
                        type="button"
                        variant="outline"
                        size="xs"
                        disabled={!share.is_enabled || share.is_expired}
                        className="h-7.5 rounded-lg px-2.5 text-xs"
                        onClick={() => window.open(publicUrl, "_blank", "noopener,noreferrer")}
                      >
                        <ExternalLink className="size-3" />
                        {t("share.openPreview")}
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        size="xs"
                        disabled={busy}
                        className="h-7.5 rounded-lg px-2.5 text-xs text-muted-foreground"
                        onClick={() => setRegenConfirmOpen(true)}
                      >
                        <RefreshCw className="size-3" />
                        {t("share.regenerateLink")}
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        size="xs"
                        disabled={busy}
                        className="ml-auto h-7.5 rounded-lg px-2 text-xs text-destructive hover:bg-destructive/10 hover:text-destructive"
                        onClick={() => void handleDeleteShare()}
                      >
                        <Trash2 className="size-3" />
                        {t("share.deleteShare")}
                      </Button>
                    </div>
                  </div>

                  {/* Expiry Selector */}
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between">
                      <Label className="text-xs">{t("share.expiryLabel")}</Label>
                      <span
                        className={`text-[11px] ${
                          share.is_expired ? "font-medium text-destructive" : "text-muted-foreground"
                        }`}
                      >
                        {expiryLabel}
                      </span>
                    </div>
                    <Select
                      value={share.expires_at ? "custom" : "0"}
                      onValueChange={(val) => {
                        if (!val || val === "custom") return;
                        void mutateShare(
                          { expires_in_days: Number(val), is_enabled: share.is_enabled },
                          t("share.savedToast"),
                        );
                      }}
                    >
                      <SelectTrigger className="h-9.5 w-full rounded-xl bg-secondary px-2.5 text-xs">
                        <SelectValue>{expiryLabel}</SelectValue>
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="0">{t("share.expiryNever")}</SelectItem>
                        <SelectItem value="7">{t("share.expiry7Days")}</SelectItem>
                        <SelectItem value="30">{t("share.expiry30Days")}</SelectItem>
                        <SelectItem value="90">{t("share.expiry90Days")}</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>

                  {/* Optional Access Password */}
                  <div className="space-y-1.5">
                    <Label htmlFor="share-password" className="text-xs">
                      {t("share.passwordLabel")}
                    </Label>
                    <div className="flex items-center gap-1.5">
                      <Input
                        id="share-password"
                        type="password"
                        value={passwordInput}
                        onChange={(e) => setPasswordInput(e.target.value)}
                        placeholder={
                          share.has_password
                            ? t("share.passwordSetPlaceholder")
                            : t("share.passwordNewPlaceholder")
                        }
                        className="h-9.5 rounded-xl bg-secondary text-xs"
                      />
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={busy || !passwordInput.trim()}
                        className="h-9.5 shrink-0 rounded-xl px-3 text-xs"
                        onClick={() => {
                          const pw = passwordInput.trim();
                          if (!pw) return;
                          setPasswordInput("");
                          void mutateShare({ password: pw }, t("share.savedToast"));
                        }}
                      >
                        {t("share.passwordSave")}
                      </Button>
                      {share.has_password && (
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          disabled={busy}
                          className="h-9.5 shrink-0 rounded-xl px-2.5 text-xs text-muted-foreground hover:text-destructive"
                          onClick={() => {
                            setPasswordInput("");
                            void mutateShare({ password: "" }, t("share.savedToast"));
                          }}
                        >
                          {t("share.passwordClear")}
                        </Button>
                      )}
                    </div>
                  </div>

                  {/* Show Author Toggle */}
                  <label className="flex cursor-pointer items-center justify-between gap-3 rounded-2xl border border-border/60 bg-secondary/35 px-3.5 py-2.5">
                    <div className="min-w-0 flex-1">
                      <div className="text-xs font-medium">{t("share.showAuthorLabel")}</div>
                      <div className="mt-0.5 text-[11px] text-muted-foreground">
                        {t("share.showAuthorHint")}
                      </div>
                    </div>
                    <Switch
                      disabled={busy}
                      checked={share.show_author}
                      onCheckedChange={(checked) =>
                        void mutateShare({ show_author: checked }, t("share.savedToast"))
                      }
                    />
                  </label>
                </>
              )}
            </div>
          )}
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={regenConfirmOpen}
        onOpenChange={setRegenConfirmOpen}
        title={t("share.regenerateConfirmTitle")}
        description={t("share.regenerateConfirmDesc")}
        confirmLabel={t("share.regenerateLink")}
        destructive
        onConfirm={() => {
          void mutateShare({ regenerate_token: true }, t("share.regeneratedToast"));
        }}
      />
    </>
  );
}
