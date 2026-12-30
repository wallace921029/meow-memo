import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Files, HardDrive, Paperclip, Search } from "lucide-react";
import { AttachmentList } from "@/components/files/attachment-list";
import { useFilePage } from "@/components/files/use-attachments";
import { SettingsPagination } from "@/components/settings/settings-pagination";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { formatBytes } from "@/lib/user-levels";

const PAGE_SIZE = 10;
const filters = {
  resource_type: ["allModules", "note", "todo", "task", "knowledge"],
  category: ["allCategories", "image", "document", "media", "archive", "other"],
} as const;

export default function FilesPage() {
  const { t } = useTranslation();
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState({
    resource_type: "allModules",
    category: "allCategories",
  });
  const [page, setPage] = useState(1);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setQuery(search.trim());
      setPage(1);
    }, 200);
    return () => window.clearTimeout(timer);
  }, [search]);

  const params = new URLSearchParams({
    limit: String(PAGE_SIZE),
    offset: String((page - 1) * PAGE_SIZE),
  });
  if (query) params.set("q", query);
  if (selected.resource_type !== "allModules") params.set("resource_type", selected.resource_type);
  if (selected.category !== "allCategories") params.set("category", selected.category);
  const { data, loading, error, reload } = useFilePage(params.toString());
  const summary = data?.summary;

  function afterDelete() {
    if (page > 1 && data?.items.length === 1) setPage(page - 1);
    else reload();
  }

  return (
    <div className="space-y-4 sm:space-y-5">
      <header className="space-y-1 border-b border-border/60 pb-4">
        <h2 className="hidden text-base font-semibold md:block">{t("files.title")}</h2>
        <p className="text-xs leading-5 text-muted-foreground">{t("files.description")}</p>
      </header>
      <div className="grid grid-cols-3 gap-2 sm:gap-3">
        {[
          { Icon: Files, label: t("files.total"), value: summary?.total_files },
          {
            Icon: HardDrive,
            label: t("files.usage"),
            value: summary && formatBytes(summary.total_bytes),
          },
          {
            Icon: Paperclip,
            label: t("files.maxSize"),
            value: summary && formatBytes(summary.max_file_bytes),
          },
        ].map(({ Icon, label, value }) => (
          <div key={label} className="rounded-2xl border border-border/70 bg-card/80 p-3 sm:p-3.5">
            <div className="flex items-center gap-1 text-[11px] text-muted-foreground sm:gap-1.5">
              <Icon className="size-3.5 shrink-0 text-primary" />
              {label}
            </div>
            <div className="mt-1.5 font-mono text-sm font-bold tabular-nums sm:text-lg">
              {value ?? "—"}
            </div>
          </div>
        ))}
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-[1fr_9rem_9rem]">
        <div className="relative col-span-2 sm:col-span-1">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="h-10 rounded-xl bg-secondary/70 pl-9 text-xs md:text-xs"
            aria-label={t("files.search")}
            placeholder={t("files.search")}
          />
        </div>
        {(["resource_type", "category"] as const).map((field) => (
          <Select
            key={field}
            value={selected[field]}
            onValueChange={(value) => {
              setSelected({ ...selected, [field]: value ?? filters[field][0] });
              setPage(1);
            }}
          >
            <SelectTrigger
              className="h-10 w-full rounded-xl bg-secondary/70 text-xs"
              aria-label={t(`files.${filters[field][0]}`)}
            >
              <SelectValue>{t(`files.${selected[field]}`)}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              {filters[field].map((value) => (
                <SelectItem key={value} value={value}>
                  {t(`files.${value}`)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        ))}
      </div>

      {data?.items.length ? (
        <>
          <AttachmentList files={data.items} manager onDeleted={afterDelete} />
          <SettingsPagination
            page={page}
            pageSize={PAGE_SIZE}
            total={data.total}
            rangeKey="files.paginationRange"
            onPageChange={setPage}
          />
        </>
      ) : (
        <p className="rounded-2xl border border-dashed border-border px-4 py-10 text-center text-xs text-muted-foreground">
          {error ||
            (loading
              ? t("common.loading")
              : t(summary?.total_files ? "files.noResults" : "files.empty"))}
        </p>
      )}
    </div>
  );
}
