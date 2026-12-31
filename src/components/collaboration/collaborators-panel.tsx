import { useAbortableLoad } from "@/hooks/use-abortable-load";
import { useCallback, useMemo, useState } from "react";
import { Link } from "react-router";
import { useTranslation } from "react-i18next";
import { Crown, FolderGit2, LogOut, Trash2, UserPlus, Users } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { useAuth } from "@/context/auth-context";
import type {
  CollaboratorRole,
  FriendItem,
  ResourceCollaborators,
  ShareableResourceType,
} from "@/types/api";
import { CatAvatar } from "@/components/ui/cat-avatar";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { toast } from "@/components/ui/toast";

interface CollaboratorsPanelProps {
  resourceType: ShareableResourceType;
  resourceId: string | null;
  active: boolean;
  onChanged?: (data: ResourceCollaborators) => void;
  onLeft?: () => void;
}

export function CollaboratorsPanel({
  resourceType,
  resourceId,
  active,
  onChanged,
  onLeft,
}: CollaboratorsPanelProps) {
  const { t } = useTranslation();
  const { user } = useAuth();

  const [data, setData] = useState<ResourceCollaborators | null>(null);
  const [friends, setFriends] = useState<FriendItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [selectedFriendId, setSelectedFriendId] = useState<string>("");
  const [inviteRole, setInviteRole] = useState<CollaboratorRole>("editor");
  const [leaveConfirmOpen, setLeaveConfirmOpen] = useState(false);

  const fetchData = useCallback(async (signal?: AbortSignal) => {
    if (!resourceId) return;
    if (signal) setLoading(true);
    try {
      const [collabRes, friendsRes] = await Promise.all([
        api.get<ResourceCollaborators>(`/collaborations/${resourceType}/${resourceId}`, { signal }),
        api.get<FriendItem[]>("/friends", { signal }),
      ]);
      setData(collabRes.data);
      setFriends(friendsRes.data);
    } catch (err) {
      if (signal?.aborted) return;
      toast.add({ title: getApiError(err, t("collab.loadFailed")), type: "error" });
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [resourceId, resourceType, t]);

  useAbortableLoad(fetchData, active && !!resourceId);

  const isOwner = data?.my_role === "owner";

  const availableFriends = useMemo(() => {
    if (!data) return friends;
    const existingIds = new Set([data.owner.id, ...data.collaborators.map((c) => c.user.id)]);
    return friends.filter((f) => !existingIds.has(f.friend.id));
  }, [data, friends]);

  const selectedFriendObj = useMemo(
    () => availableFriends.find((f) => f.friend.id === selectedFriendId) ?? null,
    [availableFriends, selectedFriendId],
  );

  async function handleInvite() {
    if (!resourceId || !selectedFriendId || busy) return;
    setBusy(true);
    try {
      const res = await api.post<ResourceCollaborators>(
        `/collaborations/${resourceType}/${resourceId}`,
        { user_id: selectedFriendId, role: inviteRole },
      );
      setData(res.data);
      setSelectedFriendId("");
      onChanged?.(res.data);
      toast.add({ title: t("collab.addedToast"), type: "success" });
    } catch (err) {
      toast.add({ title: getApiError(err, t("collab.opFailed")), type: "error" });
    } finally {
      setBusy(false);
    }
  }

  async function handleRoleChange(targetUserId: string, role: CollaboratorRole) {
    if (!resourceId || busy) return;
    setBusy(true);
    try {
      const res = await api.patch<ResourceCollaborators>(
        `/collaborations/${resourceType}/${resourceId}/${targetUserId}`,
        { role },
      );
      setData(res.data);
      onChanged?.(res.data);
      toast.add({ title: t("collab.roleUpdatedToast"), type: "success" });
    } catch (err) {
      toast.add({ title: getApiError(err, t("collab.opFailed")), type: "error" });
    } finally {
      setBusy(false);
    }
  }

  async function handleRemove(targetUserId: string, isSelf: boolean) {
    if (!resourceId || busy) return;
    setBusy(true);
    try {
      await api.delete(`/collaborations/${resourceType}/${resourceId}/${targetUserId}`);
      if (isSelf) {
        toast.add({ title: t("collab.leftToast"), type: "info" });
        onLeft?.();
        return;
      }
      const refreshed = await api.get<ResourceCollaborators>(
        `/collaborations/${resourceType}/${resourceId}`,
      );
      setData(refreshed.data);
      onChanged?.(refreshed.data);
      toast.add({ title: t("collab.removedToast"), type: "info" });
    } catch (err) {
      toast.add({ title: getApiError(err, t("collab.opFailed")), type: "error" });
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="py-10 text-center text-xs text-muted-foreground">{t("common.loading")}</div>
    );
  }

  if (!data) {
    return null;
  }

  const isDirectCollaborator = Boolean(
    user && data.collaborators.some((c) => c.user.id === user.id),
  );

  return (
    <div className="space-y-4">
      {data.inherited_from_group_name && (
        <div className="flex items-center gap-2 rounded-xl border border-primary/20 bg-primary/5 px-3 py-2.5 text-xs text-primary">
          <FolderGit2 className="size-3.5 shrink-0" />
          <span>
            {t("collab.inheritedFromFolder", { name: data.inherited_from_group_name })}
          </span>
        </div>
      )}

      {/* Invite Friends Form (Owner Only) */}
      {isOwner && (
        <div className="space-y-2.5 rounded-2xl border border-border/70 bg-secondary/40 p-3.5 sm:p-3">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[13px] font-medium text-foreground sm:text-xs">
              {t("collab.inviteFriendTitle")}
            </span>
            <Link
              to="/friends"
              className="text-xs font-medium text-primary hover:underline sm:text-[11px]"
            >
              {t("collab.manageFriendsLink")}
            </Link>
          </div>

          {availableFriends.length === 0 ? (
            <p className="text-xs text-muted-foreground sm:text-[11.5px]">
              {friends.length === 0
                ? t("collab.noFriendsYet")
                : t("collab.allFriendsAdded")}
            </p>
          ) : (
            <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:gap-2">
              <div className="min-w-0 flex-1">
                <Select
                  value={selectedFriendId}
                  onValueChange={(v) => setSelectedFriendId(v ?? "")}
                >
                  <SelectTrigger className="h-11 w-full rounded-xl bg-background px-3 text-sm sm:h-9 sm:px-2.5 sm:text-xs">
                    <SelectValue placeholder={t("collab.selectFriendPlaceholder")}>
                      {selectedFriendObj ? (
                        <span className="flex items-center gap-2">
                          <CatAvatar preset={selectedFriendObj.friend.avatar} className="size-4.5" />
                          <span className="truncate">
                            {selectedFriendObj.friend.display_name}
                          </span>
                        </span>
                      ) : (
                        t("collab.selectFriendPlaceholder")
                      )}
                    </SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    {availableFriends.map((f) => (
                      <SelectItem key={f.friend.id} value={f.friend.id}>
                        <span className="flex items-center gap-2">
                          <CatAvatar preset={f.friend.avatar} className="size-4.5" />
                          <span>{f.friend.display_name}</span>
                          <span className="font-mono text-[10px] text-muted-foreground">
                            #{f.friend.public_id}
                          </span>
                        </span>
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              {/* Mobile: Comfortable Role Segmented Control + Prominent Invite Button */}
              <div className="flex items-center gap-2 sm:hidden">
                <div className="grid h-10 flex-1 grid-cols-2 gap-1 rounded-xl bg-background p-1">
                  {(["editor", "viewer"] as const).map((r) => (
                    <button
                      key={r}
                      type="button"
                      onClick={() => setInviteRole(r)}
                      className={`rounded-lg text-xs font-medium transition-colors ${
                        inviteRole === r
                          ? "bg-primary/12 font-semibold text-primary"
                          : "text-muted-foreground"
                      }`}
                    >
                      {r === "editor" ? t("collab.roleEditor") : t("collab.roleViewer")}
                    </button>
                  ))}
                </div>
                <Button
                  type="button"
                  disabled={!selectedFriendId || busy}
                  className="h-10 shrink-0 rounded-xl px-4 text-xs font-semibold"
                  onClick={() => void handleInvite()}
                >
                  <UserPlus className="size-4" />
                  {t("collab.addBtn")}
                </Button>
              </div>

              {/* Desktop: Compact Inline Role Select + Invite Button */}
              <div className="hidden items-center gap-2 sm:flex">
                <Select
                  value={inviteRole}
                  onValueChange={(v) => {
                    if (v === "editor" || v === "viewer") setInviteRole(v);
                  }}
                >
                  <SelectTrigger className="h-9 w-26 shrink-0 rounded-xl bg-background px-2.5 text-xs">
                    <SelectValue>
                      {inviteRole === "editor" ? t("collab.roleEditor") : t("collab.roleViewer")}
                    </SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="editor">{t("collab.roleEditor")}</SelectItem>
                    <SelectItem value="viewer">{t("collab.roleViewer")}</SelectItem>
                  </SelectContent>
                </Select>

                <Button
                  type="button"
                  size="sm"
                  disabled={!selectedFriendId || busy}
                  className="h-9 shrink-0 rounded-xl px-3 text-xs"
                  onClick={() => void handleInvite()}
                >
                  <UserPlus className="size-3.5" />
                  {t("collab.addBtn")}
                </Button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Members List */}
      <div className="space-y-2">
        <div className="flex items-center justify-between px-0.5 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
            <Users className="size-3.5 text-primary" />
            {t("collab.membersTitle")}
          </span>
          <span className="tabular-nums">
            {t("collab.memberCount", { count: data.collaborators.length + 1 })}
          </span>
        </div>

        <div className="divide-y divide-border/50 overflow-hidden rounded-2xl border border-border/60 bg-card/60">
          {/* Owner Row */}
          <div className="flex items-center gap-3 px-3.5 py-3 sm:gap-2.5 sm:px-3 sm:py-2.5">
            <CatAvatar preset={data.owner.avatar} className="size-9 shrink-0 sm:size-8" />
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-1.5">
                <span className="truncate text-[13.5px] font-semibold text-foreground sm:text-xs">
                  {data.owner.display_name}
                </span>
                {user?.id === data.owner.id && (
                  <span className="rounded bg-foreground/8 px-1.5 py-0.5 text-[10px] text-muted-foreground">
                    {t("collab.youBadge")}
                  </span>
                )}
              </div>
              <div className="font-mono text-[11px] text-muted-foreground sm:text-[10.5px]">
                ID {data.owner.public_id}
              </div>
            </div>
            <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-amber-500/12 px-2.5 py-1 text-[11px] font-medium text-amber-600 sm:py-0.5 dark:text-amber-400">
              <Crown className="size-3" />
              {t("collab.roleOwner")}
            </span>
          </div>

          {/* Collaborator Rows */}
          {data.collaborators.map((c) => {
            const isMe = user?.id === c.user.id;
            return (
              <div
                key={c.id}
                className="flex flex-col gap-2.5 px-3.5 py-3 sm:flex-row sm:items-center sm:gap-2.5 sm:px-3 sm:py-2.5"
              >
                <div className="flex min-w-0 flex-1 items-center gap-3 sm:gap-2.5">
                  <CatAvatar preset={c.user.avatar} className="size-9 shrink-0 sm:size-8" />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <span className="truncate text-[13.5px] font-medium text-foreground sm:text-xs">
                        {c.user.display_name}
                      </span>
                      {isMe && (
                        <span className="rounded bg-foreground/8 px-1.5 py-0.5 text-[10px] text-muted-foreground">
                          {t("collab.youBadge")}
                        </span>
                      )}
                    </div>
                    <div className="font-mono text-[11px] text-muted-foreground sm:text-[10.5px]">
                      ID {c.user.public_id}
                    </div>
                  </div>
                  {!isOwner && (
                    <span className="shrink-0 rounded-full bg-secondary px-2.5 py-1 text-[11px] font-medium text-muted-foreground sm:py-0.5">
                      {c.role === "editor" ? t("collab.roleEditor") : t("collab.roleViewer")}
                    </span>
                  )}
                </div>

                {isOwner && (
                  <>
                    {/* Mobile: Full-Width Touch-Friendly Role Toggle + Remove Button */}
                    <div className="flex items-center gap-2 pl-12 sm:hidden">
                      <div className="grid h-9 flex-1 grid-cols-2 gap-1 rounded-xl bg-secondary/80 p-0.5">
                        {(["editor", "viewer"] as const).map((r) => (
                          <button
                            key={r}
                            type="button"
                            disabled={busy}
                            onClick={() => {
                              if (c.role !== r) void handleRoleChange(c.user.id, r);
                            }}
                            className={`rounded-lg text-xs font-medium transition-colors ${
                              c.role === r
                                ? "bg-background font-semibold text-foreground shadow-2xs"
                                : "text-muted-foreground"
                            }`}
                          >
                            {r === "editor" ? t("collab.roleEditor") : t("collab.roleViewer")}
                          </button>
                        ))}
                      </div>
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={busy}
                        aria-label={t("collab.removeMember")}
                        className="h-9 shrink-0 rounded-xl px-2.5 text-xs text-destructive hover:bg-destructive/10 hover:text-destructive"
                        onClick={() => void handleRemove(c.user.id, false)}
                      >
                        <Trash2 className="size-3.5" />
                        <span>{t("common.delete")}</span>
                      </Button>
                    </div>

                    {/* Desktop: Compact Inline Role Select + Remove Icon */}
                    <div className="hidden items-center gap-1.5 sm:flex">
                      <Select
                        value={c.role}
                        disabled={busy}
                        onValueChange={(v) => {
                          if (v === "editor" || v === "viewer") {
                            void handleRoleChange(c.user.id, v);
                          }
                        }}
                      >
                        <SelectTrigger className="h-7.5 w-23 rounded-lg bg-secondary px-2 text-[11px]">
                          <SelectValue>
                            {c.role === "editor" ? t("collab.roleEditor") : t("collab.roleViewer")}
                          </SelectValue>
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="editor">{t("collab.roleEditor")}</SelectItem>
                          <SelectItem value="viewer">{t("collab.roleViewer")}</SelectItem>
                        </SelectContent>
                      </Select>

                      <Button
                        type="button"
                        variant="ghost"
                        size="icon-xs"
                        disabled={busy}
                        aria-label={t("collab.removeMember")}
                        className="text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                        onClick={() => void handleRemove(c.user.id, false)}
                      >
                        <Trash2 className="size-3.5" />
                      </Button>
                    </div>
                  </>
                )}
              </div>
            );
          })}

          {data.collaborators.length === 0 && (
            <div className="px-3.5 py-5 text-center text-xs text-muted-foreground">
              {t("collab.emptyCollaborators")}
            </div>
          )}
        </div>
      </div>

      {/* Self Leave Button for Direct Collaborators */}
      {!isOwner && isDirectCollaborator && user && (
        <div className="flex justify-end pt-1">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={busy}
            className="h-11 w-full rounded-xl border-destructive/30 text-sm text-destructive hover:bg-destructive/10 hover:text-destructive sm:h-8.5 sm:w-auto sm:text-xs"
            onClick={() => setLeaveConfirmOpen(true)}
          >
            <LogOut className="size-4 sm:size-3.5" />
            {t("collab.leaveBtn")}
          </Button>
        </div>
      )}

      <ConfirmDialog
        open={leaveConfirmOpen}
        onOpenChange={setLeaveConfirmOpen}
        title={t("collab.leaveConfirmTitle")}
        description={t("collab.leaveConfirmDesc")}
        confirmLabel={t("collab.leaveBtn")}
        destructive
        onConfirm={() => {
          if (user) {
            void handleRemove(user.id, true);
          }
        }}
      />
    </div>
  );
}
