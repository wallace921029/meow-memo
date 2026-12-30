import { Crown, Mail } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { User } from "@/types/api";
import { CatAvatar } from "@/components/ui/cat-avatar";
import { StorageUsageBar, UserLevelBadge } from "./user-level-badge";
import { UserId } from "./user-id";

export function AccountSummary({ user, menu = false }: { user: User; menu?: boolean }) {
  const { t } = useTranslation();
  const name = user.nickname || user.username;
  return (
    <div className="@container">
      <div className="flex flex-col gap-2 @lg:flex-row @lg:items-center @lg:justify-between @lg:gap-5">
        <div className="flex min-w-0 items-center gap-3">
          <CatAvatar preset={user.avatar} className={menu ? "size-11" : "size-14 ring-3 ring-card @max-[220px]:size-10 @lg:size-16"} />
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <div title={name} className={`min-w-0 truncate font-semibold ${menu ? "text-sm" : "text-lg"}`}>{name}</div>
              <UserLevelBadge level={user.level} size="xs" />
              {menu && user.is_superadmin && (
                <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-accent-foreground">
                  <Crown className="size-3" />
                  {t("common.superadmin")}
                </span>
              )}
            </div>
            <UserId publicId={user.public_id} menuItem={menu} />
          </div>
        </div>
        <div className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground @lg:max-w-[45%] @lg:text-[13px]">
          <Mail className="size-3.5 shrink-0" />
          <span className="truncate" title={user.email}>{user.email}</span>
        </div>
      </div>
      {menu && (
        <StorageUsageBar
          usedBytes={user.storage_used_bytes}
          quotaBytes={user.storage_quota_bytes}
          level={user.level}
          compact
          className="mt-2.5 border-t border-border/50 pt-2.5"
        />
      )}
    </div>
  );
}
