import { useMemo, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { ChevronRight, FileText, Globe, MoreHorizontal, PenLine, Sparkles, Trash2 } from "lucide-react";
import { groupByTopic, topicOf, type WikiTopic, type WikiTopics } from "@/lib/wiki-topics";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { EmbeddingBadge } from "@/components/ui/embedding-badge";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import type { NoteSummary } from "@/types/api";

const RECENT_COUNT = 5;
const UNSORTED = "unsorted";

interface WikiPageListProps {
  /** All entries, the latest first. */
  pages: NoteSummary[];
  topics: WikiTopics;
  /** The matches while searching, which are listed without their topics. */
  matches: NoteSummary[] | null;
  loading: boolean;
  selectedId: string | null;
  onSelect: (id: string) => void;
  renderMenu: (page: NoteSummary) => ReactNode;
  onRenameTopic: (topic: WikiTopic) => void;
  onDeleteTopic: (topic: WikiTopic) => void;
  /** Left out if no model is set up. */
  onOrganize?: () => void;
}

export function WikiPageList({
  pages,
  topics,
  matches,
  loading,
  selectedId,
  onSelect,
  renderMenu,
  onRenameTopic,
  onDeleteTopic,
  onOrganize,
}: WikiPageListProps) {
  const { t } = useTranslation();

  const sections = useMemo(() => groupByTopic(pages, topics), [pages, topics]);
  const hasTopics = sections.some((section) => section.topic);

  const selectedPage = pages.find((page) => page.id === selectedId);
  const selectedKey = selectedPage && (topicOf(topics, selectedPage)?.id ?? UNSORTED);

  // The topic of the open entry unfolds. Others stay as they are, so no row moves under the cursor.
  const [openKeys, setOpenKeys] = useState<ReadonlySet<string>>(() => new Set(selectedKey ? [selectedKey] : []));
  const [selection, setSelection] = useState({ selectedId, selectedKey });
  if (selection.selectedId !== selectedId || selection.selectedKey !== selectedKey) {
    setSelection({ selectedId, selectedKey });
    if (selectedKey && !openKeys.has(selectedKey)) setOpenKeys(new Set(openKeys).add(selectedKey));
  }

  const toggle = (key: string) =>
    setOpenKeys((prev) => {
      const next = new Set(prev);
      if (!next.delete(key)) next.add(key);
      return next;
    });

  const renderRows = (rows: NoteSummary[]) => (
    <div className="space-y-0.5">
      {rows.map((page) => (
        <PageRow
          key={page.id}
          page={page}
          active={page.id === selectedId}
          onSelect={onSelect}
          menu={renderMenu(page)}
        />
      ))}
    </div>
  );

  const organizeButton = onOrganize && (
    <SimpleTooltip content={t("wiki.organizeHint")} side="right">
      <button
        type="button"
        onClick={onOrganize}
        className="flex shrink-0 items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium text-primary transition-colors hover:bg-primary/10"
      >
        <Sparkles className="size-3" />
        {t("wiki.organize")}
      </button>
    </SimpleTooltip>
  );

  const heading = (label: string, count: number, action?: ReactNode) => (
    <div className="flex h-6 items-center gap-1 px-2 text-[11px] font-semibold text-muted-foreground">
      <span className="min-w-0 flex-1 truncate">{label}</span>
      {action}
      <span className="font-mono">{count}</span>
    </div>
  );

  if (loading || pages.length === 0 || matches) {
    const hint = loading
      ? t("common.loading")
      : matches
        ? t("wiki.noMatchingItems")
        : t("wiki.pagesEmptyTitle");
    const rows = loading ? [] : (matches ?? []);
    return (
      <div className="space-y-1">
        {heading(t("wiki.pagesList"), rows.length)}
        {rows.length > 0 ? (
          renderRows(rows)
        ) : (
          <div className="px-2 py-6 text-center text-xs text-muted-foreground">{hint}</div>
        )}
      </div>
    );
  }

  if (!hasTopics) {
    return (
      <div className="space-y-1">
        {heading(t("wiki.pagesList"), pages.length, organizeButton)}
        {renderRows(pages)}
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {pages.length > RECENT_COUNT && (
        <div className="space-y-1">
          <div className="flex h-6 items-center px-2 text-[11px] font-semibold text-muted-foreground">
            {t("wiki.recentPages")}
          </div>
          {renderRows(pages.slice(0, RECENT_COUNT))}
        </div>
      )}
      <div className="space-y-1">
        {heading(t("wiki.topics"), pages.length, organizeButton)}
        {sections.map(({ topic, pages: rows }) => {
          const key = topic?.id ?? UNSORTED;
          const open = openKeys.has(key);
          return (
            <div key={key}>
              <div className="group flex items-center gap-1 rounded-xl pr-1.5 transition-colors hover:bg-foreground/[0.045]">
                <button
                  type="button"
                  aria-expanded={open}
                  onClick={() => toggle(key)}
                  className="flex min-w-0 flex-1 items-center gap-2 py-2 pl-2.5 text-left"
                >
                  <ChevronRight
                    className={`size-3.5 shrink-0 text-muted-foreground transition-transform ${
                      open ? "rotate-90" : ""
                    }`}
                  />
                  <span
                    className={`min-w-0 flex-1 truncate text-[13px] font-semibold ${
                      topic ? "" : "text-muted-foreground"
                    }`}
                  >
                    {topic?.name ?? t("wiki.noTopic")}
                  </span>
                </button>
                <RowEnd label={String(rows.length)}>
                  {topic && (
                    <>
                      <DropdownMenuItem onClick={() => onRenameTopic(topic)}>
                        <PenLine className="size-3.5" />
                        {t("wiki.renameTopic")}
                      </DropdownMenuItem>
                      <DropdownMenuItem variant="destructive" onClick={() => onDeleteTopic(topic)}>
                        <Trash2 className="size-3.5" />
                        {t("wiki.deleteTopic")}
                      </DropdownMenuItem>
                    </>
                  )}
                </RowEnd>
              </div>
              {open && <div className="ml-3 border-l border-border/60 pl-1">{renderRows(rows)}</div>}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function PageRow({
  page,
  active,
  onSelect,
  menu,
}: {
  page: NoteSummary;
  active: boolean;
  onSelect: (id: string) => void;
  menu: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <div
      className={`group flex w-full items-center gap-1 rounded-xl pr-1.5 transition-colors ${
        active
          ? "glass-active-row text-foreground"
          : "text-foreground/85 hover:bg-foreground/[0.045]"
      }`}
    >
      <button
        type="button"
        onClick={() => onSelect(page.id)}
        className="flex min-w-0 flex-1 items-center gap-2 py-2 pl-2.5 text-left"
      >
        <EmbeddingBadge
          status={page.embedding_status}
          side="right"
          className="size-3.5"
          fallback={
            <FileText
              className={`size-3.5 shrink-0 ${active ? "text-primary" : "text-muted-foreground/70"}`}
            />
          }
        />
        <span className="min-w-0 flex-1 truncate text-[13px] font-medium">{page.title}</span>
        {page.is_shared && (
          <SimpleTooltip content={t("notes.sharedBadge")} side="right">
            <span className="shrink-0 text-emerald-500/85">
              <Globe className="size-3" />
            </span>
          </SimpleTooltip>
        )}
      </button>
      <RowEnd label={dayjs(page.updated_at).format("MM/DD")} hideLabelOnMobile>
        {menu}
      </RowEnd>
    </div>
  );
}

/** A label that makes room for the menu on hover. The slot has a fixed size, so the row stays put. */
function RowEnd({
  label,
  hideLabelOnMobile = false,
  children,
}: {
  label: string;
  hideLabelOnMobile?: boolean;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const fade = children
    ? "md:group-hover:opacity-0 md:group-focus-within:opacity-0 group-has-[[data-popup-open]]:opacity-0"
    : "";
  return (
    <div className="relative flex h-6 shrink-0 items-center justify-end gap-1 md:w-9">
      <span
        className={`text-[11px] text-muted-foreground/65 tabular-nums transition-opacity ${
          hideLabelOnMobile ? "hidden md:inline" : ""
        } ${fade}`}
      >
        {label}
      </span>
      {children && (
        <DropdownMenu>
          <SimpleTooltip content={t("notes.moreActions")} side="right">
            <DropdownMenuTrigger
              aria-label={t("notes.moreActions")}
              className="flex size-6 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-opacity outline-none hover:bg-foreground/[0.08] hover:text-foreground md:absolute md:right-0 md:opacity-0 md:group-hover:opacity-100 md:focus-visible:opacity-100 data-[popup-open]:opacity-100"
            >
              <MoreHorizontal className="size-3.5" />
            </DropdownMenuTrigger>
          </SimpleTooltip>
          <DropdownMenuContent align="end" className="w-44">
            {children}
          </DropdownMenuContent>
        </DropdownMenu>
      )}
    </div>
  );
}
