import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { AnimatePresence, motion } from "motion/react";
import {
  AlertCircle,
  Bot,
  Check,
  CheckCircle2,
  ChevronDown,
  Copy,
  Crown,
  Globe,
  KeyRound,
  Monitor,
  Moon,
  Palette,
  Plus,
  RefreshCw,
  Shield,
  Sparkles,
  Sun,
  Trash2,
  User as UserIcon,
} from "lucide-react";
import { useAuth } from "@/context/auth-context";
import { useLanguage } from "@/context/language-context";
import { useTheme } from "@/context/theme-context";
import type { LanguagePreference } from "@/i18n";
import { api, getApiError } from "@/lib/api";
import { SPRING_GENTLE, SPRING_SNAPPY } from "@/lib/motion";
import type {
  AuditLog,
  EmbeddingConfig,
  EmbeddingTestResponse,
  InviteCodeInfo,
  McpApiKey,
  McpApiKeyCreated,
  McpScope,
  ReindexResponse,
} from "@/types/api";
import { SidebarExpandLogoButton, SidebarPortal } from "@/components/layout/app-shell";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { toast } from "@/components/ui/toast";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

type SettingsSection = "appearance" | "embedding" | "mcp" | "audit" | "account" | "admin";

export default function SettingsPage() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const { theme, setTheme } = useTheme();
  const { language, setLanguage } = useLanguage();
  const [activeTab, setActiveTab] = useState<SettingsSection>("appearance");

  const allScopes: Array<{ value: McpScope; label: string; desc: string }> = [
    { value: "notes:read", label: "notes:read", desc: t("settings.scopeNotesRead") },
    { value: "notes:write", label: "notes:write", desc: t("settings.scopeNotesWrite") },
    { value: "memories:read", label: "memories:read", desc: t("settings.scopeMemoriesRead") },
    { value: "memories:write", label: "memories:write", desc: t("settings.scopeMemoriesWrite") },
  ];

  // Embedding config
  const [embConfig, setEmbConfig] = useState<EmbeddingConfig | null>(null);
  const [baseUrl, setBaseUrl] = useState("https://openrouter.ai/api/v1");
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [model, setModel] = useState("openai/text-embedding-3-small");
  const [dimensions, setDimensions] = useState("");
  const [isEnabled, setIsEnabled] = useState(false);
  const [savingEmb, setSavingEmb] = useState(false);
  const [testingEmb, setTestingEmb] = useState(false);
  const [reindexing, setReindexing] = useState(false);
  const [embStatus, setEmbStatus] = useState<{ ok: boolean; text: string } | null>(null);

  // MCP keys
  const [mcpKeys, setMcpKeys] = useState<McpApiKey[]>([]);
  const [keyDialogOpen, setKeyDialogOpen] = useState(false);
  const [newKeyName, setNewKeyName] = useState("");
  const [newKeyScopes, setNewKeyScopes] = useState<McpScope[]>([
    "notes:read",
    "notes:write",
    "memories:read",
    "memories:write",
  ]);
  const [newKeyExpiry, setNewKeyExpiry] = useState("");
  const [expandedKeyIds, setExpandedKeyIds] = useState<Set<string>>(() => new Set());
  const [copiedId, setCopiedId] = useState<string | null>(null);

  // Audit logs
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [auditFilter, setAuditFilter] = useState<"all" | "mcp" | "user">("all");

  // Password
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [pwMsg, setPwMsg] = useState<{ ok: boolean; text: string } | null>(null);

  // Superadmin invite code
  const [inviteInfo, setInviteInfo] = useState<InviteCodeInfo | null>(null);
  const [refreshingInvite, setRefreshingInvite] = useState(false);
  const [inviteMsg, setInviteMsg] = useState<string | null>(null);
  const [deleteKeyTarget, setDeleteKeyTarget] = useState<McpApiKey | null>(null);
  const [refreshInviteConfirmOpen, setRefreshInviteConfirmOpen] = useState(false);

  const mcpEndpointUrl = `${window.location.origin}/mcp`;

  const loadEmbedding = useCallback(async () => {
    const res = await api.get<EmbeddingConfig>("/settings/embedding");
    setEmbConfig(res.data);
    setBaseUrl(res.data.base_url);
    setModel(res.data.model);
    setDimensions(res.data.dimensions ? String(res.data.dimensions) : "");
    setIsEnabled(res.data.is_enabled);
    setApiKeyInput("");
  }, []);

  const loadKeys = useCallback(async () => {
    const res = await api.get<McpApiKey[]>("/mcp-keys");
    setMcpKeys(res.data);
  }, []);

  const loadAudits = useCallback(async () => {
    const params: Record<string, string | number> = { limit: 100 };
    if (auditFilter !== "all") params.actor_type = auditFilter;
    const res = await api.get<AuditLog[]>("/audit-logs", { params });
    setAuditLogs(res.data);
  }, [auditFilter]);

  const loadInviteCode = useCallback(async () => {
    if (!user?.is_superadmin) return;
    const res = await api.get<InviteCodeInfo>("/admin/invite-code");
    setInviteInfo(res.data);
  }, [user?.is_superadmin]);

  useEffect(() => {
    void loadEmbedding();
    void loadKeys();
    void loadInviteCode();
  }, [loadEmbedding, loadKeys, loadInviteCode]);

  useEffect(() => {
    void loadAudits();
  }, [loadAudits]);

  const handleSaveEmbedding = async () => {
    setSavingEmb(true);
    setEmbStatus(null);
    try {
      const payload: Record<string, unknown> = {
        base_url: baseUrl.trim(),
        model: model.trim(),
        dimensions: dimensions.trim() ? Number(dimensions) : null,
        is_enabled: isEnabled,
      };
      if (apiKeyInput.trim()) {
        payload.api_key = apiKeyInput.trim();
      }
      const res = await api.put<EmbeddingConfig>("/settings/embedding", payload);
      setEmbConfig(res.data);
      setApiKeyInput("");
      setEmbStatus({
        ok: true,
        text: res.data.is_enabled ? t("settings.embSavedEnabled") : t("settings.embSavedDisabled"),
      });
    } catch (err) {
      setEmbStatus({ ok: false, text: getApiError(err, t("settings.embSaveFailed")) });
    } finally {
      setSavingEmb(false);
    }
  };

  const handleClearEmbeddingKey = async () => {
    try {
      const res = await api.put<EmbeddingConfig>("/settings/embedding", {
        base_url: baseUrl.trim(),
        api_key: "",
        model: model.trim(),
        dimensions: dimensions.trim() ? Number(dimensions) : null,
        is_enabled: false,
      });
      setEmbConfig(res.data);
      setIsEnabled(false);
      setEmbStatus({ ok: true, text: t("settings.embCleared") });
    } catch (err) {
      setEmbStatus({ ok: false, text: getApiError(err, t("settings.embClearFailed")) });
    }
  };

  const handleTestEmbedding = async () => {
    setTestingEmb(true);
    setEmbStatus(null);
    try {
      const res = await api.post<EmbeddingTestResponse>("/settings/embedding/test", {
        base_url: baseUrl.trim(),
        api_key: apiKeyInput.trim() || null,
        model: model.trim(),
        dimensions: dimensions.trim() ? Number(dimensions) : null,
        is_enabled: isEnabled,
      });
      setEmbStatus({
        ok: res.data.ok,
        text: res.data.latency_ms
          ? t("settings.embTestLatency", { message: res.data.message, ms: res.data.latency_ms })
          : res.data.message,
      });
    } catch (err) {
      setEmbStatus({ ok: false, text: getApiError(err, t("settings.embTestFailed")) });
    } finally {
      setTestingEmb(false);
    }
  };

  const handleReindex = async () => {
    setReindexing(true);
    setEmbStatus(null);
    try {
      const res = await api.post<ReindexResponse>("/settings/embedding/reindex");
      setEmbStatus({ ok: res.data.ok, text: res.data.message });
      await loadEmbedding();
    } catch (err) {
      setEmbStatus({ ok: false, text: getApiError(err, t("settings.embReindexFailed")) });
    } finally {
      setReindexing(false);
    }
  };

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
      await Promise.all([loadKeys(), loadAudits()]);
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
      await Promise.all([loadKeys(), loadAudits()]);
    } catch (err) {
      toast.add({ title: getApiError(err, t("settings.mcpDeleteFailed")), type: "error" });
    }
  };

  const copyText = async (id: string, text: string) => {
    await navigator.clipboard.writeText(text);
    setCopiedId(id);
    toast.add({ title: t("common.copiedToClipboard"), type: "success" });
    setTimeout(() => setCopiedId(null), 1800);
  };

  const handleRefreshInviteCode = async () => {
    setRefreshingInvite(true);
    setInviteMsg(null);
    try {
      const res = await api.post<InviteCodeInfo>("/admin/invite-code/refresh");
      setInviteInfo(res.data);
      setInviteMsg(t("settings.adminRefreshedMsg"));
      toast.add({ title: t("settings.adminRefreshedToast"), type: "success" });
      await loadAudits();
    } catch (err) {
      const msg = getApiError(err, t("settings.adminRefreshFailed"));
      setInviteMsg(msg);
      toast.add({ title: msg, type: "error" });
    } finally {
      setRefreshingInvite(false);
    }
  };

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

  const sections = [
    { id: "appearance" as const, label: t("settings.tabAppearance"), icon: Palette },
    { id: "embedding" as const, label: t("settings.tabEmbedding"), icon: Sparkles },
    { id: "mcp" as const, label: t("settings.tabMcp"), icon: KeyRound },
    { id: "audit" as const, label: t("settings.tabAudit"), icon: Bot },
    { id: "account" as const, label: t("settings.tabAccount"), icon: Shield },
    ...(user?.is_superadmin
      ? [{ id: "admin" as const, label: t("settings.tabAdmin"), icon: Crown }]
      : []),
  ];

  const activeSectionMeta = sections.find((s) => s.id === activeTab) ?? sections[0];

  const languageCards: Array<{
    value: LanguagePreference;
    title: string;
    desc: string;
    badge: string;
  }> = [
    {
      value: "system",
      title: t("language.system"),
      desc: t("language.systemDesc"),
      badge: "Auto",
    },
    {
      value: "zh-CN",
      title: t("language.zhCN"),
      desc: t("language.zhCNDesc"),
      badge: "中",
    },
    {
      value: "en",
      title: t("language.en"),
      desc: t("language.enDesc"),
      badge: "EN",
    },
  ];

  return (
    <div className="flex h-full flex-col overflow-hidden bg-transparent">
      {/* Desktop Unified Sidebar Navigation */}
      <SidebarPortal>
        <motion.div layoutScroll className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto pr-0.5">
          <div className="space-y-0.5">
            <div className="px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
              {t("settings.sidebarTitle")}
            </div>
            {sections.map(({ id, label, icon: Icon }) => {
              const active = activeTab === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => setActiveTab(id)}
                  className={`relative flex h-8.5 w-full items-center gap-2.5 rounded-[11px] border border-transparent px-2.5 text-[13px] transition-colors ${
                    active
                      ? "font-semibold text-foreground"
                      : "text-muted-foreground hover:bg-foreground/[0.045] hover:text-foreground"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="settings-nav-pill"
                      transition={SPRING_SNAPPY}
                      className="glass-active-row pointer-events-none absolute inset-0 rounded-[11px]"
                    />
                  )}
                  <Icon className={`relative z-10 size-3.5 ${active ? "text-primary" : ""}`} />
                  <span className="relative z-10">{label}</span>
                </button>
              );
            })}
          </div>
        </motion.div>
      </SidebarPortal>

      {/* Main Sheet Header */}
      <div className="flex h-12.5 shrink-0 items-center justify-between gap-2 border-b border-border/60 px-4 sm:px-5">
        <div className="flex items-center gap-2">
          <SidebarExpandLogoButton />
          <h1 className="text-sm font-bold tracking-tight">{activeSectionMeta.label}</h1>
        </div>
      </div>

      {/* Mobile Horizontal Tabs */}
      <div className="no-scrollbar flex shrink-0 items-center gap-1.5 overflow-x-auto border-b border-border/60 bg-secondary/50 px-3.5 py-2 md:hidden">
        {sections.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            onClick={() => setActiveTab(id)}
            className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium whitespace-nowrap transition-colors ${
              activeTab === id
                ? "bg-primary text-primary-foreground"
                : "bg-card text-muted-foreground"
            }`}
          >
            <Icon className="size-3" />
            {label}
          </button>
        ))}
      </div>

      {/* Content Area */}
      <div className="flex-1 overflow-y-auto px-4 py-5 pb-24 sm:px-8 sm:py-7 md:pb-7">
        <div className="mx-auto max-w-3xl">
          <AnimatePresence mode="wait">
          <motion.div
            key={activeTab}
            initial={{ opacity: 0, y: 14, scale: 0.99 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -10, scale: 0.99 }}
            transition={SPRING_GENTLE}
          >
          {/* Section: Appearance & Language */}
          {activeTab === "appearance" && (
            <div className="space-y-8">
              <div className="space-y-5">
                <div>
                  <h2 className="text-base font-semibold">{t("theme.sectionTitle")}</h2>
                  <p className="mt-1 text-xs text-muted-foreground">{t("theme.sectionDesc")}</p>
                </div>

                <div className="grid gap-4 sm:grid-cols-3">
                  <motion.button
                    type="button"
                    whileHover={{ y: -2 }}
                    whileTap={{ scale: 0.985 }}
                    transition={SPRING_SNAPPY}
                    onClick={() => setTheme("system")}
                    className={`flex flex-col gap-3 rounded-2xl border p-3.5 text-left transition-colors ${
                      theme === "system"
                        ? "border-primary bg-accent/40 ring-2 ring-primary/20"
                        : "border-border bg-secondary/60 hover:border-primary/40"
                    }`}
                  >
                    <div className="flex h-22 w-full overflow-hidden rounded-xl border border-border">
                      <div className="flex w-1/2 flex-col gap-1.5 bg-[#f3f2f7] p-2">
                        <div className="h-2 w-7 rounded bg-[#6c5ce7]" />
                        <div className="flex-1 rounded-md bg-white p-1.5 shadow-2xs">
                          <div className="h-1.5 w-8 rounded bg-black/15" />
                          <div className="mt-1 h-1.5 w-full rounded bg-black/8" />
                        </div>
                      </div>
                      <div className="flex w-1/2 flex-col gap-1.5 bg-[#09090b] p-2">
                        <div className="h-2 w-7 rounded bg-[#8b7cf6]" />
                        <div className="flex-1 rounded-md bg-[#131316] p-1.5">
                          <div className="h-1.5 w-8 rounded bg-white/20" />
                          <div className="mt-1 h-1.5 w-full rounded bg-white/10" />
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center justify-between gap-1">
                      <div className="flex items-center gap-1.5 text-xs font-semibold">
                        <Monitor className="size-3.5 text-primary" />
                        {t("theme.system")}
                      </div>
                      {theme === "system" && (
                        <span className="rounded-full bg-primary px-2 py-0.5 text-[10px] font-semibold text-primary-foreground">
                          {t("common.current")}
                        </span>
                      )}
                    </div>
                  </motion.button>

                  <motion.button
                    type="button"
                    whileHover={{ y: -2 }}
                    whileTap={{ scale: 0.985 }}
                    transition={SPRING_SNAPPY}
                    onClick={() => setTheme("light")}
                    className={`flex flex-col gap-3 rounded-2xl border p-3.5 text-left transition-colors ${
                      theme === "light"
                        ? "border-primary bg-accent/40 ring-2 ring-primary/20"
                        : "border-border bg-secondary/60 hover:border-primary/40"
                    }`}
                  >
                    <div className="flex h-22 w-full gap-1.5 rounded-xl border border-black/8 bg-[#f3f2f7] p-2">
                      <div className="w-10 space-y-1.5 rounded-lg p-1">
                        <div className="h-2 w-7 rounded bg-[#6c5ce7]" />
                        <div className="h-1.5 w-8 rounded bg-black/10" />
                        <div className="h-1.5 w-6 rounded bg-black/10" />
                      </div>
                      <div className="flex-1 space-y-1.5 rounded-lg bg-white p-2 shadow-2xs">
                        <div className="h-2 w-12 rounded bg-black/15" />
                        <div className="h-1.5 w-full rounded bg-black/8" />
                        <div className="h-1.5 w-3/4 rounded bg-black/8" />
                      </div>
                    </div>
                    <div className="flex items-center justify-between gap-1">
                      <div className="flex items-center gap-1.5 text-xs font-semibold">
                        <Sun className="size-3.5 text-primary" />
                        {t("theme.lightMode")}
                      </div>
                      {theme === "light" && (
                        <span className="rounded-full bg-primary px-2 py-0.5 text-[10px] font-semibold text-primary-foreground">
                          {t("common.current")}
                        </span>
                      )}
                    </div>
                  </motion.button>

                  <motion.button
                    type="button"
                    whileHover={{ y: -2 }}
                    whileTap={{ scale: 0.985 }}
                    transition={SPRING_SNAPPY}
                    onClick={() => setTheme("dark")}
                    className={`flex flex-col gap-3 rounded-2xl border p-3.5 text-left transition-colors ${
                      theme === "dark"
                        ? "border-primary bg-accent/40 ring-2 ring-primary/20"
                        : "border-border bg-secondary/60 hover:border-primary/40"
                    }`}
                  >
                    <div className="flex h-22 w-full gap-1.5 rounded-xl border border-white/10 bg-[#09090b] p-2">
                      <div className="w-10 space-y-1.5 rounded-lg p-1">
                        <div className="h-2 w-7 rounded bg-[#8b7cf6]" />
                        <div className="h-1.5 w-8 rounded bg-white/12" />
                        <div className="h-1.5 w-6 rounded bg-white/12" />
                      </div>
                      <div className="flex-1 space-y-1.5 rounded-lg bg-[#131316] p-2">
                        <div className="h-2 w-12 rounded bg-white/20" />
                        <div className="h-1.5 w-full rounded bg-white/10" />
                        <div className="h-1.5 w-3/4 rounded bg-white/10" />
                      </div>
                    </div>
                    <div className="flex items-center justify-between gap-1">
                      <div className="flex items-center gap-1.5 text-xs font-semibold">
                        <Moon className="size-3.5 text-primary" />
                        {t("theme.darkMode")}
                      </div>
                      {theme === "dark" && (
                        <span className="rounded-full bg-primary px-2 py-0.5 text-[10px] font-semibold text-primary-foreground">
                          {t("common.current")}
                        </span>
                      )}
                    </div>
                  </motion.button>
                </div>
              </div>

              {/* Language 3-Card Selector */}
              <div className="space-y-5 border-t border-border/60 pt-6">
                <div>
                  <h2 className="text-base font-semibold">{t("language.sectionTitle")}</h2>
                  <p className="mt-1 text-xs text-muted-foreground">{t("language.sectionDesc")}</p>
                </div>

                <div className="grid gap-3.5 sm:grid-cols-3">
                  {languageCards.map((card) => {
                    const active = language === card.value;
                    return (
                      <motion.button
                        key={card.value}
                        type="button"
                        whileHover={{ y: -2 }}
                        whileTap={{ scale: 0.985 }}
                        transition={SPRING_SNAPPY}
                        onClick={() => setLanguage(card.value)}
                        className={`flex flex-col gap-2.5 rounded-2xl border p-4 text-left transition-colors ${
                          active
                            ? "border-primary bg-accent/40 ring-2 ring-primary/20"
                            : "border-border bg-secondary/60 hover:border-primary/40"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="inline-flex size-8 items-center justify-center rounded-xl bg-accent text-xs font-bold text-accent-foreground">
                            {card.value === "system" ? (
                              <Globe className="size-4 text-primary" />
                            ) : (
                              card.badge
                            )}
                          </span>
                          {active && (
                            <span className="rounded-full bg-primary px-2 py-0.5 text-[10px] font-semibold text-primary-foreground">
                              {t("common.current")}
                            </span>
                          )}
                        </div>
                        <div>
                          <div className="text-xs font-semibold">{card.title}</div>
                          <div className="mt-0.5 text-[11px] text-muted-foreground">
                            {card.desc}
                          </div>
                        </div>
                      </motion.button>
                    );
                  })}
                </div>
              </div>
            </div>
          )}

          {/* Section: Embedding */}
          {activeTab === "embedding" && (
            <div className="space-y-5">
              <div className="flex items-start justify-between gap-4 border-b border-border/60 pb-4">
                <div>
                  <h2 className="text-base font-semibold">{t("settings.embTitle")}</h2>
                  <p className="mt-1 text-xs leading-5 text-muted-foreground">
                    {t("settings.embDesc")}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-2 pt-0.5">
                  <span className="text-xs text-muted-foreground">
                    {isEnabled ? t("settings.embEnabled") : t("settings.embDisabled")}
                  </span>
                  <Switch checked={isEnabled} onCheckedChange={setIsEnabled} />
                </div>
              </div>

              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  <span className="text-muted-foreground">{t("settings.embPresets")}</span>
                  <Button
                    type="button"
                    variant="outline"
                    size="xs"
                    className="rounded-full"
                    onClick={() => {
                      setBaseUrl("https://openrouter.ai/api/v1");
                      setModel("openai/text-embedding-3-small");
                    }}
                  >
                    OpenRouter
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="xs"
                    className="rounded-full"
                    onClick={() => {
                      setBaseUrl("https://api.openai.com/v1");
                      setModel("text-embedding-3-small");
                    }}
                  >
                    OpenAI
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="xs"
                    className="rounded-full"
                    onClick={() => {
                      setBaseUrl("http://127.0.0.1:11434/v1");
                      setModel("nomic-embed-text");
                    }}
                  >
                    {t("settings.embOllamaLocal")}
                  </Button>
                </div>

                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label className="text-xs">{t("settings.embBaseUrl")}</Label>
                    <Input
                      value={baseUrl}
                      onChange={(e) => setBaseUrl(e.target.value)}
                      placeholder="https://openrouter.ai/api/v1"
                      className="h-9.5 rounded-xl bg-secondary"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-xs">{t("settings.embModel")}</Label>
                    <Input
                      value={model}
                      onChange={(e) => setModel(e.target.value)}
                      placeholder="openai/text-embedding-3-small"
                      className="h-9.5 rounded-xl bg-secondary"
                    />
                  </div>
                </div>

                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <Label className="text-xs">{t("settings.embApiKeyLabel")}</Label>
                      {embConfig?.has_api_key && (
                        <span className="truncate text-[11px] text-muted-foreground">
                          {t("settings.embApiKeyStored", { masked: embConfig.api_key_masked })}
                        </span>
                      )}
                    </div>
                    <Input
                      type="password"
                      value={apiKeyInput}
                      onChange={(e) => setApiKeyInput(e.target.value)}
                      placeholder={
                        embConfig?.has_api_key
                          ? t("settings.embApiKeyKeepPlaceholder")
                          : t("settings.embApiKeyNewPlaceholder")
                      }
                      className="h-9.5 rounded-xl bg-secondary"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-xs">{t("settings.embDimensionsLabel")}</Label>
                    <Input
                      type="number"
                      value={dimensions}
                      onChange={(e) => setDimensions(e.target.value)}
                      placeholder={t("settings.embDimensionsPlaceholder")}
                      className="h-9.5 rounded-xl bg-secondary"
                    />
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2 pt-2">
                  <Button
                    className="rounded-xl"
                    disabled={savingEmb}
                    onClick={() => void handleSaveEmbedding()}
                  >
                    {savingEmb ? t("common.saving") : t("settings.embSaveConfig")}
                  </Button>
                  <Button
                    variant="outline"
                    className="rounded-xl"
                    disabled={testingEmb}
                    onClick={() => void handleTestEmbedding()}
                  >
                    {testingEmb ? t("settings.embTesting") : t("settings.embTestConn")}
                  </Button>
                  <Button
                    variant="secondary"
                    className="rounded-xl"
                    disabled={reindexing}
                    onClick={() => void handleReindex()}
                  >
                    <RefreshCw className={`size-3.5 ${reindexing ? "animate-spin" : ""}`} />
                    {reindexing ? t("settings.embReindexing") : t("settings.embReindex")}
                  </Button>
                  {embConfig?.has_api_key && (
                    <Button
                      variant="ghost"
                      size="sm"
                      className="rounded-xl text-muted-foreground hover:text-destructive sm:ml-auto"
                      onClick={() => void handleClearEmbeddingKey()}
                    >
                      {t("settings.embClearKey")}
                    </Button>
                  )}
                </div>

                {embStatus && (
                  <Alert
                    variant={embStatus.ok ? "default" : "destructive"}
                    className={
                      embStatus.ok
                        ? "rounded-xl border-emerald-500/20 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                        : "rounded-xl border-destructive/25 bg-destructive/8"
                    }
                  >
                    {embStatus.ok ? (
                      <CheckCircle2 className="size-4" />
                    ) : (
                      <AlertCircle className="size-4" />
                    )}
                    <AlertDescription
                      className={`text-xs ${
                        embStatus.ok ? "text-emerald-700 dark:text-emerald-300" : ""
                      }`}
                    >
                      {embStatus.text}
                    </AlertDescription>
                  </Alert>
                )}

                <div className="flex flex-wrap items-center gap-4 border-t border-border/60 pt-3.5 text-xs text-muted-foreground">
                  <span>
                    {t("settings.embIndexedCount", { count: embConfig?.indexed_count ?? 0 })}
                  </span>
                  {embConfig?.last_indexed_at && (
                    <span>
                      {t("settings.embLastReindex", {
                        time: dayjs(embConfig.last_indexed_at).format("YYYY-MM-DD HH:mm"),
                      })}
                    </span>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* Section: MCP Keys */}
          {activeTab === "mcp" && (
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
          )}

          {/* Section: Audit Logs */}
          {activeTab === "audit" && (
            <div className="space-y-5">
              <div className="flex flex-col justify-between gap-3 border-b border-border/60 pb-4 sm:flex-row sm:items-center">
                <div>
                  <h2 className="text-base font-semibold">{t("settings.auditTitle")}</h2>
                  <p className="mt-1 text-xs text-muted-foreground">{t("settings.auditDesc")}</p>
                </div>
                <div className="flex self-start rounded-xl bg-secondary p-0.5 sm:self-auto">
                  {(
                    [
                      { id: "all", label: t("settings.auditAll") },
                      { id: "mcp", label: t("settings.auditAiOnly") },
                      { id: "user", label: t("settings.auditHumanOnly") },
                    ] as const
                  ).map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setAuditFilter(item.id)}
                      className={`rounded-lg px-2.5 py-1 text-xs font-medium ${
                        auditFilter === item.id
                          ? "bg-card text-foreground shadow-2xs"
                          : "text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-2">
                {auditLogs.length === 0 ? (
                  <div className="rounded-2xl border border-dashed border-border p-10 text-center text-xs text-muted-foreground">
                    {t("settings.auditEmpty")}
                  </div>
                ) : (
                  auditLogs.map((log) => (
                    <div
                      key={log.id}
                      className="flex flex-col justify-between gap-1.5 rounded-xl border border-border/70 bg-secondary/50 px-3.5 py-2.5 text-xs sm:flex-row sm:items-center sm:gap-3"
                    >
                      <div className="flex min-w-0 flex-wrap items-center gap-2">
                        {log.actor_type === "mcp" ? (
                          <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-accent px-2 py-0.5 text-[10px] font-medium text-accent-foreground">
                            <Bot className="size-2.5" />
                            {log.api_key_name || "MCP"}
                          </span>
                        ) : (
                          <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-muted px-2 py-0.5 text-[10px] text-muted-foreground">
                            <UserIcon className="size-2.5" />
                            {t("common.human")}
                          </span>
                        )}
                        <code className="shrink-0 rounded bg-muted/80 px-1.5 py-0.5 text-[10px]">
                          {log.action}
                        </code>
                        <span className="truncate text-foreground/90">{log.summary}</span>
                      </div>
                      <span className="shrink-0 text-[11px] text-muted-foreground tabular-nums">
                        {dayjs(log.created_at).format("MM-DD HH:mm:ss")}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}

          {/* Section: Account */}
          {activeTab === "account" && (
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
          )}

          {/* Section: Super Admin Invite Code */}
          {activeTab === "admin" && user?.is_superadmin && (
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
          )}
          </motion.div>
          </AnimatePresence>
        </div>
      </div>

      {/* Create Key Dialog */}
      <Dialog open={keyDialogOpen} onOpenChange={setKeyDialogOpen}>
        <DialogContent className="max-h-[90dvh] overflow-y-auto rounded-2xl sm:max-w-md">
          <DialogHeader>
            <DialogTitle>{t("settings.mcpDialogTitle")}</DialogTitle>
            <DialogDescription>{t("settings.mcpDialogDesc")}</DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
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
          </div>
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

      <ConfirmDialog
        open={refreshInviteConfirmOpen}
        onOpenChange={setRefreshInviteConfirmOpen}
        title={t("settings.adminRefreshConfirmTitle")}
        description={t("settings.adminRefreshConfirmDesc")}
        confirmLabel={t("settings.adminConfirmRefresh")}
        onConfirm={handleRefreshInviteCode}
      />
    </div>
  );
}
