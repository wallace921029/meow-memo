import { useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { AnimatePresence, motion } from "motion/react";
import { AlertCircle, Check, ChevronDown, Copy, Plus, Trash2 } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { SPRING_GENTLE } from "@/lib/motion";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { toast } from "@/components/ui/toast";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useCopyText } from "@/hooks/use-copy-text";
import type { McpApiKey, McpApiKeyCreated, McpScope } from "@/types/api";
import { useSettingsData } from "./use-settings-data";

export default function McpPage() {
  const { t } = useTranslation();
  const { copiedId, copyText } = useCopyText();

  const allScopes: Array<{ value: McpScope; label: string; desc: string }> = [
    { value: "notes:read", label: "notes:read", desc: t("settings.scopeNotesRead") },
    { value: "notes:write", label: "notes:write", desc: t("settings.scopeNotesWrite") },
    { value: "todos:read", label: "todos:read", desc: t("settings.scopeTodosRead") },
    { value: "todos:write", label: "todos:write", desc: t("settings.scopeTodosWrite") },
    { value: "tasks:read", label: "tasks:read", desc: t("settings.scopeTasksRead") },
    { value: "tasks:write", label: "tasks:write", desc: t("settings.scopeTasksWrite") },
    { value: "knowledge:read", label: "knowledge:read", desc: t("settings.scopeKnowledgeRead") },
    { value: "knowledge:write", label: "knowledge:write", desc: t("settings.scopeKnowledgeWrite") },
    { value: "memories:read", label: "memories:read", desc: t("settings.scopeMemoriesRead") },
    { value: "memories:write", label: "memories:write", desc: t("settings.scopeMemoriesWrite") },
    { value: "friends:read", label: "friends:read", desc: t("settings.scopeFriendsRead") },
    { value: "friends:write", label: "friends:write", desc: t("settings.scopeFriendsWrite") },
    { value: "account:read", label: "account:read", desc: t("settings.scopeAccountRead") },
    { value: "account:write", label: "account:write", desc: t("settings.scopeAccountWrite") },
  ];

  const [mcpKeys, setMcpKeys] = useState<McpApiKey[]>([]);
  const [keyDialogOpen, setKeyDialogOpen] = useState(false);
  const [newKeyName, setNewKeyName] = useState("");
  const [newKeyScopes, setNewKeyScopes] = useState<McpScope[]>([
    "notes:read",
    "notes:write",
    "todos:read",
    "todos:write",
    "tasks:read",
    "tasks:write",
    "knowledge:read",
    "knowledge:write",
    "memories:read",
    "memories:write",
    "friends:read",
    // friends:write affects other people and account:* the account itself, so they stay opt-in.
  ]);
  const [newKeyExpiry, setNewKeyExpiry] = useState("");
  const [expandedKeyIds, setExpandedKeyIds] = useState<Set<string>>(() => new Set());

  const [deleteKeyTarget, setDeleteKeyTarget] = useState<McpApiKey | null>(null);

  const mcpEndpointUrl = `${window.location.origin}/mcp`;

  const loadKeys = useSettingsData<McpApiKey[]>("/mcp-keys", setMcpKeys);

  const handleCreateKey = async () => {
    if (!newKeyName.trim() || newKeyScopes.length === 0) return;
    try {
      const res = await api.post<McpApiKeyCreated>("/mcp-keys", {
        name: newKeyName.trim(),
        scopes: newKeyScopes,
        expires_in_days: newKeyExpiry.trim() ? Number(newKeyExpiry) : null,
      });
      setKeyDialogOpen(false);
      setNewKeyName("");
      setNewKeyExpiry("");
      setMcpKeys((prev) => [res.data, ...prev.filter((item) => item.id !== res.data.id)]);
      toast.add({ title: t("settings.mcpCreatedToast", { name: res.data.name }), type: "success" });
      await loadKeys();
    } catch (err) {
      toast.add({ title: getApiError(err, t("settings.mcpCreateFailed")), type: "error" });
    }
  };

  const toggleKeyExpanded = (keyId: string) => {
    setExpandedKeyIds((prev) => {
      const next = new Set(prev);
      if (next.has(keyId)) next.delete(keyId);
      else next.add(keyId);
      return next;
    });
  };

  const handleDeleteKey = async (k: McpApiKey) => {
    try {
      await api.delete(`/mcp-keys/${k.id}`);
      setExpandedKeyIds((prev) => {
        if (!prev.has(k.id)) return prev;
        const next = new Set(prev);
        next.delete(k.id);
        return next;
      });
      toast.add({ title: t("settings.mcpDeletedToast", { name: k.name }), type: "info" });
      await loadKeys();
    } catch (err) {
      toast.add({ title: getApiError(err, t("settings.mcpDeleteFailed")), type: "error" });
    }
  };

  const buildMcpJsonConfig = (rawKey: string) =>
    JSON.stringify(
      {
        mcpServers: {
          "meow-memo": {
            url: mcpEndpointUrl,
            headers: {
              Authorization: `Bearer ${rawKey}`,
            },
          },
        },
      },
      null,
      2,
    );

  return (
    <>
      <div className="space-y-5">
        <div className="flex flex-col justify-between gap-3 border-b border-border/60 pb-4 sm:flex-row sm:items-center">
          <div>
            <h2 className="text-base font-semibold">{t("settings.mcpTitle")}</h2>
            <p className="mt-1 text-xs text-muted-foreground">{t("settings.mcpDesc")}</p>
          </div>
          <Button
            size="sm"
            className="self-start rounded-xl sm:self-auto"
            onClick={() => setKeyDialogOpen(true)}
          >
            <Plus className="size-3.5" />
            {t("settings.mcpIssueKey")}
          </Button>
        </div>

        <div className="flex items-center gap-2 rounded-xl border border-border bg-secondary px-3 py-2 font-mono text-xs">
          <span className="flex-1 truncate text-foreground/85">{mcpEndpointUrl}</span>
          <Button
            variant="ghost"
            size="xs"
            className="shrink-0 rounded-lg"
            onClick={() => void copyText("endpoint", mcpEndpointUrl)}
          >
            {copiedId === "endpoint" ? (
              <Check className="size-3 text-emerald-600" />
            ) : (
              <Copy className="size-3" />
            )}
            {t("common.copy")}
          </Button>
        </div>

        {mcpKeys.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-border p-10 text-center text-xs text-muted-foreground">
            {t("settings.mcpEmpty")}
          </div>
        ) : (
          <div className="space-y-2.5">
            {mcpKeys.map((k) => {
              const revoked = Boolean(k.revoked_at);
              const isExpanded = expandedKeyIds.has(k.id);
              return (
                <div
                  key={k.id}
                  className="glass-card min-w-0 overflow-hidden rounded-2xl p-4"
                >
                  <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
                    <div className="min-w-0 space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold">{k.name}</span>
                        <code className="rounded-md bg-muted px-1.5 py-0.5 text-[11px]">
                          {k.key_prefix}…
                        </code>
                        {revoked ? (
                          <Badge variant="destructive" className="rounded-full text-[10px]">
                            {t("settings.mcpRevoked")}
                          </Badge>
                        ) : (
                          <span className="rounded-full bg-emerald-500/12 px-2 py-0.5 text-[10.5px] font-medium text-emerald-700 dark:text-emerald-300">
                            {t("settings.mcpActive")}
                          </span>
                        )}
                      </div>
                      <div className="flex flex-wrap gap-1">
                        {k.scopes.map((sc) => (
                          <span
                            key={sc}
                            className="rounded-md border border-border bg-card px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground"
                          >
                            {sc}
                          </span>
                        ))}
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        {t("settings.mcpCreatedAt", {
                          time: dayjs(k.created_at).format("YYYY-MM-DD HH:mm"),
                        })}
                        {k.last_used_at &&
                          t("settings.mcpLastUsed", {
                            time: dayjs(k.last_used_at).format("MM-DD HH:mm"),
                          })}
                      </div>
                    </div>
                    <div className="flex shrink-0 flex-wrap items-center gap-1.5 self-start sm:self-auto">
                      {!revoked && (
                        <Button
                          variant="outline"
                          size="xs"
                          className="rounded-lg"
                          onClick={() => toggleKeyExpanded(k.id)}
                        >
                          <ChevronDown
                            className={`size-3 transition-transform duration-150 ${
                              isExpanded ? "rotate-180" : ""
                            }`}
                          />
                          {isExpanded
                            ? t("settings.mcpHideButton")
                            : t("settings.mcpViewButton")}
                        </Button>
                      )}
                      <Button
                        variant="destructive"
                        size="xs"
                        className="rounded-lg"
                        onClick={() => setDeleteKeyTarget(k)}
                      >
                        <Trash2 className="size-3" />
                        {t("settings.mcpDeleteButton")}
                      </Button>
                    </div>
                  </div>

                  <AnimatePresence initial={false}>
                    {isExpanded && !revoked && (
                      <motion.div
                        initial={{ height: 0, opacity: 0 }}
                        animate={{ height: "auto", opacity: 1 }}
                        exit={{ height: 0, opacity: 0 }}
                        transition={SPRING_GENTLE}
                        className="overflow-hidden"
                      >
                        <div className="mt-3.5 min-w-0 space-y-3 border-t border-border/60 pt-3.5">
                          {k.raw_key ? (
                            <>
                              <div className="min-w-0 space-y-1.5">
                                <div className="flex items-center justify-between gap-2 text-xs font-medium">
                                  <span>{t("settings.mcpKeyLabel")}</span>
                                  <Button
                                    size="xs"
                                    variant="ghost"
                                    className="shrink-0"
                                    onClick={() =>
                                      k.raw_key &&
                                      void copyText(`raw-key-${k.id}`, k.raw_key)
                                    }
                                  >
                                    {copiedId === `raw-key-${k.id}` ? (
                                      <Check className="size-3 text-emerald-600" />
                                    ) : (
                                      <Copy className="size-3" />
                                    )}
                                    {t("common.copy")}
                                  </Button>
                                </div>
                                <div className="min-w-0 rounded-xl border border-border/70 bg-secondary px-3 py-2 font-mono text-xs leading-5 break-all select-all text-foreground/90">
                                  {k.raw_key}
                                </div>
                              </div>

                              <div className="min-w-0 space-y-1.5">
                                <div className="flex items-center justify-between gap-2 text-xs font-medium">
                                  <span className="truncate">
                                    {t("settings.mcpSnippetLabel")}
                                  </span>
                                  <Button
                                    size="xs"
                                    variant="ghost"
                                    className="shrink-0"
                                    onClick={() =>
                                      k.raw_key &&
                                      void copyText(
                                        `mcp-json-${k.id}`,
                                        buildMcpJsonConfig(k.raw_key),
                                      )
                                    }
                                  >
                                    {copiedId === `mcp-json-${k.id}` ? (
                                      <Check className="size-3 text-emerald-600" />
                                    ) : (
                                      <Copy className="size-3" />
                                    )}
                                    {t("settings.mcpCopyJson")}
                                  </Button>
                                </div>
                                <pre className="w-full max-w-full overflow-x-auto whitespace-pre-wrap break-all rounded-xl border border-border/70 bg-secondary p-3 font-mono text-[11px] leading-5 text-foreground/90 select-all">
                                  {buildMcpJsonConfig(k.raw_key)}
                                </pre>
                              </div>
                            </>
                          ) : (
                            <Alert className="rounded-xl border-amber-500/25 bg-amber-500/10 text-amber-800 dark:text-amber-300">
                              <AlertCircle className="size-4" />
                              <AlertDescription className="text-xs text-amber-800 dark:text-amber-300">
                                {t("settings.mcpLegacyUnavailable")}
                              </AlertDescription>
                            </Alert>
                          )}
                        </div>
                      </motion.div>
                    )}
                  </AnimatePresence>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Create Key Dialog */}
      <Dialog open={keyDialogOpen} onOpenChange={setKeyDialogOpen}>
        <DialogContent className="rounded-2xl sm:max-w-md">
          <DialogHeader>
            <DialogTitle>{t("settings.mcpDialogTitle")}</DialogTitle>
            <DialogDescription>{t("settings.mcpDialogDesc")}</DialogDescription>
          </DialogHeader>
          <DialogBody className="space-y-4">
            <div className="space-y-1.5">
              <Label className="text-xs">{t("settings.mcpNameLabel")}</Label>
              <Input
                value={newKeyName}
                onChange={(e) => setNewKeyName(e.target.value)}
                placeholder={t("settings.mcpNamePlaceholder")}
                className="h-9.5 rounded-xl bg-secondary"
              />
            </div>

            <div className="space-y-2">
              <Label className="text-xs">{t("settings.mcpScopesLabel")}</Label>
              <div className="space-y-2 rounded-xl border border-border bg-secondary/50 p-3">
                {allScopes.map((sc) => {
                  const checked = newKeyScopes.includes(sc.value);
                  return (
                    <label
                      key={sc.value}
                      className="flex cursor-pointer items-start gap-2.5 text-xs"
                    >
                      <Checkbox
                        checked={checked}
                        onCheckedChange={() => {
                          setNewKeyScopes((prev) =>
                            prev.includes(sc.value)
                              ? prev.filter((x) => x !== sc.value)
                              : [...prev, sc.value],
                          );
                        }}
                        className="mt-0.5"
                      />
                      <div>
                        <div className="font-mono font-medium">{sc.label}</div>
                        <div className="text-muted-foreground">{sc.desc}</div>
                      </div>
                    </label>
                  );
                })}
              </div>
            </div>

            <div className="space-y-1.5">
              <Label className="text-xs">{t("settings.mcpExpiryLabel")}</Label>
              <Input
                type="number"
                min={1}
                max={3650}
                value={newKeyExpiry}
                onChange={(e) => setNewKeyExpiry(e.target.value)}
                placeholder={t("settings.mcpExpiryPlaceholder")}
                className="h-9.5 rounded-xl bg-secondary"
              />
            </div>
          </DialogBody>
          <DialogFooter>
            <Button variant="outline" className="rounded-xl" onClick={() => setKeyDialogOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              className="rounded-xl"
              disabled={!newKeyName.trim() || newKeyScopes.length === 0}
              onClick={() => void handleCreateKey()}
            >
              {t("settings.mcpCreateSubmit")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={Boolean(deleteKeyTarget)}
        onOpenChange={(open) => !open && setDeleteKeyTarget(null)}
        title={t("settings.mcpDeleteConfirmTitle")}
        description={t("settings.mcpDeleteConfirmDesc", { name: deleteKeyTarget?.name || "" })}
        confirmLabel={t("settings.mcpConfirmDelete")}
        destructive
        onConfirm={() => {
          if (deleteKeyTarget) void handleDeleteKey(deleteKeyTarget);
        }}
      />
    </>
  );
}
