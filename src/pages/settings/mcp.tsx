import { useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { AnimatePresence, motion } from "motion/react";
import {
  AlertCircle,
  Brain,
  Check,
  CheckSquare,
  ChevronDown,
  Copy,
  FileText,
  Kanban,
  Library,
  Plus,
  Shield,
  Sparkles,
  Trash2,
  Users,
  type LucideIcon,
} from "lucide-react";
import i18n from "@/i18n";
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
  ResponsiveModal,
  ResponsiveModalBody,
  ResponsiveModalDescription,
  ResponsiveModalFooter,
  ResponsiveModalHeader,
  ResponsiveModalTitle,
} from "@/components/ui/responsive-modal";
import { useCopyText } from "@/hooks/use-copy-text";
import type { McpApiKey, McpApiKeyCreated, McpScope } from "@/types/api";
import { useSettingsData } from "./use-settings-data";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { numberText, requiredText } from "@/lib/validation";

const keySchema = z.object({
  name: requiredText(120),
  scopes: z.array(z.string()).min(1, { error: () => i18n.t("validation.scopes") }),
  expiry: numberText(1, 3650, { optional: true }),
});

interface ScopeItem {
  value: McpScope;
  kind: "read" | "write";
  desc: string;
}

interface ScopeModuleGroup {
  id: string;
  label: string;
  icon: LucideIcon;
  sensitive?: boolean;
  scopes: ScopeItem[];
}

const DEFAULT_SCOPES: McpScope[] = [
  "wiki:read",
  "wiki:write",
  "notes:read",
  "notes:write",
  "knowledge:read",
  "knowledge:write",
  "todos:read",
  "todos:write",
  "tasks:read",
  "tasks:write",
  "memories:read",
  "memories:write",
];

