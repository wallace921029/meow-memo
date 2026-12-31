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
  Users,
} from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { useCopyText } from "@/hooks/use-copy-text";
import { useIsMobile } from "@/hooks/use-mobile";
import type { AccessRole, NoteShare, ResourceCollaborators } from "@/types/api";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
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
import { CollaboratorsPanel } from "@/components/collaboration/collaborators-panel";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { requiredText } from "@/lib/validation";

const schema = z.object({ password: requiredText(128) });

interface NoteShareDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  noteId: string | null;
  noteTitle: string;
  myRole?: AccessRole;
  defaultTab?: "friends" | "public";
  onShareStatusChanged?: (noteId: string, isSharedActive: boolean) => void;
  onCollaboratorsChanged?: (noteId: string, data: ResourceCollaborators) => void;
  onLeftShare?: (noteId: string) => void;
}

export function NoteShareDialog(props: NoteShareDialogProps) {
  if (!props.open) return null;
  return <NoteShareDialogContent key={[props.noteId, props.defaultTab, props.myRole].join(":")} {...props} />;
}

function NoteShareDialogContent({
  open,
  onOpenChange,
  noteId,
  noteTitle,
  myRole = "owner",
  defaultTab = "friends",
  onShareStatusChanged,
  onCollaboratorsChanged,
  onLeftShare,
}: NoteShareDialogProps) {
  const { t } = useTranslation();
  const isMobile = useIsMobile();
  const { copiedId, copyText } = useCopyText();

  const isOwner = myRole === "owner";
  const [activeTab, setActiveTab] = useState<"friends" | "public">(
    isOwner ? defaultTab : "friends",
  );
  const [share, setShare] = useState<NoteShare | null>(null);
  const [loading, setLoading] = useState(activeTab === "public");
  const [busy, setBusy] = useState(false);
  const [passwordInput, setPasswordInput] = useState("");
  const [regenConfirmOpen, setRegenConfirmOpen] = useState(false);

  useEffect(() => {
    if (!open || !noteId || !isOwner || activeTab !== "public") return;
    let cancelled = false;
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
  }, [open, noteId, isOwner, activeTab, t]);

  const form = useValidation(schema, { password: passwordInput });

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

  const headerIcon =
    activeTab === "friends" ? (
      <Users className="size-4 shrink-0 text-primary" />
    ) : (
      <Globe className="size-4 shrink-0 text-primary" />
    );

  const headerTitleText = noteTitle || t("share.dialogTitle");
  const headerDescText =
    activeTab === "friends" ? t("collab.noteCollabDesc") : t("share.dialogDesc");

  const bodyContent = (
    <div className="space-y-4">
      {/* Segmented Tab Switcher */}
      <div className="grid grid-cols-2 gap-1 rounded-xl bg-secondary/70 p-1">
        <button
          type="button"
          onClick={() => setActiveTab("friends")}
          className={`flex items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-medium transition-all sm:py-1.5 ${
            activeTab === "friends"
              ? "bg-background text-foreground shadow-xs"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <Users className="size-3.5" />
          {t("collab.tabFriends")}
        </button>
        <button
          type="button"
          disabled={!isOwner}
          onClick={() => {
            if (activeTab === "public") return;
            setLoading(true);
            setPasswordInput("");
            setActiveTab("public");
          }}
          className={`flex items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-medium transition-all sm:py-1.5 ${
            activeTab === "public"
              ? "bg-background text-foreground shadow-xs"
              : "text-muted-foreground hover:text-foreground"
          } ${!isOwner ? "cursor-not-allowed opacity-45" : ""}`}
        >
          <Globe className="size-3.5" />
          {t("collab.tabPublicLink")}
        </button>
      </div>

      {activeTab === "friends" ? (
        <CollaboratorsPanel
          resourceType="note"
          resourceId={noteId}
          active={open && activeTab === "friends"}
          onChanged={(data) => {
            if (noteId) onCollaboratorsChanged?.(noteId, data);
          }}
          onLeft={() => {
            onOpenChange(false);
            if (noteId) onLeftShare?.(noteId);
          }}
        />
      ) : loading ? (
        <div className="py-10 text-center text-xs text-muted-foreground">
          {t("common.loading")}
        </div>
      ) : (
        <div className="space-y-4">
          <p className="text-xs text-muted-foreground">{t("files.shareHint")}</p>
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

                <div className="flex items-center gap-2 sm:gap-1.5">
                  <Input
                    readOnly
                    value={publicUrl}
                    onFocus={(e) => e.currentTarget.select()}
                    className="h-10.5 rounded-xl bg-secondary font-mono text-xs sm:h-9.5"
                  />
                  <Button
                    type="button"
                    size="sm"
                    className="h-10.5 shrink-0 rounded-xl px-3.5 text-xs sm:h-9.5 sm:px-3"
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

                <div className="flex flex-wrap items-center gap-1.5">
                  <Button
                    type="button"
                    variant="outline"
                    size="xs"
                    disabled={!share.is_enabled || share.is_expired}
                    className="h-8.5 rounded-xl px-3 text-xs sm:h-7.5 sm:rounded-lg sm:px-2.5"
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
                    className="h-8.5 rounded-xl px-3 text-xs text-muted-foreground sm:h-7.5 sm:rounded-lg sm:px-2.5"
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
                    className="ml-auto h-8.5 rounded-xl px-2.5 text-xs text-destructive hover:bg-destructive/10 hover:text-destructive sm:h-7.5 sm:rounded-lg sm:px-2"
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
                      share.is_expired
                        ? "font-medium text-destructive"
                        : "text-muted-foreground"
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
                  <SelectTrigger className="h-10.5 w-full rounded-xl bg-secondary px-3 text-xs sm:h-9.5 sm:px-2.5">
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
              <Field {...form.group("password")} className="gap-1.5">
                <FieldLabel htmlFor="share-password" className="text-xs">
                  {t("share.passwordLabel")}
                </FieldLabel>
                <div className="flex items-center gap-2 sm:gap-1.5">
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
                    className="h-10.5 rounded-xl bg-secondary text-xs sm:h-9.5"
                    {...form.field("password")}
                  />
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={busy}
                    className="h-10.5 shrink-0 rounded-xl px-3.5 text-xs sm:h-9.5 sm:px-3"
                    onClick={() => {
                      if (!form.validate()) return;
                      const pw = passwordInput.trim();
                      void mutateShare(
                        { password: pw, is_enabled: share.is_enabled },
                        t("share.passwordSavedToast"),
                      ).then(() => setPasswordInput(""));
                    }}
                  >
                    {t("common.save")}
                  </Button>
                  {share.has_password && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      disabled={busy}
                      className="h-10.5 shrink-0 rounded-xl px-2.5 text-xs text-muted-foreground hover:text-destructive sm:h-9.5"
                      onClick={() => {
                        form.reset();
                        void mutateShare(
                          { password: "", is_enabled: share.is_enabled },
                          t("share.passwordClearedToast"),
                        );
                      }}
                    >
                      {t("share.passwordClear")}
                    </Button>
                  )}
                </div>
                <FieldError {...form.error("password")} />
              </Field>

              {/* Show Author Toggle */}
              <div className="flex items-center justify-between gap-3 rounded-xl border border-border/60 px-3.5 py-3 sm:px-3 sm:py-2.5">
                <div className="min-w-0">
                  <div className="text-xs font-medium">{t("share.showAuthorLabel")}</div>
                  <div className="text-[11px] text-muted-foreground">
                    {t("share.showAuthorHint")}
                  </div>
                </div>
                <Switch
                  disabled={busy}
                  checked={share.show_author}
                  onCheckedChange={(checked) =>
                    void mutateShare(
                      { show_author: checked, is_enabled: share.is_enabled },
                      t("share.savedToast"),
                    )
                  }
                />
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );

  return (
    <>
      {isMobile ? (
        <Sheet open={open} onOpenChange={onOpenChange}>
          <SheetContent
            side="bottom"
            className="glass-popover flex max-h-[88dvh] flex-col gap-0 overflow-hidden rounded-t-[24px] border-t border-border/70 p-0"
          >
            <div className="flex shrink-0 justify-center pt-2.5 pb-1">
              <span className="h-1 w-10 rounded-full bg-muted-foreground/30" />
            </div>
            <SheetHeader className="shrink-0 border-b border-border/60 px-4 pt-1.5 pb-3 pr-11">
              <SheetTitle className="flex items-center gap-2 text-[15px] font-semibold">
                {headerIcon}
                <span className="truncate">{headerTitleText}</span>
              </SheetTitle>
              <SheetDescription className="text-xs leading-relaxed">
                {headerDescText}
              </SheetDescription>
            </SheetHeader>
            <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pt-4 pb-[calc(1.25rem+env(safe-area-inset-bottom))]">
              {bodyContent}
            </div>
          </SheetContent>
        </Sheet>
      ) : (
        <Dialog open={open} onOpenChange={onOpenChange}>
          <DialogContent className="rounded-2xl sm:max-w-md">
            <DialogHeader>
              <DialogTitle className="flex items-center gap-2">
                {headerIcon}
                <span className="truncate">{headerTitleText}</span>
              </DialogTitle>
              <DialogDescription className="text-xs leading-relaxed">
                {headerDescText}
              </DialogDescription>
            </DialogHeader>
            <DialogBody>{bodyContent}</DialogBody>
          </DialogContent>
        </Dialog>
      )}

      <ConfirmDialog
        open={regenConfirmOpen}
        onOpenChange={setRegenConfirmOpen}
        title={t("share.regenerateConfirmTitle")}
        description={t("share.regenerateConfirmDesc")}
        confirmLabel={t("share.regenerateLink")}
        destructive
        onConfirm={() => {
          void mutateShare(
            { regenerate_token: true, is_enabled: share?.is_enabled ?? true },
            t("share.regeneratedToast"),
          );
        }}
      />
    </>
  );
}
