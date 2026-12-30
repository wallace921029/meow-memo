import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { HardDrive, Infinity as InfinityIcon } from "lucide-react";
import { cn } from "cn";
import { api } from "@/lib/api";
import { formatBytes, getUserLevelMeta, VISIBLE_USER_LEVELS } from "@/lib/user-levels";
import { CatPawLevelIcon } from "@/components/settings/cat-paw-icon";
import type { UserStorageInfo } from "@/types/api";

export function UserLevelBadge({
  level = 1,
  size = "sm",
  className,
}: {
  level?: number | null;
  size?: "xs" | "sm" | "md";
  className?: string;
}) {
  const { t } = useTranslation();
  const meta = getUserLevelMeta(level);

  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1 rounded-full font-medium whitespace-nowrap",
        size === "xs"
          ? "px-1.5 py-0.5 text-[10px]"
          : size === "md"
            ? "px-2.5 py-1 text-xs"
            : "px-2 py-0.5 text-[11px]",
        meta.badgeClass,
        className,
      )}
    >
      <CatPawLevelIcon
        level={meta.level}
        className={size === "xs" ? "h-3.5" : size === "md" ? "h-5" : "h-4"}
      />
      <span>
        Lv.{meta.level} {t(meta.nameKey)}
      </span>
    </span>
  );
}

export function StorageUsageBar({
  usedBytes = 0,
  quotaBytes,
  level = 1,
  compact = false,
  className,
}: {
  usedBytes?: number | null;
  quotaBytes?: number | null;
  level?: number | null;
  compact?: boolean;
  className?: string;
}) {
  const { t } = useTranslation();
  const meta = getUserLevelMeta(level);
  const used = Math.max(0, usedBytes ?? 0);
  const isUnlimited = Boolean(meta.isUnlimited || quotaBytes === null);
  const quota = !isUnlimited ? (quotaBytes && quotaBytes > 0 ? quotaBytes : meta.quotaBytes ?? 1) : 0;
  const ratio = !isUnlimited && quota > 0 ? Math.min(100, (used / quota) * 100) : 0;
  const visualWidth = isUnlimited ? 100 : used > 0 ? Math.max(2, ratio) : 0;

  const barTone = isUnlimited
    ? "bg-gradient-to-r from-amber-400/90 via-yellow-300/90 to-amber-500/90"
    : ratio >= 95
      ? "bg-rose-500"
      : ratio >= 80
        ? "bg-amber-500"
        : "bg-primary";

  return (
    <div className={cn("space-y-1.5", className)}>
      <div className="flex items-center justify-between gap-2 text-[11px]">
        <span className="inline-flex items-center gap-1 text-muted-foreground">
          <HardDrive className="size-3 shrink-0" />
          <span>{t("levels.storageLabel")}</span>
        </span>
        <span className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-foreground tabular-nums">
          <span>{formatBytes(used)}</span>
          <span className="text-muted-foreground">/</span>
          {isUnlimited ? (
            <span className="inline-flex items-center gap-0.5 text-amber-600 dark:text-amber-300">
              <InfinityIcon className="size-3" />
              <span>{t("levels.unlimited")}</span>
            </span>
          ) : (
            <span>{meta.quotaGb} GB</span>
          )}
        </span>
      </div>
      <div
        className={cn(
          "w-full overflow-hidden rounded-full bg-foreground/[0.08]",
          compact ? "h-1.5" : "h-2",
        )}
      >
        <div
          className={cn("h-full rounded-full transition-all duration-300", barTone)}
          style={{ width: `${visualWidth}%` }}
        />
      </div>
    </div>
  );
}

