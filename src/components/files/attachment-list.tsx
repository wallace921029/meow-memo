import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import {
  ArrowDownToLine,
  ChevronLeft,
  ChevronRight,
  Download,
  Ellipsis,
  Trash2,
} from "lucide-react";
import { cn } from "cn";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { toast } from "@/components/ui/toast";
import { useAuth } from "@/context/auth-context";
import { getApiError } from "@/lib/api";
import { deleteFileAsset } from "@/lib/files";
import { formatBytes } from "@/lib/user-levels";
import type { FileAsset, PublicShareAttachment } from "@/types/api";

type Attachment = FileAsset | PublicShareAttachment;

function previewUrl(file: Attachment) {
  return "signed_url" in file ? file.signed_url : file.url;
}

function DocumentIcon({ name }: { name: string }) {
  const ext = name.match(/\.([a-z0-9]{1,4})$/i)?.[1].toUpperCase() ?? "FILE";
  const color = /^(PDF|PPTX?)$/.test(ext)
    ? "text-rose-500"
    : /^(CSV|XLSX?|ODS)$/.test(ext)
      ? "text-emerald-600 dark:text-emerald-400"
      : /^(ZIP|GZ|7Z|TAR|RAR)$/.test(ext)
        ? "text-amber-600 dark:text-amber-400"
        : /^(DOCX?|TXT|MD|RTF)$/.test(ext)
          ? "text-blue-500"
          : "text-primary";
  return (
    <svg viewBox="0 0 40 40" aria-hidden className={cn("size-10 shrink-0", color)}>
      <path
        d="M6 6a4 4 0 0 1 4-4h13l11 11v21a4 4 0 0 1-4 4H10a4 4 0 0 1-4-4Z"
        fill="currentColor"
        fillOpacity=".12"
      />
      <path d="M23 2v8a3 3 0 0 0 3 3h8Z" fill="currentColor" opacity=".32" />
      <rect x="3" y="19" width="30" height="14" rx="4" fill="currentColor" />
      <text x="18" y="29" fill="white" textAnchor="middle" fontSize="8.5" fontWeight="700">
        {ext}
      </text>
    </svg>
  );
}

export function DraftThumbnail({ file }: { file: File }) {
  const image = useRef<HTMLImageElement>(null);
  useEffect(() => {
    if (!image.current) return;
    const url = URL.createObjectURL(file);
    image.current.src = url;
    return () => URL.revokeObjectURL(url);
  }, [file]);
  return file.type.startsWith("image/") ? (
    <img ref={image} alt="" className="size-10 shrink-0 rounded-[10px] object-cover" />
  ) : (
    <DocumentIcon name={file.name} />
  );
}

