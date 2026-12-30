import { Link } from "react-router";
import { useTranslation } from "react-i18next";
import { AtSign, CalendarDays, ChevronRight, Crown, Mail, Pencil } from "lucide-react";
import { cn } from "cn";
import type { User } from "@/types/api";
import { CatAvatar } from "@/components/ui/cat-avatar";
import { buttonVariants } from "@/components/ui/button";
import { ProfileCover } from "./profile-cover";
import { StorageUsageBar, UserLevelBadge } from "./user-level-badge";
import { UserId } from "./user-id";

export function ProfileCard({ user, mobile = false }: { user: User; mobile?: boolean }) {
  const { t, i18n } = useTranslation();
  const name = user.nickname || user.username;
  const details = [
    { icon: AtSign, label: t("settings.username"), value: user.username },
    { icon: Mail, label: t("auth.emailLabel"), value: user.email },
    {
      icon: CalendarDays,
      label: t("settings.joined"),
      value: new Date(user.created_at).toLocaleDateString(i18n.language, { dateStyle: "long" }),
    },
  ];

  return (
    <section className="@container relative overflow-hidden rounded-3xl border border-border/80 bg-card shadow-xs">
      <ProfileCover />
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 pt-3 pb-4 @lg:gap-5 @lg:px-7 @lg:pt-4 @lg:pb-6">
        <CatAvatar
          preset={user.avatar}
          className="relative -mt-6 size-16 self-start shadow-sm ring-4 ring-card @lg:-mt-9 @lg:size-24"
        />
        <div className={cn("min-w-0 flex-1", !mobile && "@max-sm:order-last @max-sm:basis-full")}>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="min-w-0 text-lg font-semibold tracking-tight @lg:text-[22px]">
              {mobile ? (
                <Link
                  to="/settings/profile"
                  state={{ from: "/me" }}
                  aria-label={t("settings.tabProfile")}
                  className="block truncate after:absolute after:inset-0 after:rounded-3xl focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-ring active:after:bg-primary/5"
                >
                  {name}
                </Link>
              ) : (
                <span className="text-balance wrap-anywhere">{name}</span>
              )}
            </h2>
            <UserLevelBadge level={user.level} size="sm" />
            <span className="pointer-events-none inline-flex shrink-0 items-center gap-1 rounded-full bg-primary/10 px-2 py-0.5 text-[11px] font-medium text-accent-foreground @max-2xl:absolute @max-2xl:top-3 @max-2xl:left-4 @max-2xl:bg-card/90">
              {user.is_superadmin && <Crown className="size-3" />}
              {user.is_superadmin ? t("common.superadmin") : t("common.personalSpace")}
            </span>
          </div>
          <UserId publicId={user.public_id} />
        </div>
        {mobile ? (
          <ChevronRight className="size-5 shrink-0 text-muted-foreground/70" />
        ) : (
          <Link
            to="edit"
            state={{ from: "/settings/profile" }}
            className={cn(buttonVariants({ variant: "ghost" }), "rounded-xl bg-primary/10 px-4 text-primary hover:bg-primary/15 hover:text-primary")}
          >
            <Pencil className="size-3.5" />
            {t("common.edit")}
          </Link>
        )}
      </div>
      {mobile ? (
        <div className="mx-4 space-y-3 border-t border-border/80 py-3.5 text-[13px] text-muted-foreground">
          <div className="flex items-center gap-2">
            <Mail className="size-4 shrink-0" />
            <span className="truncate" title={user.email}>{user.email}</span>
          </div>
          <StorageUsageBar
            usedBytes={user.storage_used_bytes}
            quotaBytes={user.storage_quota_bytes}
            level={user.level}
            compact
          />
        </div>
      ) : (
        <dl className="mx-5 divide-y divide-border/70 border-t border-border @lg:mx-7 @xl:grid @xl:grid-cols-[1fr_1.4fr_1fr] @xl:divide-x @xl:divide-y-0 @xl:py-6">
          {details.map(({ icon: Icon, label, value }) => (
            <div key={label} className="flex min-w-0 flex-col items-start gap-2 py-4 @sm:@max-xl:flex-row @sm:@max-xl:items-center @sm:@max-xl:gap-4 @xl:px-5 @xl:py-0 @xl:first:pl-0 @xl:last:pr-0">
              <dt className="flex w-24 shrink-0 items-center gap-2 text-[13px] text-muted-foreground @xl:w-auto">
                <Icon className="size-4" />
                {label}
              </dt>
              <dd className="min-w-0 text-sm font-medium wrap-anywhere">{value}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
