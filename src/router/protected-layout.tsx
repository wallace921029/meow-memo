import { Navigate, useLocation } from "react-router";
import { useTranslation } from "react-i18next";
import { useAuth } from "@/context/auth-context";
import { AppShell } from "@/components/layout/app-shell";
import { MeowLogo } from "@/components/ui/meow-logo";

export function ProtectedLayout() {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="flex h-[100dvh] flex-col items-center justify-center gap-3 bg-background text-sm text-muted-foreground">
        <MeowLogo size={40} className="animate-pulse" />
        <span className="text-xs">{t("common.openingApp")}</span>
      </div>
    );
  }
  if (!user) {
    return <Navigate to="/auth" replace state={{ from: pathname }} />;
  }
  return <AppShell />;
}
