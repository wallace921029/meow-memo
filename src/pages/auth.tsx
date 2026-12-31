import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import { motion } from "motion/react";
import {
  AlertCircle,
  Brain,
  Check,
  Crown,
  FileText,
  Globe,
  Monitor,
  Moon,
  Plug,
  Sun,
} from "lucide-react";
import { useAuth } from "@/context/auth-context";
import { useLanguage } from "@/context/language-context";
import { useTheme, type ThemePreference } from "@/context/theme-context";
import type { LanguagePreference } from "@/i18n";
import { api, getApiError } from "@/lib/api";
import { SPRING_BOUNCY, SPRING_GENTLE, SPRING_SNAPPY } from "@/lib/motion";
import type { RegistrationStatus } from "@/types/api";
import { LiquidAurora } from "@/components/ui/liquid-aurora";
import { MeowLogo } from "@/components/ui/meow-logo";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

export default function AuthPage() {
  const { t } = useTranslation();
  const { user, login, register } = useAuth();
  const { theme, setTheme } = useTheme();
  const { language, setLanguage } = useLanguage();
  const navigate = useNavigate();
  const { state } = useLocation();
  const destination = ["/notes/new", "/todos/new", "/tasks"].includes(state?.from)
    ? state.from : "/notes";

  const [tab, setTab] = useState<string>("login");
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [email, setEmail] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [registration, setRegistration] = useState<RegistrationStatus | null>(null);
  const [unreachable, setUnreachable] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const requiresInviteCode = registration?.requires_invite_code === true;
  const isFirstUser = registration?.has_users === false;
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadRegistration = useCallback(
    () =>
      api
        .get<RegistrationStatus>("/auth/registration-status")
        .then((res) => {
          setRegistration(res.data);
          setUnreachable(false);
        })
        // A proxy in front of a stopped backend answers with a 5xx, so any failure counts.
        .catch(() => setUnreachable(true)),
    [],
  );

  useEffect(() => {
    void loadRegistration();
  }, [loadRegistration]);

  const handleRetry = async () => {
    setError(null);
    setRetrying(true);
    await loadRegistration();
    setRetrying(false);
  };

  if (user) {
    return <Navigate to={destination} replace />;
  }

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(identifier, password);
      navigate(destination, { replace: true });
    } catch (err) {
      setError(getApiError(err, t("auth.loginFailed")));
      // Tells a stopped server apart from a rejected sign-in.
      void loadRegistration();
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegister = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await register(email, regPassword, requiresInviteCode ? inviteCode : undefined);
      navigate(destination, { replace: true });
    } catch (err) {
      setError(getApiError(err, t("auth.registerFailed")));
      // Registration may have been opened or closed since this page was loaded.
      void loadRegistration();
    } finally {
      setSubmitting(false);
    }
  };

  const languageOptions: Array<{ value: LanguagePreference; label: string }> = [
    { value: "system", label: t("language.system") },
    { value: "zh-CN", label: t("language.zhCN") },
    { value: "en", label: t("language.en") },
  ];

  return (
    <div className="relative flex min-h-[100dvh] flex-col items-center justify-center bg-transparent px-4 py-10">
      <LiquidAurora />
      {/* Top-right Language & 3-Mode Theme Switcher */}
      <div className="fixed top-4 right-4 z-20 flex items-center gap-2">
        <DropdownMenu>
          <SimpleTooltip content={t("language.switchTooltip")} side="bottom">
            <DropdownMenuTrigger className="glass-pill flex h-9.5 items-center gap-1.5 rounded-xl px-2.5 text-xs font-medium text-muted-foreground outline-none transition-colors hover:text-foreground">
              <Globe className="size-3.5" />
              <span className="hidden sm:inline">
                {language === "system"
                  ? t("language.system")
                  : language === "zh-CN"
                    ? t("language.zhCN")
                    : t("language.en")}
              </span>
            </DropdownMenuTrigger>
          </SimpleTooltip>
          <DropdownMenuContent align="end" className="w-36">
            {languageOptions.map(({ value, label }) => (
              <DropdownMenuItem key={value} onClick={() => setLanguage(value)}>
                <span className="flex-1">{label}</span>
                {language === value && <Check className="size-3.5 text-primary" />}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>

        <div className="glass-pill flex items-center gap-0.5 rounded-xl p-1">
          {(
            [
              { value: "system", label: t("theme.system"), icon: Monitor },
              { value: "light", label: t("theme.light"), icon: Sun },
              { value: "dark", label: t("theme.dark"), icon: Moon },
            ] as Array<{ value: ThemePreference; label: string; icon: typeof Monitor }>
          ).map(({ value, label, icon: Icon }) => (
            <SimpleTooltip key={value} content={label} side="bottom">
              <button
                type="button"
                onClick={() => setTheme(value)}
                className={`relative flex size-7.5 items-center justify-center rounded-lg transition-colors ${
                  theme === value
                    ? "text-primary-foreground"
                    : "text-muted-foreground hover:bg-foreground/[0.05] hover:text-foreground"
                }`}
              >
                {theme === value && (
                  <motion.span
                    layoutId="auth-theme-pill"
                    transition={SPRING_SNAPPY}
                    className="btn-liquid-primary absolute inset-0 rounded-lg"
                  />
                )}
                <Icon className="relative z-10 size-3.5" />
              </button>
            </SimpleTooltip>
          ))}
        </div>
      </div>

      {/* Centered Serene Liquid Glass Floating Card */}
      <motion.div
        initial={{ opacity: 0, y: 26, scale: 0.95 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={SPRING_GENTLE}
        className="glass-sheet relative z-10 w-full max-w-[396px] rounded-[26px] p-7 sm:p-8"
      >
        <div className="mb-6 flex flex-col items-center text-center">
          <motion.div
            initial={{ scale: 0.82, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            whileHover={{ scale: 1.07, rotate: -3 }}
            transition={SPRING_BOUNCY}
          >
            <MeowLogo size={52} />
          </motion.div>
          <h1 className="mt-3.5 text-xl font-bold tracking-tight">{t("auth.welcomeTitle")}</h1>
          <p className="mt-1 text-xs text-muted-foreground">{t("auth.welcomeSubtitle")}</p>
        </div>

        <Tabs
          value={tab}
          onValueChange={(v) => {
            setTab(String(v));
            setError(null);
          }}
        >
          <TabsList className="mb-5 h-9.5 w-full rounded-[12px] bg-secondary p-1">
            <TabsTrigger value="login" className="rounded-[9px] text-xs">
              {t("auth.loginTab")}
            </TabsTrigger>
            <TabsTrigger value="register" className="rounded-[9px] text-xs">
              {t("auth.registerTab")}
            </TabsTrigger>
          </TabsList>

          {unreachable && (
            <Alert variant="destructive" className="mb-4 rounded-xl border-destructive/25 bg-destructive/8">
              <AlertCircle className="size-4" />
              <AlertDescription className="text-xs">
                <p>{t("auth.serverUnreachable")}</p>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="mt-2"
                  disabled={retrying}
                  onClick={() => void handleRetry()}
                >
                  {retrying ? t("auth.serverRetrying") : t("auth.serverRetry")}
                </Button>
              </AlertDescription>
            </Alert>
          )}

          {error && !unreachable && (
            <Alert variant="destructive" className="mb-4 rounded-xl border-destructive/25 bg-destructive/8">
              <AlertCircle className="size-4" />
              <AlertDescription className="text-xs">{error}</AlertDescription>
            </Alert>
          )}

          <TabsContent value="login">
            <form onSubmit={handleLogin} className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="login-ident" className="text-xs font-medium">
                  {t("auth.emailLabel")}
                </Label>
                <Input
                  id="login-ident"
                  type="email"
                  required
                  placeholder="you@example.com"
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  className="h-10 rounded-xl bg-secondary"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="login-pass" className="text-xs font-medium">
                  {t("auth.passwordLabel")}
                </Label>
                <Input
                  id="login-pass"
                  type="password"
                  required
                  placeholder={t("auth.passwordPlaceholder")}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="h-10 rounded-xl bg-secondary"
                />
              </div>
              <Button
                type="submit"
                className="mt-1 h-10 w-full rounded-xl text-sm font-medium"
                disabled={submitting}
              >
                {submitting ? t("auth.loginSubmitting") : t("auth.loginSubmit")}
              </Button>
            </form>
          </TabsContent>

          <TabsContent value="register">
            <form onSubmit={handleRegister} className="space-y-4">
              {isFirstUser && (
                <Alert className="rounded-xl border-emerald-500/20 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300">
                  <Crown className="size-4" />
                  <AlertDescription className="text-xs text-emerald-700 dark:text-emerald-300">
                    {t("auth.firstInitNoticePrefix")}
                    <strong>{t("common.superadmin")}</strong>
                    {t("auth.firstInitNoticeSuffix")}
                  </AlertDescription>
                </Alert>
              )}

              <div className="space-y-1.5">
                <Label htmlFor="reg-email" className="text-xs font-medium">
                  {t("auth.emailLabel")}
                </Label>
                <Input
                  id="reg-email"
                  type="email"
                  required
                  placeholder="you@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="h-10 rounded-xl bg-secondary"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="reg-pass" className="text-xs font-medium">
                  {t("auth.passwordMinLabel")}
                </Label>
                <Input
                  id="reg-pass"
                  type="password"
                  required
                  minLength={6}
                  placeholder={t("auth.passwordSetPlaceholder")}
                  value={regPassword}
                  onChange={(e) => setRegPassword(e.target.value)}
                  className="h-10 rounded-xl bg-secondary"
                />
              </div>

              {requiresInviteCode && (
                <div className="space-y-1.5">
                  <Label htmlFor="reg-invite" className="text-xs font-medium">
                    {t("auth.inviteCodeLabel")}
                  </Label>
                  <Input
                    id="reg-invite"
                    required
                    placeholder="MEOW-XXXX-XXXX"
                    value={inviteCode}
                    onChange={(e) => setInviteCode(e.target.value.toUpperCase())}
                    className="h-10 rounded-xl bg-secondary font-mono tracking-wider uppercase"
                  />
                </div>
              )}

              <Button
                type="submit"
                className="mt-1 h-10 w-full rounded-xl text-sm font-medium"
                disabled={submitting || registration === null}
              >
                {submitting
                  ? t("auth.registerSubmitting")
                  : isFirstUser
                    ? t("auth.registerSuperadminSubmit")
                    : t("auth.registerSubmit")}
              </Button>
            </form>
          </TabsContent>
        </Tabs>
      </motion.div>

      {/* Subtle Minimal Feature Strip */}
      <motion.div
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ ...SPRING_GENTLE, delay: 0.08 }}
        className="relative z-10 mt-6 flex flex-wrap items-center justify-center gap-x-5 gap-y-2 text-[11.5px] text-muted-foreground"
      >
        <span className="inline-flex items-center gap-1.5">
          <FileText className="size-3.5 text-primary" />
          {t("auth.featureNotes")}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <Brain className="size-3.5 text-primary" />
          {t("auth.featureMemories")}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <Plug className="size-3.5 text-primary" />
          {t("auth.featureMcp")}
        </span>
      </motion.div>
    </div>
  );
}