export function AttachmentList({
  files,
  onInsert,
  onDeleted,
  manager = false,
}: {
  files: Attachment[];
  onInsert?: (asset: FileAsset) => void;
  onDeleted?: () => void;
  manager?: boolean;
}) {
  const { t } = useTranslation();
  const { user, refreshMe } = useAuth();
  const [previewId, setPreviewId] = useState<string | null>(null);
  const [target, setTarget] = useState<FileAsset | null>(null);
  const [deleting, setDeleting] = useState(false);
  const images = files.filter((file) => file.is_image);
  const index = images.findIndex((file) => file.id === previewId);
  const preview = images[index];

  async function remove() {
    if (!target || deleting) return;
    setDeleting(true);
    try {
      await deleteFileAsset(target.id);
      toast.add({ title: t("files.deletedToast"), type: "success" });
      onDeleted?.();
      void refreshMe();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setDeleting(false);
    }
  }

  function step(delta: number) {
    setPreviewId(images[(index + delta + images.length) % images.length].id);
  }

  return (
    <>
      <ul
        className={cn(
          "divide-y divide-border/55",
          manager && "rounded-2xl border border-border/65 bg-card/70 px-3.5",
        )}
      >
        {files.map((file) => {
          const asset = "signed_url" in file ? file : null;
          const name = file.original_filename;
          const pdf = file.mime_type === "application/pdf";
          const editable = onDeleted && asset?.can_delete;
          const uploader = asset?.uploaded_by_user_id === user?.id ? null : asset?.uploader;
          const linkClass =
            "flex min-w-0 flex-1 items-center gap-3 rounded-lg text-left transition-colors hover:text-primary focus-visible:outline-primary";
          const details = (
            <>
              {file.is_image ? (
                <img
                  src={previewUrl(file)}
                  alt=""
                  loading="lazy"
                  className="size-10 shrink-0 rounded-[10px] bg-secondary object-cover ring-1 ring-border/50"
                />
              ) : (
                <DocumentIcon name={name} />
              )}
              <span className="flex min-w-0 flex-col gap-1">
                <span className="truncate text-[13px] font-medium leading-4">{name}</span>
                <span className="flex min-w-0 items-center gap-1.5 text-[11px] leading-4 text-muted-foreground">
                  <span className="shrink-0 tabular-nums">{formatBytes(file.size_bytes)}</span>
                  {manager && asset?.resource_type === "note" && (
                    <span className="shrink-0">
                      · {t(`files.placement.${asset.placement}`)}
                    </span>
                  )}
                  {manager && asset?.resource_type ? (
                    <span className="truncate" title={asset.resource_title ?? ""}>
                      · {t(`files.${asset.resource_type}`)} {asset.resource_title}
                    </span>
                  ) : (
                    uploader && <span className="truncate">· {uploader.display_name}</span>
                  )}
                </span>
              </span>
            </>
          );
          return (
            <li key={file.id} className="flex min-w-0 items-center gap-2 py-2.5 text-xs">
              {file.is_image ? (
                <button
                  type="button"
                  title={name}
                  aria-label={name}
                  className={linkClass}
                  onClick={() => setPreviewId(file.id)}
                >
                  {details}
                </button>
              ) : (
                <a
                  className={linkClass}
                  title={name}
                  aria-label={name}
                  href={pdf ? previewUrl(file) : file.download_url}
                  download={pdf ? undefined : name}
                  target={pdf ? "_blank" : undefined}
                  rel="noreferrer"
                >
                  {details}
                </a>
              )}
              {manager && asset && (
                <span className="hidden text-[11px] tabular-nums text-muted-foreground sm:block">
                  {dayjs(asset.created_at).format("YYYY-MM-DD HH:mm")}
                </span>
              )}
              <div className="flex shrink-0 items-center gap-0.5 text-muted-foreground">
                {onInsert && asset && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    title={t("files.insertIntoNote")}
                    aria-label={t("files.insertIntoNote")}
                    onClick={() => onInsert(asset)}
                    className="h-8 px-2 text-xs text-primary hover:bg-primary/10 hover:text-primary"
                  >
                    <ArrowDownToLine className="size-3.5" />
                    {t("files.insert")}
                  </Button>
                )}
                {editable && !manager ? (
                  <DropdownMenu>
                    <DropdownMenuTrigger
                      type="button"
                      aria-label={t("files.actions", { name })}
                      className="grid size-8 place-items-center rounded-lg hover:bg-secondary hover:text-foreground data-popup-open:bg-secondary"
                    >
                      <Ellipsis className="size-4.5" />
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="end" className="w-36">
                      <DropdownMenuItem
                        className="h-9 gap-2 rounded-lg px-2 text-[13px]"
                        render={<a href={file.download_url} download={name} />}
                      >
                        <Download />
                        {t("files.download")}
                      </DropdownMenuItem>
                      <DropdownMenuSeparator />
                      <DropdownMenuItem
                        variant="destructive"
                        disabled={deleting}
                        className="h-9 gap-2 rounded-lg px-2 text-[13px]"
                        onClick={() => setTarget(asset)}
                      >
                        <Trash2 />
                        {t("common.delete")}
                      </DropdownMenuItem>
                    </DropdownMenuContent>
                  </DropdownMenu>
                ) : (
                  <>
                    <a
                      href={file.download_url}
                      download={name}
                      title={t("files.download")}
                      aria-label={t("files.download")}
                      className="grid size-8 place-items-center rounded-lg hover:bg-accent hover:text-foreground"
                    >
                      <Download className="size-4" />
                    </a>
                    {editable && (
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        disabled={deleting}
                        aria-label={t("common.delete")}
                        title={t("common.delete")}
                        className="hover:bg-destructive/10 hover:text-destructive"
                        onClick={() => setTarget(asset)}
                      >
                        <Trash2 className="size-4" />
                      </Button>
                    )}
                  </>
                )}
              </div>
            </li>
          );
        })}
      </ul>

      <Dialog open={Boolean(preview)} onOpenChange={(open) => !open && setPreviewId(null)}>
        {preview && (
          <DialogContent
            className="max-h-[95dvh] gap-3 rounded-3xl sm:max-w-3xl [&>button]:right-4 [&>button]:top-4.5"
            onKeyDown={(e) => {
              if (e.key === "ArrowLeft") step(-1);
              if (e.key === "ArrowRight") step(1);
            }}
          >
            <div className="flex min-w-0 shrink-0 items-center gap-3 pr-9">
              <DialogTitle
                className="min-w-0 flex-1 truncate text-sm"
                title={preview.original_filename}
              >
                {preview.original_filename}
              </DialogTitle>
              <a
                href={preview.download_url}
                download={preview.original_filename}
                className="inline-flex h-8 items-center gap-1.5 rounded-xl bg-primary/10 px-2.5 text-xs font-medium text-primary hover:bg-primary/15"
              >
                <Download className="size-3.5" />
                {t("files.download")}
              </a>
            </div>
            <div className="grid min-h-[25dvh] flex-auto place-items-center overflow-hidden rounded-2xl bg-foreground/[0.045]">
              <img
                src={previewUrl(preview)}
                alt={preview.original_filename}
                className="max-h-[min(65dvh,calc(95dvh-7.75rem))] max-w-full object-contain"
              />
            </div>
            <div className="flex min-w-0 shrink-0 items-center justify-between gap-2 text-xs text-muted-foreground">
              <span className="truncate">
                {preview.mime_type.split("/")[1].toUpperCase()} · {formatBytes(preview.size_bytes)}
              </span>
              {images.length > 1 && (
                <div className="flex shrink-0 items-center gap-2 tabular-nums">
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    aria-label={t("files.previousImage")}
                    onClick={() => step(-1)}
                  >
                    <ChevronLeft />
                  </Button>
                  {index + 1} / {images.length}
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    aria-label={t("files.nextImage")}
                    onClick={() => step(1)}
                  >
                    <ChevronRight />
                  </Button>
                </div>
              )}
            </div>
          </DialogContent>
        )}
      </Dialog>
      {onDeleted && (
        <ConfirmDialog
          open={Boolean(target)}
          onOpenChange={(open) => !open && setTarget(null)}
          title={t("files.deleteConfirmTitle")}
          description={t("files.deleteConfirmDesc", { name: target?.original_filename ?? "" })}
          confirmLabel={t("common.delete")}
          destructive
          onConfirm={remove}
        />
      )}
    </>
  );
}
