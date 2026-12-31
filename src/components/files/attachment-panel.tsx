import { useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Globe, LoaderCircle, Paperclip, Plus, RefreshCw, X } from "lucide-react";
import { cn } from "cn";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTitle, PopoverTrigger } from "@/components/ui/popover";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { formatBytes, formatFileSizeLimit } from "@/lib/user-levels";
import type { FileAsset } from "@/types/api";
import { AttachmentList, DraftThumbnail } from "./attachment-list";
import type { useAttachments } from "./use-attachments";

interface PanelProps {
  attachments: ReturnType<typeof useAttachments>;
  readOnly?: boolean;
  shared?: boolean;
  onInsert?: (asset: FileAsset) => void;
}

export function NoteAttachments({ mobile, ...props }: PanelProps & { mobile: boolean }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const { progress, files, fromEditor } = props.attachments;
  const label = t("files.attachmentsTitle");
  const trigger = (
    <Button
      type="button"
      variant="ghost"
      size="icon-sm"
      title={files.length ? `${label} (${files.length})` : label}
      aria-label={label}
      className={cn(
        "rounded-xl aria-expanded:bg-primary/10 aria-expanded:text-primary",
        files.length ? "text-primary" : "text-muted-foreground",
      )}
    >
      {progress !== null && !fromEditor ? (
        <LoaderCircle className="size-4 animate-spin" />
      ) : (
        <Paperclip className="size-4" />
      )}
    </Button>
  );
  const panel = (
    <AttachmentPanel
      {...props}
      title={
        mobile ? (
          <SheetTitle className="text-base font-semibold">{label}</SheetTitle>
        ) : (
          <PopoverTitle className="text-sm font-semibold">{label}</PopoverTitle>
        )
      }
      onInsert={
        props.onInsert &&
        ((file) => {
          setOpen(false);
          props.onInsert?.(file);
        })
      }
    />
  );

  if (mobile) {
    return (
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetTrigger render={trigger} />
        <SheetContent
          side="bottom"
          className="glass-popover [&>button]:top-5.5 max-h-[80dvh] gap-0 rounded-t-3xl px-4 pb-[calc(1rem+env(safe-area-inset-bottom))]"
        >
          <span
            aria-hidden
            className="mx-auto my-2 h-1 w-9 shrink-0 rounded-full bg-foreground/15"
          />
          {panel}
        </SheetContent>
      </Sheet>
    );
  }

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger render={trigger} />
      <PopoverContent
        align="end"
        sideOffset={9}
        className="glass-popover max-h-[min(32rem,var(--available-height))] w-96 gap-0 rounded-[20px] p-4 ring-0"
      >
        {panel}
      </PopoverContent>
    </Popover>
  );
}

function UploadIcon() {
  return (
    <svg
      aria-hidden
      viewBox="0 0 44 44"
      fill="none"
      className="size-11 shrink-0 text-primary transition-transform group-hover:-translate-y-0.5"
    >
      <rect
        x="4"
        y="10"
        width="25"
        height="30"
        rx="5"
        transform="rotate(-13 4 10)"
        fill="currentColor"
        opacity=".16"
      />
      <g transform="rotate(8 25 23)">
        <path
          d="M12 11a5 5 0 0 1 5-5h12l9 9v19a5 5 0 0 1-5 5H17a5 5 0 0 1-5-5Z"
          fill="currentColor"
        />
        <path d="M29 6v6a3 3 0 0 0 3 3h6Z" fill="white" opacity=".55" />
        <path
          d="M25 31V19m-5 5 5-5 5 5"
          stroke="white"
          strokeWidth="2.3"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </g>
    </svg>
  );
}

