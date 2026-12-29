import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import { ArchiveRestore, ChevronRight, LogOut, Settings } from "lucide-react";
import { useAuth } from "@/context/auth-context";
import { ProfileCard } from "@/components/settings/profile-card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";

export default function MePage() {
  const { t } = useTranslation();
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [confirmLogout, setConfirmLogout] = useState(false);

  const links = [
    { to: "/trash", label: t("nav.trash"), icon: ArchiveRestore },
    { to: "/settings", label: t("nav.settings"), icon: Settings },
  ];

  return (
    <div className="flex-1 overflow-y-auto px-4 pt-4 pb-[calc(6rem+env(safe-area-inset-bottom))]">
      <div className="mx-auto max-w-xl space-y-5">
        <h1 className="px-1 text-2xl font-bold tracking-tight">{t("nav.me")}</h1>

        {user && <ProfileCard user={user} mobile />}

        <nav className="divide-y divide-border/60 overflow-hidden rounded-2xl border border-border/60 bg-card/80">
          {links.map(({ to, label, icon: Icon }) => (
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
