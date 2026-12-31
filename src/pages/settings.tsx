import { Link, Navigate, Outlet, useMatch } from "react-router";
import { useTranslation } from "react-i18next";
import { motion } from "motion/react";
import {
  CircleUserRound,
  type LucideIcon,
  ChevronRight,
  Files,
  KeyRound,
  Palette,
  ScrollText,
  Share2,
  Shield,
  Sparkles,
  Ticket,
  Users,
  Zap,
} from "lucide-react";
import { useIsMobile } from "@/hooks/use-mobile";
import { useAuth } from "@/context/auth-context";
import { SPRING_SNAPPY } from "@/lib/motion";
import { SidebarExpandLogoButton, SidebarPortal } from "@/components/layout/app-shell";
import { MobileBackButton } from "@/components/layout/mobile-back-button";
import { CatAvatar } from "@/components/ui/cat-avatar";

type SettingsSection =
  | "profile"
  | "account"
  | "appearance"
  | "ai"
  | "automation"
  | "mcp"
  | "files"
  | "shares"
  | "audit"
  | "users"
  | "invite-codes";

interface SettingsGroup {
  title: string;
  sections: Array<{ id: SettingsSection; label: string; icon: LucideIcon }>;
}

export default function SettingsPage() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const section = useMatch("/settings/:section/*")?.params.section;
  const editingProfile = useMatch("/settings/profile/edit");
  const isMobile = useIsMobile();
  const groups: SettingsGroup[] = [
    {
      title: t("settings.groupAccount"),
      sections: [
        { id: "profile", label: t("settings.tabProfile"), icon: CircleUserRound },
        { id: "account", label: t("settings.tabAccount"), icon: Shield },
        { id: "appearance", label: t("settings.tabAppearance"), icon: Palette },
      ],
    },
    {
      title: t("settings.groupAi"),
      sections: [
        { id: "ai", label: t("settings.tabAi"), icon: Sparkles },
        { id: "automation", label: t("settings.tabAutomation"), icon: Zap },
        { id: "mcp", label: t("settings.tabMcp"), icon: KeyRound },
      ],
    },
    {
      title: t("settings.groupData"),
      sections: [
        { id: "files", label: t("files.title"), icon: Files },
        { id: "shares", label: t("settings.tabShares"), icon: Share2 },
        { id: "audit", label: t("settings.tabAudit"), icon: ScrollText },
      ],
    },
    ...(user?.is_superadmin
      ? [
          {
            title: t("settings.groupPlatform"),
            sections: [
              { id: "users" as const, label: t("settings.tabUsers"), icon: Users },
              { id: "invite-codes" as const, label: t("invites.title"), icon: Ticket },
            ],
          },
        ]
      : []),
  ];

  const selected = groups.flatMap((group) => group.sections).find(({ id }) => id === section);

  if (section && !selected) return <Navigate to="/settings" replace />;

  if (!selected) {
    if (!isMobile) return <Navigate to="/settings/profile" replace />;
    return (
      <div className="flex min-h-0 flex-1 flex-col">
        <div className="relative flex h-12.5 shrink-0 items-center justify-center border-b border-border/60">
          <MobileBackButton />
          <h1 className="text-base font-semibold tracking-tight">{t("nav.settings")}</h1>
        </div>
        <nav
          aria-label={t("nav.settings")}
          className="flex-1 space-y-3 overflow-y-auto px-4 pt-3 pb-[calc(1.5rem+env(safe-area-inset-bottom))] [@media(min-height:720px)]:space-y-5 [@media(min-height:720px)]:pt-5"
        >
          {groups.map(({ title, sections }) => (
            <section key={title}>
              <h2 className="mb-2 px-2 text-xs font-medium text-muted-foreground">{title}</h2>
              <div className="divide-y divide-border/60 overflow-hidden rounded-2xl border border-border/60 bg-card/80">
                {sections.map(({ id, label, icon: Icon }) => (
                  <Link
                    key={id}
                    to={`/settings/${id}`}
                    state={{ from: "/settings" }}
                    className="flex min-h-12 items-center gap-3 px-4 py-2 transition-colors focus-visible:bg-accent active:bg-accent [@media(min-height:720px)]:py-3"
                  >
                    {id === "profile" ? (
                      <>
                        <CatAvatar preset={user?.avatar} className="size-11" />
                        <span className="min-w-0 flex-1">
                          <span className="block text-[15px] font-semibold">{label}</span>
                          <span className="block truncate text-xs text-muted-foreground">
                            {user?.nickname || user?.username}
                          </span>
                        </span>
                      </>
                    ) : (
                      <>
                        <span className="grid size-8 shrink-0 place-items-center rounded-[10px] bg-primary/10 text-primary">
                          <Icon className="size-4.5" />
                        </span>
                        <span className="flex-1 text-[15px] font-medium">{label}</span>
                      </>
                    )}
                    <ChevronRight className="size-4.5 shrink-0 text-muted-foreground/65" />
                  </Link>
                ))}
              </div>
            </section>
          ))}
        </nav>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col overflow-hidden bg-transparent">
      {/* Desktop Unified Sidebar Navigation */}
      <SidebarPortal>
        <motion.div layoutScroll className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto pr-0.5">
          {groups.map(({ title, sections }) => (
            <div key={title} className="space-y-0.5">
              <div className="px-2.5 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground/75">
                {title}
              </div>
              {sections.map(({ id, label, icon: Icon }) => {
                const active = selected.id === id;
                return (
                  <Link
                    key={id}
                    aria-current={active ? "page" : undefined}
                    to={`/settings/${id}`}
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
                  </Link>
                );
              })}
            </div>
          ))}
        </motion.div>
      </SidebarPortal>

      <div className="relative flex h-12.5 shrink-0 items-center justify-center gap-2 border-b border-border/60 px-4 md:justify-start md:px-5">
        <SidebarExpandLogoButton />
        <MobileBackButton fallback="/settings" />
        <h1 className="text-base font-semibold tracking-tight md:text-sm md:font-bold">
          {editingProfile ? t("settings.editProfile") : selected.label}
        </h1>
      </div>

      {/* Content Area */}
      <div className="flex-1 overflow-y-auto px-4 pt-5 pb-[calc(1.5rem+env(safe-area-inset-bottom))] sm:px-8 sm:pt-7 md:pb-7">
        <div className={`mx-auto ${selected.id === "users" ? "max-w-5xl" : "max-w-3xl"}`}>
          <Outlet />
        </div>
      </div>
    </div>
  );
}