export function AttachmentPanel({
  attachments,
  readOnly = false,
  shared,
  title,
  onInsert,
}: PanelProps & { title?: ReactNode }) {
  const { t } = useTranslation();
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const { files, drafts, progress, maxMb, loading, error } = attachments;
  const count = files.length + drafts.length;
  const note = Boolean(title);
  const uploading = progress !== null;
  const limit = maxMb && t("files.fileLimit", { size: formatFileSizeLimit(maxMb) });

  function select(files: FileList | null) {
    if (files?.length && !uploading && !readOnly) void attachments.add(files);
  }

  return (
    <div
      className={cn(
        "relative flex min-h-0 flex-col text-xs",
        dragging && "rounded-xl bg-primary/5 outline-2 outline-offset-4 outline-primary/50",
      )}
      onDragOver={(event) => {
        if (!event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        if (!readOnly && !uploading) setDragging(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
      }}
      onDrop={(event) => {
        event.preventDefault();
        setDragging(false);
        select(event.dataTransfer.files);
      }}
    >
      {!readOnly && (
        <input
          type="file"
          multiple
          hidden
          ref={input}
          onChange={(e) => {
            select(e.currentTarget.files);
            e.currentTarget.value = "";
          }}
        />
      )}
      <div
        className={cn(
          "flex shrink-0 items-center gap-2",
          note ? "mb-3 min-h-8 pr-9 md:pr-0" : "mb-2",
        )}
      >
        {title ?? (
          <span className="text-sm font-medium md:text-xs">{t("files.attachmentsTitle")}</span>
        )}
        {count > 0 && (
          <span className="text-[11px] tabular-nums text-muted-foreground">{count}</span>
        )}
        {uploading ? (
          <span
            className="ml-auto inline-flex items-center gap-1.5 font-medium tabular-nums text-primary"
            role="status"
          >
            <LoaderCircle className="size-3.5 animate-spin" />
            {progress}%
          </span>
        ) : (
          !readOnly &&
          count > 0 && (
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => input.current?.click()}
              title={limit || undefined}
              className="ml-auto h-8 rounded-[10px] bg-primary/9 px-2.5 text-xs font-medium text-primary hover:bg-primary/15 hover:text-primary"
            >
              <Plus className="size-3.5" />
              {t("files.uploadBtn")}
            </Button>
          )
        )}
      </div>
      {uploading && (
        <div className="mb-2 h-1 shrink-0 overflow-hidden rounded-full bg-primary/10">
          <div
            className="h-full rounded-full bg-primary transition-[width]"
            style={{ width: progress + "%" }}
          />
        </div>
      )}
      {error ? (
        <button
          type="button"
          onClick={attachments.reload}
          className="flex items-center justify-center gap-2 py-3 text-muted-foreground hover:text-primary"
        >
          <RefreshCw className="size-3.5" />
          {error}
        </button>
      ) : loading ? (
        <div
          className="h-16 animate-pulse rounded-xl bg-secondary/70"
          aria-label={t("common.loading")}
        />
      ) : count === 0 ? (
        readOnly ? (
          <p className="py-2 text-muted-foreground">{t("files.emptyAttachments")}</p>
        ) : (
          <button
            type="button"
            disabled={uploading}
            onClick={() => input.current?.click()}
            aria-label={t("files.uploadBtn")}
            className="group flex w-full items-center justify-center gap-3 rounded-2xl border border-dashed border-primary/25 bg-primary/[0.035] px-3 py-4 text-left transition-colors hover:border-primary/50 hover:bg-primary/[0.07] focus-visible:outline-primary"
          >
            <UploadIcon />
            <span className="flex min-w-0 flex-col gap-1">
              <span className="text-[13px] font-medium">
                <span className="text-primary">{t("files.choose")}</span>
                <span className="hidden text-muted-foreground md:inline">
                  {" "}
                  {t("files.dropzoneHint")}
                </span>
              </span>
              <span className="text-[11px] text-muted-foreground">
                {limit || t("files.pendingSaveUpload")}
              </span>
            </span>
          </button>
        )
      ) : (
        <div
          className={cn(
            "min-h-0 overflow-y-auto overscroll-contain",
            !note && "max-h-64 rounded-2xl border border-border/70 bg-card/65 px-3",
          )}
        >
          {drafts.map((file, i) => (
            <div
              key={i}
              className="flex items-center gap-3 border-b border-border/50 py-2.5 last:border-0"
            >
              <DraftThumbnail file={file} />
              <div className="min-w-0 flex-1">
                <div className="truncate text-[13px] font-medium" title={file.name}>
                  {file.name}
                </div>
                <div className="mt-1 text-[11px] text-muted-foreground">
                  {formatBytes(file.size)} · {t("files.pendingSaveUpload")}
                </div>
              </div>
              <Button
                type="button"
                size="icon"
                variant="ghost"
                disabled={uploading || readOnly}
                className="text-muted-foreground hover:text-destructive"
                aria-label={t("common.delete")}
                onClick={() => attachments.removeDraft(i)}
              >
                <X />
              </Button>
            </div>
          ))}
          {files.length > 0 && (
            <AttachmentList
              files={files}
              onInsert={readOnly ? undefined : onInsert}
              onDeleted={readOnly ? undefined : attachments.reload}
            />
          )}
        </div>
      )}
      {note && !readOnly && (shared || onInsert) && (
        <div className="mt-3 flex shrink-0 items-center gap-1.5 border-t border-border/60 pt-3 text-[11.5px] leading-relaxed text-muted-foreground">
          {shared ? (
            <>
              <Globe className="size-3.5 shrink-0" />
              {t("files.sharedHint")}
            </>
          ) : (
            t("files.noteHint")
          )}
        </div>
      )}
    </div>
  );
}
