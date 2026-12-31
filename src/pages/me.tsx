import { InstallApp } from "@/components/settings/install-app";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import { ArchiveRestore, ChevronRight, LogOut, Settings, SlidersHorizontal, Users } from "lucide-react";
import { useAuth } from "@/context/auth-context";
import { api } from "@/lib/api";
import { ALL_DOCK_MODULES } from "@/lib/mobile-dock";
import type { FriendSummary } from "@/types/api";
import { MobileProfileCard } from "@/components/settings/profile-card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";

export default function MePage() {
  const { t } = useTranslation();
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [confirmLogout, setConfirmLogout] = useState(false);
  const [pendingFriendsCount, setPendingFriendsCount] = useState(0);

  useEffect(() => {
    let cancelled = false;
    api
      .get<FriendSummary>("/friends/summary")
      .then((res) => {
        if (!cancelled) setPendingFriendsCount(res.data.pending_incoming_count);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const links = [
    { to: "/friends", label: t("nav.friends"), icon: Users, badge: pendingFriendsCount },
    { to: "/trash", label: t("nav.trash"), icon: ArchiveRestore, badge: 0 },
    { to: "/settings", label: t("nav.settings"), icon: Settings, badge: 0 },
  ];

  return (
    <div className="flex-1 overflow-y-auto px-4 pt-4 pb-[calc(6rem+env(safe-area-inset-bottom))]">
      <div className="mx-auto max-w-xl space-y-5">
        <h1 className="px-1 text-2xl font-bold tracking-tight">{t("nav.me")}</h1>

        {user && <MobileProfileCard user={user} />}

        <section className="rounded-2xl border border-border/60 bg-card/80 p-3.5">
          <div className="mb-2.5 flex items-center justify-between px-0.5">
            <h2 className="text-xs font-semibold text-muted-foreground">
              {t("wiki.meModulesTitle")}
            </h2>
            <Link
              to="/settings/appearance"
              state={{ from: "/me" }}
              className="inline-flex items-center gap-1 rounded-lg px-2 py-0.5 text-[11px] font-medium text-primary transition-colors hover:bg-primary/10"
            >
              <SlidersHorizontal className="size-3" />
              {t("wiki.dockSectionTitle")}
            </Link>
          </div>
          <div className="grid grid-cols-3 gap-2">
            {ALL_DOCK_MODULES.map(({ id, to, labelKey, icon: Icon }) => (
              <Link
                key={id}
                to={to}
                className="flex flex-col items-center justify-center gap-1.5 rounded-xl border border-border/50 bg-background/60 px-2 py-3 text-center transition-colors active:bg-accent"
              >
                <span className="grid size-9 place-items-center rounded-xl bg-primary/10 text-primary">
                  <Icon className="size-4.5" />
                </span>
                <span className="text-xs font-medium">{t(labelKey)}</span>
              </Link>
            ))}
          </div>
        </section>

        <InstallApp />
        <nav className="divide-y divide-border/60 overflow-hidden rounded-2xl border border-border/60 bg-card/80">
          {links.map(({ to, label, icon: Icon, badge }) => (
            <Link
              key={to}
              to={to}
              state={{ from: "/me" }}
              className="flex items-center gap-3 px-4 py-3 transition-colors focus-visible:bg-accent active:bg-accent"
            >
              <span className="grid size-8 place-items-center rounded-[10px] bg-primary/10 text-primary">
                <Icon className="size-4.5" />
              </span>
              <span className="flex-1 text-[15px] font-medium">{label}</span>
              {badge > 0 && (
                <span className="rounded-full bg-destructive px-2 py-0.5 font-mono text-xs font-semibold text-white">
                  {badge > 99 ? "99+" : badge}
                </span>
              )}
              <ChevronRight className="size-4.5 text-muted-foreground/65" />
            </Link>
          ))}
        </nav>

        <button
          type="button"
          className="flex h-12 w-full items-center justify-center gap-2 rounded-2xl border border-border/60 bg-card/80 text-sm font-medium text-destructive active:bg-destructive/10"
          onClick={() => setConfirmLogout(true)}
        >
          <LogOut className="size-4" />
          {t("shell.logout")}
        </button>
      </div>
      <ConfirmDialog
        open={confirmLogout}
        onOpenChange={setConfirmLogout}
        title={t("shell.logout")}
        description={t("shell.logoutConfirm", { email: user?.email })}
        confirmLabel={t("shell.logout")}
        destructive
        onConfirm={() => {
          logout();
          void navigate("/auth", { replace: true });
        }}
      />
    </div>
  );
}