export function StorageOverviewCard() {
  const { t } = useTranslation();
  const [info, setInfo] = useState<UserStorageInfo | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    api
      .get<UserStorageInfo>("/auth/storage")
      .then((res) => {
        if (!cancelled) setInfo(res.data);
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (loading) {
    return (
      <div className="rounded-3xl border border-border/80 bg-card p-6 text-center text-xs text-muted-foreground">
        {t("common.loading")}
      </div>
    );
  }

  if (!info) return null;

  const breakdownItems = [
    { key: "notes", label: t("nav.notes"), bytes: info.breakdown.notes_bytes },
    { key: "todos", label: t("nav.todos"), bytes: info.breakdown.todos_bytes },
    { key: "tasks", label: t("nav.tasks"), bytes: info.breakdown.tasks_bytes },
    { key: "files", label: t("files.storageLabel"), bytes: info.breakdown.files_bytes },
    { key: "memories", label: t("nav.memories"), bytes: info.breakdown.memories_bytes },
    {
      key: "embeddings",
      label: t("levels.breakdownEmbeddings"),
      bytes: info.breakdown.embeddings_bytes,
    },
  ];

  return (
    <section className="space-y-4 rounded-3xl border border-border/80 bg-card p-5 shadow-xs sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-semibold">
            <HardDrive className="size-4 text-primary" />
            {t("levels.sectionTitle")}
          </h3>
          <p className="mt-0.5 text-xs text-muted-foreground">{t("levels.sectionDesc")}</p>
        </div>
        <UserLevelBadge level={info.level} size="md" />
      </div>

      {info.is_hidden_tier && (
        <div className="flex items-center gap-2.5 rounded-2xl border border-amber-400/35 bg-gradient-to-r from-amber-400/12 via-yellow-300/10 to-amber-500/12 px-4 py-2.5 text-xs text-foreground">
          <InfinityIcon className="size-4 shrink-0 text-amber-500 dark:text-amber-300" />
          <span>{t("levels.hiddenTierBanner")}</span>
        </div>
      )}

      <StorageUsageBar
        usedBytes={info.used_bytes}
        quotaBytes={info.quota_bytes}
        level={info.level}
      />

      {/* Usage Breakdown */}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        {breakdownItems.map((item) => (
          <div
            key={item.key}
            className="rounded-2xl border border-border/60 bg-secondary/45 px-3 py-2"
          >
            <div className="text-[11px] text-muted-foreground">{item.label}</div>
            <div className="mt-0.5 font-mono text-xs font-semibold text-foreground tabular-nums">
              {formatBytes(item.bytes)}
            </div>
          </div>
        ))}
      </div>

      {/* Public 5 Cat Tiers Roadmap (Hidden Lv.6 is intentionally NOT shown here) */}
      <div className="space-y-2 pt-1">
        <div className="text-xs font-medium text-muted-foreground">{t("levels.tiersTitle")}</div>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
          {VISIBLE_USER_LEVELS.map((tier) => {
            const isCurrent = tier.level === info.level;
            return (
              <div
                key={tier.level}
                className={cn(
                  "flex flex-col justify-between gap-2.5 rounded-2xl border p-3 transition-colors last:col-span-2 sm:last:col-span-1",
                  isCurrent
                    ? "border-primary/50 bg-primary/[0.06] shadow-2xs"
                    : "border-border/60 bg-secondary/30",
                )}
              >
                <div className="flex items-start justify-between gap-1">
                  <span
                    className={cn(
                      "inline-flex size-10 items-center justify-center rounded-xl",
                      tier.badgeClass,
                    )}
                  >
                    <CatPawLevelIcon level={tier.level} className="h-7" />
                  </span>
                  {isCurrent && (
                    <span className="rounded-full bg-primary px-1.5 py-0.5 text-[9.5px] font-semibold text-primary-foreground">
                      {t("common.current")}
                    </span>
                  )}
                </div>
                <div>
                  <div className="text-xs font-semibold text-foreground">
                    Lv.{tier.level} {t(tier.nameKey)}
                  </div>
                  <div className="mt-0.5 font-mono text-[11.5px] font-medium text-primary">
                    {tier.quotaGb} GB
                  </div>
                  <p className="mt-1 text-[10px] text-muted-foreground">
                    {t("files.maxPerFileHint", { maxMb: tier.maxFileMb })}
                  </p>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
