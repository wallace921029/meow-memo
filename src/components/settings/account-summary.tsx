import type { ReactNode } from "react";
import { Crown } from "lucide-react";
import { useTranslation } from "react-i18next";
import { cn } from "cn";
import type { User } from "@/types/api";
import { CatAvatar } from "@/components/ui/cat-avatar";
import { StorageUsageBar, UserLevelBadge } from "./user-level-badge";
import { UserId } from "./user-id";

/** Name over email. Both truncate to keep the block compact, unless `fullEmail` is set. */
export function AccountNames({
  user,
  name = user.nickname || user.username,
  fullEmail = false,
  className,
}: {
  user: User;
  name?: ReactNode;
  fullEmail?: boolean;
  className?: string;
}) {
  return (
    <div className="min-w-0 flex-1">
      <div
        title={user.nickname || user.username}
        className={cn("truncate text-lg leading-snug font-semibold tracking-tight", className)}
      >
        {name}
      </div>
      <div
        title={user.email}
        className={cn(
          "mt-0.5 text-xs text-muted-foreground",
          fullEmail ? "wrap-anywhere" : "truncate",
        )}
      >
        {user.email}
      </div>
    </div>
  );
}

export function AccountBadges({ user, size }: { user: User; size: "xs" | "sm" }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap items-stretch gap-1.5">
      <UserLevelBadge level={user.level} size={size} />
      {user.is_superadmin && (
        <span
          className={cn(
            "inline-flex shrink-0 items-center gap-1 rounded-full bg-primary/10 font-medium text-accent-foreground",
            size === "xs" ? "px-1.5 text-[10px]" : "px-2 text-[11px]",
          )}
        >
          <Crown className="size-3" />
          {t("common.superadmin")}
        </span>
      )}
    </div>
  );
}

/** User ID and storage as rows, labels on the left and values on the right. */
export function AccountFacts({ user, menu = false }: { user: User; menu?: boolean }) {
  return (
    <div className="space-y-2">
      <UserId publicId={user.public_id} variant={menu ? "menu-row" : "row"} />
      <StorageUsageBar
        usedBytes={user.storage_used_bytes}
        quotaBytes={user.storage_quota_bytes}
        level={user.level}
        compact
        textClassName={menu ? undefined : "text-[13px]"}
      />
    </div>
  );
}

export function AccountMenuSummary({ user }: { user: User }) {
  return (
    <div className="space-y-2.5">
      <div className="flex items-center gap-3">
        <CatAvatar preset={user.avatar} className="size-11" />
        <AccountNames user={user} className="text-sm" />
      </div>
      <AccountBadges user={user} size="xs" />
      <div className="border-t border-border/50 pt-2">
        <AccountFacts user={user} menu />
      </div>
    </div>
  );
}

export function AccountSummary({ user }: { user: User }) {
  return (
    <div className="flex flex-col gap-3 @lg:flex-row @lg:items-center @lg:justify-between @lg:gap-5">
      <div className="flex min-w-0 flex-1 items-center gap-3">
        <CatAvatar preset={user.avatar} className="size-14 ring-3 ring-card @lg:size-16" />
        <AccountNames user={user} fullEmail />
      </div>
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <UserLevelBadge level={user.level} size="sm" />
        <UserId publicId={user.public_id} />
      </div>
    </div>
  );
}
