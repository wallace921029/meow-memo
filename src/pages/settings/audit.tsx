import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { Bot, User as UserIcon } from "lucide-react";
import { SettingsPagination } from "@/components/settings/settings-pagination";
import { api, getApiError } from "@/lib/api";
import type { AuditLogPage } from "@/types/api";

const PAGE_SIZE = 10;

export default function AuditPage() {
  const { t } = useTranslation();
  const [auditFilter, setAuditFilter] = useState<"all" | "mcp" | "user">("all");
  const [page, setPage] = useState(1);
  const [result, setResult] = useState<{ url: string; data?: AuditLogPage; error?: string }>();

  const filter = auditFilter === "all" ? "" : `&actor_type=${auditFilter}`;
  const url = `/audit-logs/page?limit=${PAGE_SIZE}&offset=${(page - 1) * PAGE_SIZE}${filter}`;
  const { data, error } = result?.url === url ? result : {};

  useEffect(() => {
    const controller = new AbortController();
    void api
      .get<AuditLogPage>(url, { signal: controller.signal })
      .then(({ data }) => setResult({ url, data }))
      .catch((err) => {
        if (!controller.signal.aborted) setResult({ url, error: getApiError(err) });
      });
    return () => controller.abort();
  }, [url]);

  return (
    <div className="space-y-5">
      <div className="flex flex-col justify-between gap-3 border-b border-border/60 pb-4 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-base font-semibold">{t("settings.auditTitle")}</h2>
          <p className="mt-1 text-xs text-muted-foreground">{t("settings.auditDesc")}</p>
        </div>
        <div className="flex self-start rounded-xl bg-secondary p-0.5 sm:self-auto">
          {(
            [
              { id: "all", label: t("settings.auditAll") },
              { id: "mcp", label: t("settings.auditAiOnly") },
              { id: "user", label: t("settings.auditHumanOnly") },
            ] as const
          ).map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                setAuditFilter(item.id);
                setPage(1);
              }}
              className={`rounded-lg px-2.5 py-1 text-xs font-medium ${
                auditFilter === item.id
                  ? "bg-card text-foreground shadow-2xs"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      <div className="space-y-2">
        {!data ? (
          <div className="py-12 text-center text-xs text-muted-foreground">
            {error || t("common.loading")}
          </div>
        ) : data.items.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-border p-10 text-center text-xs text-muted-foreground">
            {t("settings.auditEmpty")}
          </div>
        ) : (
          data.items.map((log) => (
            <div
              key={log.id}
              className="flex flex-col justify-between gap-1.5 rounded-xl border border-border/70 bg-secondary/50 px-3.5 py-2.5 text-xs sm:flex-row sm:items-center sm:gap-3"
            >
              <div className="flex min-w-0 flex-wrap items-center gap-2">
                {log.actor_type === "mcp" ? (
                  <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-accent px-2 py-0.5 text-[10px] font-medium text-accent-foreground">
                    <Bot className="size-2.5" />
                    {log.api_key_name || "MCP"}
                  </span>
                ) : (
                  <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-muted px-2 py-0.5 text-[10px] text-muted-foreground">
                    <UserIcon className="size-2.5" />
                    {t("common.human")}
                  </span>
                )}
                <code className="shrink-0 rounded bg-muted/80 px-1.5 py-0.5 text-[10px]">
                  {log.action}
                </code>
                <span className="truncate text-foreground/90">{log.summary}</span>
              </div>
              <span className="shrink-0 text-[11px] text-muted-foreground tabular-nums">
                {dayjs(log.created_at).format("MM-DD HH:mm:ss")}
              </span>
            </div>
          ))
        )}
      </div>
      {data && (
        <SettingsPagination
          page={page}
          pageSize={data.limit}
          total={data.total}
          rangeKey="settings.auditPaginationRange"
          onPageChange={setPage}
        />
      )}
    </div>
  );
}
