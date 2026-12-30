import { useTranslation } from "react-i18next";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Pagination,
  PaginationContent,
  PaginationEllipsis,
  PaginationItem,
  PaginationLink,
  PaginationNext,
  PaginationPrevious,
} from "@/components/ui/pagination";

function getPaginationPages(current: number, totalPages: number): Array<number | "ellipsis"> {
  if (totalPages <= 7) {
    return Array.from({ length: totalPages }, (_, i) => i + 1);
  }
  const pages: Array<number | "ellipsis"> = [1];
  const start = Math.max(2, current - 1);
  const end = Math.min(totalPages - 1, current + 1);
  if (start > 2) pages.push("ellipsis");
  for (let p = start; p <= end; p++) pages.push(p);
  if (end < totalPages - 1) pages.push("ellipsis");
  pages.push(totalPages);
  return pages;
}

interface SettingsPaginationProps {
  page: number;
  pageSize: number;
  total: number;
  rangeKey:
    | "levels.paginationRange"
    | "invites.paginationRange"
    | "settings.auditPaginationRange"
    | "files.paginationRange"
    | "knowledge.paginationRange";
  onPageChange: (page: number) => void;
}

export function SettingsPagination({
  page,
  pageSize,
  total,
  rangeKey,
  onPageChange,
}: SettingsPaginationProps) {
  const { t } = useTranslation();
  if (total === 0) return null;

  const totalPages = Math.ceil(total / pageSize);
  const paginationPages = getPaginationPages(page, totalPages);

  return (
    <div className="@container">
      <div className="flex flex-col items-center justify-between gap-2.5 border-t border-border/60 bg-secondary/25 px-3.5 py-3 @3xl:flex-row @3xl:px-4">
        <span className="text-center text-xs text-muted-foreground tabular-nums @3xl:text-left">
          {t(rangeKey, {
            start: (page - 1) * pageSize + 1,
            end: Math.min(page * pageSize, total),
            total,
            pageSize,
          })}
        </span>

        {totalPages > 1 && (
          <>
            {/* Compact Mobile Pagination */}
            <div className="flex w-full items-center justify-between gap-2 @xl:hidden">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={page <= 1}
                onClick={() => onPageChange(page - 1)}
                className="h-9 rounded-xl px-3 text-xs"
              >
                <ChevronLeft className="mr-1 size-3.5" />
                {t("todos.paginationPrev")}
              </Button>
              <span className="font-mono text-xs text-muted-foreground tabular-nums">
                {t("levels.pageIndicator", { page, total: totalPages })}
              </span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={page >= totalPages}
                onClick={() => onPageChange(page + 1)}
                className="h-9 rounded-xl px-3 text-xs"
              >
                {t("todos.paginationNext")}
                <ChevronRight className="ml-1 size-3.5" />
              </Button>
            </div>

            {/* Desktop Pagination */}
            <Pagination className="mx-0 hidden w-auto @xl:flex">
              <PaginationContent>
                <PaginationItem>
                  <PaginationPrevious
                    href={`#page-${Math.max(1, page - 1)}`}
                    text={t("todos.paginationPrev")}
                    aria-disabled={page <= 1}
                    tabIndex={page <= 1 ? -1 : undefined}
                    className={page <= 1 ? "pointer-events-none opacity-45" : undefined}
                    onClick={(e) => {
                      e.preventDefault();
                      if (page > 1) onPageChange(page - 1);
                    }}
                  />
                </PaginationItem>
                {paginationPages.map((p, idx) =>
                  p === "ellipsis" ? (
                    <PaginationItem key={`ellipsis-${idx}`}>
                      <PaginationEllipsis />
                    </PaginationItem>
                  ) : (
                    <PaginationItem key={p}>
                      <PaginationLink
                        href={`#page-${p}`}
                        isActive={p === page}
                        className="tabular-nums"
                        onClick={(e) => {
                          e.preventDefault();
                          onPageChange(p);
                        }}
                      >
                        {p}
                      </PaginationLink>
                    </PaginationItem>
                  ),
                )}
                <PaginationItem>
                  <PaginationNext
                    href={`#page-${Math.min(totalPages, page + 1)}`}
                    text={t("todos.paginationNext")}
                    aria-disabled={page >= totalPages}
                    tabIndex={page >= totalPages ? -1 : undefined}
                    className={page >= totalPages ? "pointer-events-none opacity-45" : undefined}
                    onClick={(e) => {
                      e.preventDefault();
                      if (page < totalPages) onPageChange(page + 1);
                    }}
                  />
                </PaginationItem>
              </PaginationContent>
            </Pagination>
          </>
        )}
      </div>
    </div>
  );
}
