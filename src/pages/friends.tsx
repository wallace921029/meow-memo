import { useAbortableLoad } from "@/hooks/use-abortable-load";
import { useCallback, useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import {
  ArrowLeft,
  Check,
  Clock,
  Pencil,
  Search,
  Send,
  UserCheck,
  UserMinus,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import { api, getApiError } from "@/lib/api";
import type { FriendItem, FriendRequest, FriendUserSearch } from "@/types/api";
import { Button } from "@/components/ui/button";
import { CatAvatar } from "@/components/ui/cat-avatar";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { MeowEmptyCat } from "@/components/ui/meow-logo";
import { toast } from "@/components/ui/toast";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { optionalText, requiredText } from "@/lib/validation";

const searchSchema = z.object({ query: requiredText() });
const messageSchema = z.object({ message: optionalText(200) });
const remarkSchema = z.object({ remark: optionalText(64) });

function notifyFriendsUpdated() {
  window.dispatchEvent(new Event("meow:friends-updated"));
}

export default function FriendsPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();

  const [tab, setTab] = useState<"friends" | "requests">("friends");
  const [friends, setFriends] = useState<FriendItem[]>([]);
  const [requests, setRequests] = useState<FriendRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);

  // Search & Add
  const [searchQuery, setSearchQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [searchResult, setSearchResult] = useState<FriendUserSearch | null>(null);
  const [searchedOnce, setSearchedOnce] = useState(false);
  const [requestMessage, setRequestMessage] = useState("");
  const [sendingRequest, setSendingRequest] = useState(false);

  // Remark Dialog
  const [remarkTarget, setRemarkTarget] = useState<FriendItem | null>(null);
  const [remarkValue, setRemarkValue] = useState("");
  const [savingRemark, setSavingRemark] = useState(false);

  // Unfriend Confirm
  const [removeTarget, setRemoveTarget] = useState<FriendItem | null>(null);

  const searchForm = useValidation(searchSchema, { query: searchQuery });
  const messageForm = useValidation(messageSchema, { message: requestMessage });
  const remarkForm = useValidation(remarkSchema, { remark: remarkValue });

  const loadAll = useCallback(async (signal?: AbortSignal) => {
    if (!signal) setLoading(true);
    try {
      const [friendsRes, reqRes] = await Promise.all([
        api.get<FriendItem[]>("/friends", { signal }),
        api.get<FriendRequest[]>("/friends/requests", { signal }),
      ]);
      setFriends(friendsRes.data);
      setRequests(reqRes.data);
    } catch (err) {
      if (signal?.aborted) return;
      toast.add({ title: getApiError(err, t("friends.loadFailed")), type: "error" });
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [t]);

  useAbortableLoad(loadAll);

  const incomingPending = useMemo(
    () => requests.filter((r) => r.direction === "incoming" && r.status === "pending"),
    [requests],
  );
  const outgoingPending = useMemo(
    () => requests.filter((r) => r.direction === "outgoing" && r.status === "pending"),
    [requests],
  );
  const historyRequests = useMemo(
    () => requests.filter((r) => r.status !== "pending"),
    [requests],
  );

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    const q = searchQuery.trim();
    if (searching || !searchForm.validate()) return;
    setSearching(true);
    setSearchedOnce(true);
    try {
      const res = await api.get<FriendUserSearch>("/friends/search", { params: { q } });
      setSearchResult(res.data);
      setRequestMessage("");
    } catch (err) {
      toast.add({ title: getApiError(err, t("friends.searchFailed")), type: "error" });
    } finally {
      setSearching(false);
    }
  }

  async function handleSendRequest(targetUserId: string) {
    if (sendingRequest || !messageForm.validate()) return;
    setSendingRequest(true);
    try {
      const res = await api.post<FriendRequest>("/friends/requests", {
        target_user_id: targetUserId,
        message: requestMessage.trim() || undefined,
      });
      if (res.data.status === "accepted") {
        toast.add({ title: t("friends.autoAcceptedToast"), type: "success" });
      } else {
        toast.add({ title: t("friends.requestSentToast"), type: "success" });
      }
      setRequestMessage("");
      setSearchResult((prev) =>
        prev
          ? {
              ...prev,
              relation: res.data.status === "accepted" ? "friend" : "outgoing_pending",
              request_id: res.data.id,
            }
          : prev,
      );
      await loadAll();
      notifyFriendsUpdated();
    } catch (err) {
      toast.add({ title: getApiError(err, t("friends.opFailed")), type: "error" });
    } finally {
      setSendingRequest(false);
    }
  }

  async function handleRespondRequest(
    requestId: string,
    action: "accept" | "reject" | "cancel",
  ) {
    if (busyId) return;
    setBusyId(requestId);
    try {
      await api.post(`/friends/requests/${requestId}/${action}`);
      const msg =
        action === "accept"
          ? t("friends.acceptedToast")
          : action === "reject"
            ? t("friends.rejectedToast")
            : t("friends.cancelledToast");
      toast.add({ title: msg, type: action === "accept" ? "success" : "info" });
      await loadAll();
      notifyFriendsUpdated();
      if (searchResult?.request_id === requestId) {
        setSearchResult((prev) =>
          prev
            ? {
                ...prev,
                relation: action === "accept" ? "friend" : "none",
                request_id: null,
              }
            : prev,
        );
      }
    } catch (err) {
      toast.add({ title: getApiError(err, t("friends.opFailed")), type: "error" });
    } finally {
      setBusyId(null);
    }
  }

  async function handleSaveRemark(e: React.FormEvent) {
    e.preventDefault();
    if (!remarkTarget || savingRemark || !remarkForm.validate()) return;
    setSavingRemark(true);
    try {
      const res = await api.patch<FriendItem>(
        `/friends/${remarkTarget.friend.id}/remark`,
        { remark: remarkValue.trim() || null },
      );
      setFriends((prev) =>
        prev.map((item) => (item.friend.id === res.data.friend.id ? res.data : item)),
      );
      setRemarkTarget(null);
      toast.add({ title: t("friends.remarkSavedToast"), type: "success" });
    } catch (err) {
      toast.add({ title: getApiError(err, t("friends.opFailed")), type: "error" });
    } finally {
      setSavingRemark(false);
    }
  }

  async function handleRemoveFriend(target: FriendItem) {
    setBusyId(target.friend.id);
    try {
      await api.delete(`/friends/${target.friend.id}`);
      setFriends((prev) => prev.filter((f) => f.friend.id !== target.friend.id));
      toast.add({ title: t("friends.removedToast"), type: "info" });
      notifyFriendsUpdated();
    } catch (err) {
      toast.add({ title: getApiError(err, t("friends.opFailed")), type: "error" });
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      {/* Header */}
      <div className="flex shrink-0 items-center justify-between gap-3 border-b border-border/60 px-4 py-3.5 md:px-6">
        <div className="flex min-w-0 items-center gap-2.5">
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            className="rounded-xl md:hidden"
            onClick={() => navigate(-1)}
            aria-label={t("common.back")}
          >
            <ArrowLeft className="size-4" />
          </Button>
          <div className="grid size-8.5 shrink-0 place-items-center rounded-xl bg-primary/12 text-primary">
            <Users className="size-4.5" />
          </div>
          <div className="min-w-0">
            <h1 className="truncate text-base font-semibold tracking-tight md:text-lg">
              {t("friends.title")}
            </h1>
            <p className="truncate text-xs text-muted-foreground">{t("friends.subtitle")}</p>
          </div>
        </div>
      </div>

      {/* Main Content */}
      <div className="flex-1 overflow-y-auto px-4 py-5 pb-24 md:px-6 md:pb-8">
        <div className="mx-auto max-w-3xl space-y-5">
          {/* Search & Add Friend Card */}
          <section className="rounded-2xl border border-border/65 bg-card/70 p-4 shadow-2xs backdrop-blur-sm">
            <div className="mb-2.5 flex items-center gap-2">
              <UserPlus className="size-4 text-primary" />
              <h2 className="text-sm font-semibold">{t("friends.addSectionTitle")}</h2>
            </div>
            <p className="mb-3 text-xs text-muted-foreground">{t("friends.addSectionHint")}</p>

            <form noValidate onSubmit={(e) => void handleSearch(e)} className="flex items-start gap-2">
              <Field {...searchForm.group("query")} className="flex-1 gap-1.5">
                <div className="relative">
                  <Search className="pointer-events-none absolute top-1/2 left-3 size-3.5 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder={t("friends.searchPlaceholder")}
                    className="h-9.5 rounded-xl bg-secondary/70 pl-9 text-xs sm:text-sm"
                    {...searchForm.field("query")}
                  />
                </div>
                <FieldError {...searchForm.error("query")} />
              </Field>
              <Button
                type="submit"
                size="sm"
                disabled={searching}
                className="h-9.5 shrink-0 rounded-xl px-4 text-xs"
              >
                {searching ? t("shell.searching") : t("friends.searchBtn")}
              </Button>
            </form>

            {searchedOnce && !searching && searchResult && (
              <div className="mt-3 rounded-xl border border-border/60 bg-background/70 p-3">
                {!searchResult.found || !searchResult.user ? (
                  <p className="text-center text-xs text-muted-foreground">
                    {t("friends.userNotFound")}
                  </p>
                ) : (
                  <div className="space-y-3">
                    <div className="flex items-center gap-3">
                      <CatAvatar preset={searchResult.user.avatar} className="size-10 shrink-0" />
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-sm font-semibold">
                          {searchResult.user.display_name}
                        </div>
                        <div className="flex items-center gap-2 text-xs text-muted-foreground">
                          <span>@{searchResult.user.username}</span>
                          <span className="font-mono">ID {searchResult.user.public_id}</span>
                        </div>
                      </div>

                      {searchResult.relation === "self" && (
                        <span className="rounded-full bg-secondary px-2.5 py-1 text-xs text-muted-foreground">
                          {t("friends.relationSelf")}
                        </span>
                      )}
                      {searchResult.relation === "friend" && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/12 px-2.5 py-1 text-xs font-medium text-emerald-600 dark:text-emerald-400">
                          <UserCheck className="size-3.5" />
                          {t("friends.relationFriend")}
                        </span>
                      )}
                      {searchResult.relation === "outgoing_pending" && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/12 px-2.5 py-1 text-xs font-medium text-amber-600 dark:text-amber-400">
                          <Clock className="size-3.5" />
                          {t("friends.relationOutgoingPending")}
                        </span>
                      )}
                      {searchResult.relation === "incoming_pending" && searchResult.request_id && (
                        <Button
                          type="button"
                          size="sm"
                          disabled={busyId === searchResult.request_id}
                          className="h-8 rounded-xl px-3 text-xs"
                          onClick={() =>
                            void handleRespondRequest(searchResult.request_id!, "accept")
                          }
                        >
                          <Check className="size-3.5" />
                          {t("friends.acceptBtn")}
                        </Button>
                      )}
                    </div>

                    {searchResult.relation === "none" && (
                      <div className="flex flex-col gap-2 sm:flex-row">
                        <Field {...messageForm.group("message")} className="flex-1 gap-1.5">
                          <Input
                            value={requestMessage}
                            onChange={(e) => setRequestMessage(e.target.value)}
                            maxLength={200}
                            placeholder={t("friends.messagePlaceholder")}
                            className="h-9 rounded-xl bg-secondary/70 text-xs"
                            {...messageForm.field("message")}
                          />
                          <FieldError {...messageForm.error("message")} />
                        </Field>
                        <Button
                          type="button"
                          size="sm"
                          disabled={sendingRequest}
                          className="h-9 shrink-0 rounded-xl px-3.5 text-xs"
                          onClick={() => void handleSendRequest(searchResult.user!.id)}
                        >
                          <Send className="size-3.5" />
                          {t("friends.sendRequestBtn")}
                        </Button>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </section>

          {/* Tabs: My Friends / Requests */}
          <div className="flex items-center gap-1 rounded-xl bg-secondary/70 p-1">
            <button
              type="button"
              onClick={() => setTab("friends")}
              className={`flex flex-1 items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-medium transition-all ${
                tab === "friends"
                  ? "bg-background text-foreground shadow-xs"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <Users className="size-3.5" />
              <span>{t("friends.tabFriends")}</span>
              <span className="rounded-full bg-foreground/8 px-1.5 py-0.2 font-mono text-[10.5px]">
                {friends.length}
              </span>
            </button>
            <button
              type="button"
              onClick={() => setTab("requests")}
              className={`flex flex-1 items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-medium transition-all ${
                tab === "requests"
                  ? "bg-background text-foreground shadow-xs"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <UserPlus className="size-3.5" />
              <span>{t("friends.tabRequests")}</span>
              {incomingPending.length > 0 && (
                <span className="rounded-full bg-destructive px-1.5 py-0.2 font-mono text-[10.5px] font-semibold text-white">
                  {incomingPending.length}
                </span>
              )}
            </button>
          </div>

          {loading ? (
            <div className="py-12 text-center text-xs text-muted-foreground">
              {t("common.loading")}
            </div>
          ) : tab === "friends" ? (
            friends.length === 0 ? (
              <div className="flex flex-col items-center rounded-2xl border border-dashed border-border/70 py-14 text-center">
                <MeowEmptyCat variant="sleeping" size={64} className="mb-3 opacity-90" />
                <p className="text-sm font-medium text-foreground">{t("friends.emptyTitle")}</p>
                <p className="mt-1 max-w-xs text-xs text-muted-foreground">
                  {t("friends.emptyDesc")}
                </p>
              </div>
            ) : (
              <div className="divide-y divide-border/50 overflow-hidden rounded-2xl border border-border/65 bg-card/70">
                {friends.map((item) => {
                  const baseName = item.friend.nickname || item.friend.username;
                  return (
                    <div
                      key={item.id}
                      className="flex items-center gap-3 px-4 py-3 transition-colors hover:bg-secondary/40"
                    >
                      <CatAvatar preset={item.friend.avatar} className="size-10 shrink-0" />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="truncate text-sm font-semibold text-foreground">
                            {item.friend.display_name}
                          </span>
                          {item.remark && (
                            <span className="rounded-md bg-secondary px-1.5 py-0.5 text-[10.5px] text-muted-foreground">
                              {baseName}
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11.5px] text-muted-foreground">
                          <span className="font-mono">ID {item.friend.public_id}</span>
                          <span>@{item.friend.username}</span>
                          <span>
                            {t("friends.friendsSince", {
                              date: dayjs(item.created_at).format("YYYY-MM-DD"),
                            })}
                          </span>
                        </div>
                      </div>

                      <div className="flex shrink-0 items-center gap-1">
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          className="h-8 rounded-xl px-2.5 text-xs text-muted-foreground hover:text-foreground"
                          onClick={() => {
                            setRemarkTarget(item);
                            setRemarkValue(item.remark ?? "");
                          }}
                        >
                          <Pencil className="size-3.5" />
                          <span className="hidden sm:inline">{t("friends.editRemark")}</span>
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          disabled={busyId === item.friend.id}
                          className="h-8 rounded-xl px-2.5 text-xs text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                          onClick={() => setRemoveTarget(item)}
                        >
                          <UserMinus className="size-3.5" />
                          <span className="hidden sm:inline">{t("friends.unfriendBtn")}</span>
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )
          ) : (
            <div className="space-y-4">
              {/* Incoming Pending */}
              <div className="space-y-2">
                <h3 className="px-1 text-xs font-semibold text-muted-foreground">
                  {t("friends.incomingSection")} ({incomingPending.length})
                </h3>
                {incomingPending.length === 0 ? (
                  <div className="rounded-2xl border border-border/60 bg-card/50 px-4 py-6 text-center text-xs text-muted-foreground">
                    {t("friends.noIncoming")}
                  </div>
                ) : (
                  <div className="divide-y divide-border/50 overflow-hidden rounded-2xl border border-border/65 bg-card/70">
                    {incomingPending.map((req) => (
                      <div key={req.id} className="flex items-center gap-3 px-4 py-3">
                        <CatAvatar preset={req.peer.avatar} className="size-10 shrink-0" />
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2">
                            <span className="truncate text-sm font-semibold">
                              {req.peer.display_name}
                            </span>
                            <span className="font-mono text-[11px] text-muted-foreground">
                              ID {req.peer.public_id}
                            </span>
                          </div>
                          {req.message && (
                            <p className="mt-0.5 text-xs text-muted-foreground">“{req.message}”</p>
                          )}
                          <p className="mt-0.5 text-[11px] text-muted-foreground/80">
                            {dayjs(req.created_at).format("YYYY-MM-DD HH:mm")}
                          </p>
                        </div>
                        <div className="flex shrink-0 items-center gap-1.5">
                          <Button
                            type="button"
                            size="sm"
                            disabled={busyId === req.id}
                            className="h-8 rounded-xl px-3 text-xs"
                            onClick={() => void handleRespondRequest(req.id, "accept")}
                          >
                            <Check className="size-3.5" />
                            {t("friends.acceptBtn")}
                          </Button>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={busyId === req.id}
                            className="h-8 rounded-xl px-2.5 text-xs"
                            onClick={() => void handleRespondRequest(req.id, "reject")}
                          >
                            <X className="size-3.5" />
                            {t("friends.rejectBtn")}
                          </Button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Outgoing Pending */}
              {outgoingPending.length > 0 && (
                <div className="space-y-2">
                  <h3 className="px-1 text-xs font-semibold text-muted-foreground">
                    {t("friends.outgoingSection")} ({outgoingPending.length})
                  </h3>
                  <div className="divide-y divide-border/50 overflow-hidden rounded-2xl border border-border/65 bg-card/70">
                    {outgoingPending.map((req) => (
                      <div key={req.id} className="flex items-center gap-3 px-4 py-3">
                        <CatAvatar preset={req.peer.avatar} className="size-9 shrink-0" />
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2">
                            <span className="truncate text-sm font-medium">
                              {req.peer.display_name}
                            </span>
                            <span className="font-mono text-[11px] text-muted-foreground">
                              ID {req.peer.public_id}
                            </span>
                          </div>
                          {req.message && (
                            <p className="mt-0.5 text-xs text-muted-foreground">“{req.message}”</p>
                          )}
                        </div>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          disabled={busyId === req.id}
                          className="h-8 rounded-xl px-2.5 text-xs text-muted-foreground hover:text-destructive"
                          onClick={() => void handleRespondRequest(req.id, "cancel")}
                        >
                          {t("friends.cancelBtn")}
                        </Button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* History */}
              {historyRequests.length > 0 && (
                <div className="space-y-2">
                  <h3 className="px-1 text-xs font-semibold text-muted-foreground">
                    {t("friends.historySection")}
                  </h3>
                  <div className="divide-y divide-border/50 overflow-hidden rounded-2xl border border-border/50 bg-card/50">
                    {historyRequests.slice(0, 15).map((req) => (
                      <div key={req.id} className="flex items-center gap-3 px-4 py-2.5">
                        <CatAvatar preset={req.peer.avatar} className="size-8 shrink-0" />
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-xs font-medium">
                            {req.peer.display_name}
                          </div>
                          <div className="text-[11px] text-muted-foreground">
                            {req.direction === "incoming"
                              ? t("friends.dirIncoming")
                              : t("friends.dirOutgoing")}{" "}
                            · {dayjs(req.created_at).format("YYYY-MM-DD HH:mm")}
                          </div>
                        </div>
                        <span className="rounded-full bg-secondary px-2 py-0.5 text-[11px] text-muted-foreground">
                          {req.status === "accepted"
                            ? t("friends.statusAccepted")
                            : req.status === "rejected"
                              ? t("friends.statusRejected")
                              : t("friends.statusCancelled")}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Edit Remark Dialog */}
      <Dialog open={Boolean(remarkTarget)} onOpenChange={(o) => !o && setRemarkTarget(null)}>
        <DialogContent className="rounded-2xl sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>{t("friends.editRemarkTitle")}</DialogTitle>
            <DialogDescription className="text-xs">
              {t("friends.editRemarkDesc", {
                name: remarkTarget?.friend.nickname || remarkTarget?.friend.username || "",
              })}
            </DialogDescription>
          </DialogHeader>
          <form noValidate onSubmit={(e) => void handleSaveRemark(e)} className="flex min-h-0 flex-col gap-4">
            <DialogBody>
              <Field {...remarkForm.group("remark")} className="gap-1.5">
                <FieldLabel htmlFor="friend-remark" className="text-xs">
                  {t("friends.remarkLabel")}
                </FieldLabel>
                <Input
                  id="friend-remark"
                  autoFocus
                  maxLength={64}
                  value={remarkValue}
                  onChange={(e) => setRemarkValue(e.target.value)}
                  placeholder={t("friends.remarkPlaceholder")}
                  className="h-9.5 rounded-xl bg-secondary text-sm"
                  {...remarkForm.field("remark")}
                />
                <FieldError {...remarkForm.error("remark")} />
              </Field>
            </DialogBody>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="rounded-xl"
                onClick={() => setRemarkTarget(null)}
              >
                {t("common.cancel")}
              </Button>
              <Button type="submit" size="sm" disabled={savingRemark} className="rounded-xl">
                {t("common.save")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Unfriend Confirm Dialog */}
      <ConfirmDialog
        open={Boolean(removeTarget)}
        onOpenChange={(o) => !o && setRemoveTarget(null)}
        title={t("friends.unfriendConfirmTitle")}
        description={t("friends.unfriendConfirmDesc", {
          name: removeTarget?.friend.display_name ?? "",
        })}
        confirmLabel={t("friends.unfriendBtn")}
        destructive
        onConfirm={() => {
          if (removeTarget) {
            const target = removeTarget;
            setRemoveTarget(null);
            void handleRemoveFriend(target);
          }
        }}
      />
    </div>
  );
}
