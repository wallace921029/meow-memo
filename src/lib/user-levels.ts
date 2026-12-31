export const MIB = 1024 * 1024;
export const GIB = 1024 * 1024 * 1024;

export interface UserLevelMeta {
  level: number;
  code: string;
  nameKey: string;
  descKey: string;
  quotaGb: number | null;
  quotaBytes: number | null;
  maxFileMb: number;
  maxFileBytes: number;
  isHidden?: boolean;
  isUnlimited?: boolean;
  badgeClass: string;
  barClass: string;
}

export const USER_LEVELS: readonly UserLevelMeta[] = [
  {
    level: 1,
    code: "loaf_kitten",
    nameKey: "levels.lv1Name",
    descKey: "levels.lv1Desc",
    quotaGb: 1,
    quotaBytes: 1 * GIB,
    maxFileMb: 10,
    maxFileBytes: 10 * MIB,
    badgeClass:
      "bg-slate-500/12 text-slate-700 ring-1 ring-slate-500/20 dark:text-slate-300",
    barClass: "bg-slate-500",
  },
  {
    level: 2,
    code: "kneading_cat",
    nameKey: "levels.lv2Name",
    descKey: "levels.lv2Desc",
    quotaGb: 5,
    quotaBytes: 5 * GIB,
    maxFileMb: 25,
    maxFileBytes: 25 * MIB,
    badgeClass:
      "bg-emerald-500/12 text-emerald-700 ring-1 ring-emerald-500/25 dark:text-emerald-300",
    barClass: "bg-emerald-500",
  },
  {
    level: 3,
    code: "purring_cat",
    nameKey: "levels.lv3Name",
    descKey: "levels.lv3Desc",
    quotaGb: 10,
    quotaBytes: 10 * GIB,
    maxFileMb: 50,
    maxFileBytes: 50 * MIB,
    badgeClass:
      "bg-sky-500/12 text-sky-700 ring-1 ring-sky-500/25 dark:text-sky-300",
    barClass: "bg-sky-500",
  },
  {
    level: 4,
    code: "belly_up_cat",
    nameKey: "levels.lv4Name",
    descKey: "levels.lv4Desc",
    quotaGb: 50,
    quotaBytes: 50 * GIB,
    maxFileMb: 100,
    maxFileBytes: 100 * MIB,
    badgeClass:
      "bg-violet-500/12 text-violet-700 ring-1 ring-violet-500/25 dark:text-violet-300",
    barClass: "bg-violet-500",
  },
  {
    level: 5,
    code: "cosmic_tabby",
    nameKey: "levels.lv5Name",
    descKey: "levels.lv5Desc",
    quotaGb: 100,
    quotaBytes: 100 * GIB,
    maxFileMb: 200,
    maxFileBytes: 200 * MIB,
    badgeClass:
      "bg-amber-500/15 text-amber-700 ring-1 ring-amber-500/30 dark:text-amber-300",
    barClass: "bg-amber-500",
  },
  {
    level: 6,
    code: "meow_creator",
    nameKey: "levels.lv6Name",
    descKey: "levels.lv6Desc",
    quotaGb: null,
    quotaBytes: null,
    maxFileMb: 200,
    maxFileBytes: 200 * MIB,
    isHidden: true,
    isUnlimited: true,
    badgeClass:
      "bg-gradient-to-r from-amber-400/22 via-yellow-400/18 to-amber-500/22 text-amber-700 ring-1 ring-amber-400/45 dark:text-amber-200",
    barClass: "bg-gradient-to-r from-amber-400 via-yellow-300 to-amber-500",
  },
] as const;

export const VISIBLE_USER_LEVELS: readonly UserLevelMeta[] = USER_LEVELS.filter(
  (item) => !item.isHidden,
);

export function getUserLevelMeta(level: number | null | undefined): UserLevelMeta {
  const clamped = Math.max(1, Math.min(6, Math.floor(level ?? 1)));
  return USER_LEVELS[clamped - 1];
}

export function formatBytes(bytes: number | null | undefined): string {
  const n = Math.max(0, Number(bytes ?? 0));
  if (n < 1024) return `${n} B`;
  const kb = n / 1024;
  if (kb < 1024) return `${kb < 10 ? kb.toFixed(1) : Math.round(kb)} KB`;
  const mb = kb / 1024;
  if (mb < 1024) return `${mb < 10 ? mb.toFixed(2) : mb.toFixed(1)} MB`;
  const gb = mb / 1024;
  return `${Number.isInteger(gb) ? gb : gb.toFixed(2)} GB`;
}

export function formatFileSizeLimit(maxMb: number): string {
  if (maxMb >= 1024) {
    const gb = maxMb / 1024;
    return `${Number.isInteger(gb) ? gb : gb.toFixed(1)} GB`;
  }
  return `${maxMb} MB`;
}