export default function McpPage() {
  const { t } = useTranslation();
  const { copiedId, copyText } = useCopyText();

  const scopeSections: Array<{ title: string; modules: ScopeModuleGroup[] }> = [
    {
      title: t("settings.scopeGroupContent"),
      modules: [
        {
          id: "wiki",
          label: t("settings.scopeModuleWiki"),
          icon: Sparkles,
          scopes: [
            { value: "wiki:read", kind: "read", desc: t("settings.scopeWikiRead") },
            { value: "wiki:write", kind: "write", desc: t("settings.scopeWikiWrite") },
          ],
        },
        {
          id: "notes",
          label: t("settings.scopeModuleNotes"),
          icon: FileText,
          scopes: [
            { value: "notes:read", kind: "read", desc: t("settings.scopeNotesRead") },
            { value: "notes:write", kind: "write", desc: t("settings.scopeNotesWrite") },
          ],
        },
        {
          id: "knowledge",
          label: t("settings.scopeModuleKnowledge"),
          icon: Library,
          scopes: [
            { value: "knowledge:read", kind: "read", desc: t("settings.scopeKnowledgeRead") },
            { value: "knowledge:write", kind: "write", desc: t("settings.scopeKnowledgeWrite") },
          ],
        },
        {
          id: "todos",
          label: t("settings.scopeModuleTodos"),
          icon: CheckSquare,
          scopes: [
            { value: "todos:read", kind: "read", desc: t("settings.scopeTodosRead") },
            { value: "todos:write", kind: "write", desc: t("settings.scopeTodosWrite") },
          ],
        },
        {
          id: "tasks",
          label: t("settings.scopeModuleTasks"),
          icon: Kanban,
          scopes: [
            { value: "tasks:read", kind: "read", desc: t("settings.scopeTasksRead") },
            { value: "tasks:write", kind: "write", desc: t("settings.scopeTasksWrite") },
          ],
        },
        {
          id: "memories",
          label: t("settings.scopeModuleMemories"),
          icon: Brain,
          scopes: [
            { value: "memories:read", kind: "read", desc: t("settings.scopeMemoriesRead") },
            { value: "memories:write", kind: "write", desc: t("settings.scopeMemoriesWrite") },
          ],
        },
      ],
    },
    {
      title: t("settings.scopeGroupSensitive"),
      modules: [
        {
          id: "friends",
          label: t("settings.scopeModuleFriends"),
          icon: Users,
          scopes: [
            { value: "friends:read", kind: "read", desc: t("settings.scopeFriendsRead") },
            { value: "friends:write", kind: "write", desc: t("settings.scopeFriendsWrite") },
          ],
        },
        {
          id: "account",
          label: t("settings.scopeModuleAccount"),
          icon: Shield,
          sensitive: true,
          scopes: [
            { value: "account:read", kind: "read", desc: t("settings.scopeAccountRead") },
            { value: "account:write", kind: "write", desc: t("settings.scopeAccountWrite") },
          ],
        },
      ],
    },
  ];

  const allScopeValues: McpScope[] = scopeSections.flatMap((section) =>
    section.modules.flatMap((mod) => mod.scopes.map((sc) => sc.value)),
  );
  const readOnlyScopeValues: McpScope[] = scopeSections.flatMap((section) =>
    section.modules.flatMap((mod) =>
      mod.scopes.filter((sc) => sc.kind === "read").map((sc) => sc.value),
    ),
  );

  const toggleScope = (scope: McpScope) => {
    setNewKeyScopes((prev) =>
      prev.includes(scope) ? prev.filter((x) => x !== scope) : [...prev, scope],
    );
  };

  const toggleModuleScopes = (mod: ScopeModuleGroup) => {
    const values = mod.scopes.map((sc) => sc.value);
    const allChecked = values.every((v) => newKeyScopes.includes(v));
    setNewKeyScopes((prev) =>
      allChecked
        ? prev.filter((x) => !values.includes(x))
        : Array.from(new Set([...prev, ...values])),
    );
  };

  const [mcpKeys, setMcpKeys] = useState<McpApiKey[]>([]);
  const [keyDialogOpen, setKeyDialogOpen] = useState(false);
  const [newKeyName, setNewKeyName] = useState("");
  const [newKeyScopes, setNewKeyScopes] = useState<McpScope[]>(DEFAULT_SCOPES);
  const [newKeyExpiry, setNewKeyExpiry] = useState("");
  const [expandedKeyIds, setExpandedKeyIds] = useState<Set<string>>(() => new Set());

  const [deleteKeyTarget, setDeleteKeyTarget] = useState<McpApiKey | null>(null);

  const mcpEndpointUrl = `${window.location.origin}/mcp`;

  const loadKeys = useSettingsData<McpApiKey[]>("/mcp-keys", setMcpKeys);

  const form = useValidation(keySchema, {
    name: newKeyName,
    scopes: newKeyScopes,
    expiry: newKeyExpiry,
  });

  const handleCreateKey = async () => {
    if (!form.validate()) return;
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
            onClick={() => {
              form.reset();
              setKeyDialogOpen(true);
            }}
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

      {/* Create Key Modal (Bottom Sheet on mobile, Dialog on desktop) */}
      <ResponsiveModal
        open={keyDialogOpen}
        onOpenChange={setKeyDialogOpen}
        mobileVariant="sheet"
        desktopClassName="sm:max-w-xl"
        mobileClassName="max-h-[92dvh]"
      >
        <ResponsiveModalHeader>
          <ResponsiveModalTitle>{t("settings.mcpDialogTitle")}</ResponsiveModalTitle>
          <ResponsiveModalDescription>{t("settings.mcpDialogDesc")}</ResponsiveModalDescription>
        </ResponsiveModalHeader>
        <ResponsiveModalBody className="space-y-4">
            <Field {...form.group("name")} className="gap-1.5">
              <FieldLabel htmlFor="mcp-key-name" className="text-xs">{t("settings.mcpNameLabel")}</FieldLabel>
              <Input
                id="mcp-key-name"
                value={newKeyName}
                onChange={(e) => setNewKeyName(e.target.value)}
                placeholder={t("settings.mcpNamePlaceholder")}
                className="h-9.5 rounded-xl bg-secondary"
                {...form.field("name")}
              />
              <FieldError {...form.error("name")} />
            </Field>

            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Label className="text-xs">{t("settings.mcpScopesLabel")}</Label>
                  <span className="rounded-full bg-secondary px-2 py-0.5 text-[10.5px] font-medium text-muted-foreground tabular-nums">
                    {t("settings.scopeSelectedCount", {
                      count: newKeyScopes.length,
                      total: allScopeValues.length,
                    })}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-1">
                  <button
                    type="button"
                    onClick={() => setNewKeyScopes(DEFAULT_SCOPES)}
                    className="rounded-lg bg-secondary px-2 py-1 text-[11px] font-medium text-muted-foreground transition-colors hover:bg-secondary/80 hover:text-foreground"
                  >
                    {t("settings.scopePresetRecommended")}
                  </button>
                  <button
                    type="button"
                    onClick={() => setNewKeyScopes(readOnlyScopeValues)}
                    className="rounded-lg bg-secondary px-2 py-1 text-[11px] font-medium text-muted-foreground transition-colors hover:bg-secondary/80 hover:text-foreground"
                  >
                    {t("settings.scopePresetReadOnly")}
                  </button>
                  <button
                    type="button"
                    onClick={() => setNewKeyScopes(allScopeValues)}
                    className="rounded-lg bg-secondary px-2 py-1 text-[11px] font-medium text-muted-foreground transition-colors hover:bg-secondary/80 hover:text-foreground"
                  >
                    {t("settings.scopePresetAll")}
                  </button>
                  <button
                    type="button"
                    onClick={() => setNewKeyScopes([])}
                    className="rounded-lg bg-secondary px-2 py-1 text-[11px] font-medium text-muted-foreground transition-colors hover:bg-secondary/80 hover:text-foreground"
                  >
                    {t("settings.scopePresetClear")}
                  </button>
                </div>
              </div>

              <FieldError {...form.error("scopes")} />
              <div
                role="group"
                tabIndex={-1}
                aria-label={t("settings.mcpScopesLabel")}
                className="space-y-3.5 outline-none"
                {...form.field("scopes")}
              >
                {scopeSections.map((section) => (
                  <div key={section.title} className="space-y-2">
                    <div className="px-0.5 text-[11px] font-semibold tracking-wide text-muted-foreground">
                      {section.title}
                    </div>
                    <div className="space-y-2">
                      {section.modules.map((mod) => {
                        const Icon = mod.icon;
                        const modValues = mod.scopes.map((sc) => sc.value);
                        const checkedCount = modValues.filter((v) =>
                          newKeyScopes.includes(v),
                        ).length;
                        const allChecked = checkedCount === modValues.length;
                        const partiallyChecked = checkedCount > 0 && !allChecked;
                        return (
                          <div
                            key={mod.id}
                            className={`rounded-xl border p-2.5 transition-colors ${
                              mod.sensitive
                                ? "border-amber-500/25 bg-amber-500/[0.03]"
                                : "border-border/80 bg-secondary/40"
                            }`}
                          >
                            <div className="mb-2 flex items-center justify-between gap-2 px-0.5">
                              <label className="inline-flex cursor-pointer items-center gap-1.5 text-left text-xs font-semibold text-foreground transition-colors hover:text-primary">
                                <Checkbox
                                  checked={allChecked}
                                  indeterminate={partiallyChecked}
                                  onCheckedChange={() => toggleModuleScopes(mod)}
                                />
                                <Icon className="size-3.5 text-primary/85" />
                                <span>{mod.label}</span>
                              </label>
                              {mod.sensitive && (
                                <span className="rounded-full bg-amber-500/12 px-2 py-0.5 text-[10px] font-medium text-amber-700 dark:text-amber-300">
                                  {t("settings.scopeSensitiveHint")}
                                </span>
                              )}
                            </div>

                            <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                              {mod.scopes.map((sc) => {
                                const checked = newKeyScopes.includes(sc.value);
                                return (
                                  <label
                                    key={sc.value}
                                    className={`flex cursor-pointer items-start gap-2 rounded-lg border px-2.5 py-2 text-xs transition-colors ${
                                      checked
                                        ? "border-primary/35 bg-card/90"
                                        : "border-transparent bg-card/45 hover:bg-card/75"
                                    }`}
                                  >
                                    <Checkbox
                                      checked={checked}
                                      onCheckedChange={() => toggleScope(sc.value)}
                                      className="mt-0.5 shrink-0"
                                    />
                                    <div className="min-w-0 flex-1">
                                      <div className="flex items-center gap-1.5">
                                        <span className="font-medium text-foreground">
                                          {t(
                                            sc.kind === "read"
                                              ? "settings.scopeReadBadge"
                                              : "settings.scopeWriteBadge",
                                          )}
                                        </span>
                                        <code className="truncate font-mono text-[10.5px] text-muted-foreground">
                                          {sc.value}
                                        </code>
                                      </div>
                                      <p className="mt-0.5 text-[11px] leading-4 text-muted-foreground">
                                        {sc.desc}
                                      </p>
                                    </div>
                                  </label>
                                );
                              })}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <Field {...form.group("expiry")} className="gap-1.5">
              <FieldLabel htmlFor="mcp-key-expiry" className="text-xs">{t("settings.mcpExpiryLabel")}</FieldLabel>
              <Input
                inputMode="numeric"
                id="mcp-key-expiry"
                value={newKeyExpiry}
                onChange={(e) => setNewKeyExpiry(e.target.value)}
                placeholder={t("settings.mcpExpiryPlaceholder")}
                className="h-9.5 rounded-xl bg-secondary"
                {...form.field("expiry")}
              />
              <FieldError {...form.error("expiry")} />
            </Field>
        </ResponsiveModalBody>
        <ResponsiveModalFooter>
          <Button variant="outline" className="rounded-xl" onClick={() => setKeyDialogOpen(false)}>
            {t("common.cancel")}
          </Button>
          <Button
            className="rounded-xl"
            onClick={() => void handleCreateKey()}
          >
            {t("settings.mcpCreateSubmit")}
          </Button>
        </ResponsiveModalFooter>
      </ResponsiveModal>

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
