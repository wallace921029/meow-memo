import { Link } from "react-router";
import { useTranslation } from "react-i18next";
import { AtSign, CalendarDays, ChevronRight, Crown, Mail, Pencil } from "lucide-react";
import { cn } from "cn";
import type { User } from "@/types/api";
import { CatAvatar } from "@/components/ui/cat-avatar";
import { buttonVariants } from "@/components/ui/button-variants";
import { ProfileCover } from "./profile-cover";
import { AccountBadges, AccountFacts, AccountNames } from "./account-summary";
import { UserLevelBadge } from "./user-level-badge";
import { UserId } from "./user-id";

export function ProfileCard({ user }: { user: User }) {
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
        <div className="min-w-0 flex-1 @max-sm:order-last @max-sm:basis-full">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="min-w-0 text-lg font-semibold tracking-tight @lg:text-[22px]">
              <span className="text-balance wrap-anywhere">{name}</span>
            </h2>
            <UserLevelBadge level={user.level} size="sm" />
            <span className="pointer-events-none inline-flex shrink-0 items-center gap-1 rounded-full bg-primary/10 px-2 py-0.5 text-[11px] font-medium text-accent-foreground @max-2xl:absolute @max-2xl:top-3 @max-2xl:left-4 @max-2xl:bg-card/90">
              {user.is_superadmin && <Crown className="size-3" />}
              {user.is_superadmin ? t("common.superadmin") : t("common.personalSpace")}
            </span>
          </div>
          <UserId publicId={user.public_id} />
        </div>
        <Link
          to="edit"
          state={{ from: "/settings/profile" }}
          className={cn(buttonVariants({ variant: "ghost" }), "rounded-xl bg-primary/10 px-4 text-primary hover:bg-primary/15 hover:text-primary")}
        >
          <Pencil className="size-3.5" />
          {t("common.edit")}
        </Link>
      </div>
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
    </section>
  );
}

export function MobileProfileCard({ user }: { user: User }) {
  const { t } = useTranslation();
  return (
    <section className="@container relative overflow-hidden rounded-3xl border border-border/80 bg-card shadow-xs">
      <ProfileCover />
      <div className="space-y-3 px-4 pt-3 pb-4">
        <div className="flex items-center gap-3">
          <CatAvatar
            preset={user.avatar}
            className="relative -mt-9 size-18 self-start shadow-sm ring-4 ring-card"
          />
          <AccountNames
            user={user}
            name={
              <Link
                to="/settings/profile"
                state={{ from: "/me" }}
                aria-label={t("settings.tabProfile")}
                className="after:absolute after:inset-0 after:rounded-3xl focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-ring active:after:bg-primary/5"
              >
                {user.nickname || user.username}
              </Link>
            }
          />
          <ChevronRight className="size-4.5 shrink-0 text-muted-foreground/65" />
        </div>
        <AccountBadges user={user} size="sm" />
        <div className="border-t border-border/70 pt-2">
          <AccountFacts user={user} />
        </div>
      </div>
    </section>
  );
}
