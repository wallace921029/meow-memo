import { memo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { motion } from "motion/react";
import {
  ArrowLeft,
  Columns2,
  Download,
  Edit3,
  Eye,
  Folder,
  FolderInput,
  History,
  ImagePlus,
  ListTree,
  LoaderCircle,
  MoreHorizontal,
  Pin,
  PinOff,
  Save,
  Share2,
  SlidersHorizontal,
  Trash2,
  Users,
} from "lucide-react";
import { SPRING_SNAPPY } from "@/lib/motion";
import type { FileAsset, Note } from "@/types/api";
import { NoteAttachments } from "@/components/files/attachment-panel";
import type { useAttachments } from "@/components/files/use-attachments";
import { SidebarExpandLogoButton } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";
import { CatAvatar } from "@/components/ui/cat-avatar";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { EmbeddingBadge } from "@/components/ui/embedding-badge";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { TruncatedText } from "@/components/ui/truncated-tooltip";
import { useIsMobile } from "@/hooks/use-mobile";

export type EditorViewMode = "edit" | "split" | "preview";

export type NoteHeaderActions = {
  back: () => void;
  save: () => void;
  editTitle: (title: string) => void;
  togglePin: () => void;
  move: () => void;
  share: () => void;
  exportNote: () => void;
  deleteNote: () => void;
  openRevisions: () => void;
  setViewMode: (mode: EditorViewMode) => void;
  toggleMeta: () => void;
  toggleOutline: () => void;
  uploadToEditor: (files: FileList) => void;
  insertAttachment: (file: FileAsset) => void;
};

interface NoteHeaderProps {
  note: Note | null;
  title: string;
  /** Shown while the title is empty. */
  derivedTitle: string;
  groupTrail: string[];
  attachments: ReturnType<typeof useAttachments>;
  isPinned: boolean;
  readOnly: boolean;
  dirty: boolean;
  saving: boolean;
  statusMsg: string | null;
  viewMode: EditorViewMode;
  metaExpanded: boolean;
  outlineOpen: boolean;
  /** Must stay the same between renders, or every key renders the header again. */
  actions: NoteHeaderActions;
}

/** Title, view switcher and actions of the open note. */
export const NoteHeader = memo(function NoteHeader({
  note,
  title,
  derivedTitle,
  groupTrail,
  attachments,
  isPinned,
  readOnly,
  dirty,
  saving,
  statusMsg,
  viewMode,
  metaExpanded,
  outlineOpen,
  actions,
}: NoteHeaderProps) {
  const { t } = useTranslation();
  const isMobile = useIsMobile();
  const imageInput = useRef<HTMLInputElement>(null);
  const titleInputRef = useRef<HTMLInputElement | null>(null);
  const [titleTooltipOpen, setTitleTooltipOpen] = useState(false);

  const canDelete =
    note?.my_role === "owner" ||
    (note?.my_role === "editor" && Boolean(note?.group_id));

  const isActiveNoteShared = Boolean(
    note?.is_shared ||
      note?.is_shared_with_me ||
      (note?.collaborator_count ?? 0) > 0,
  );

  /** Actions of the open note, the same on mobile and desktop. */
  const noteMenu = (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={t("notes.moreNoteActions")}
        className="flex size-8 shrink-0 items-center justify-center rounded-xl text-muted-foreground transition-colors outline-none hover:bg-foreground/[0.06] hover:text-foreground"
      >
        <MoreHorizontal className="size-4" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-44">
        {!readOnly && (
          <DropdownMenuItem onClick={actions.togglePin}>
            {isPinned ? <PinOff className="size-3.5 text-primary" /> : <Pin className="size-3.5" />}
            {isPinned ? t("notes.unpinNote") : t("notes.pinNote")}
          </DropdownMenuItem>
        )}
        {note?.my_role === "owner" && (
          <DropdownMenuItem onClick={actions.move}>
            <FolderInput className="size-3.5" />
            {t("notes.moveToGroupMenu")}
          </DropdownMenuItem>
        )}
        <DropdownMenuItem onClick={actions.share}>
          <Share2 className={`size-3.5 ${isActiveNoteShared ? "text-primary" : ""}`} />
          {t("notes.shareNote")}
        </DropdownMenuItem>
        <DropdownMenuItem onClick={actions.exportNote}>
          <Download className="size-3.5" />
          {t("notes.exportMd")}
        </DropdownMenuItem>
        {canDelete && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuItem variant="destructive" onClick={actions.deleteNote}>
              <Trash2 className="size-3.5" />
              {t("notes.moveToTrash")}
            </DropdownMenuItem>
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );

  const attachmentButton = note && (
    <>
      {!readOnly && viewMode !== "preview" && (
        <>
          <input
            ref={imageInput}
            type="file"
            hidden
            multiple
            accept="image/png,image/jpeg,image/gif,image/webp,image/avif,image/bmp,image/x-icon"
            onChange={({ currentTarget }) => {
              if (currentTarget.files?.length) actions.uploadToEditor(currentTarget.files);
              currentTarget.value = "";
            }}
          />
          <SimpleTooltip content={t("files.insertImage")} side="bottom">
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              className="shrink-0 rounded-xl text-muted-foreground"
              aria-label={t("files.insertImage")}
              disabled={attachments.progress !== null}
              onClick={() => imageInput.current?.click()}
            >
              {attachments.fromEditor ? (
                <LoaderCircle className="size-4 animate-spin" />
              ) : (
                <ImagePlus className="size-4" />
              )}
            </Button>
          </SimpleTooltip>
        </>
      )}
      <NoteAttachments
        key={note.id}
        mobile={isMobile}
        attachments={attachments}
        shared={note.is_shared}
        readOnly={readOnly}
        onInsert={viewMode === "preview" ? undefined : actions.insertAttachment}
      />
    </>
  );

  return (
    <>
      {/* Mobile Dedicated Two-Row Header (Prevents Compression & Button Overlap) */}
      <div className="flex shrink-0 flex-col border-b border-border/60 md:hidden">
        {/* Mobile Row 1: Navigation + Mode Switcher + Compact Actions */}
        <div className="flex h-11 items-center justify-between gap-1.5 px-3">
          <Button
            variant="ghost"
            size="sm"
            className="-ml-1.5 h-8 shrink-0 gap-1 rounded-xl px-2 text-xs font-medium text-muted-foreground hover:text-foreground"
            onClick={actions.back}
          >
            <ArrowLeft className="size-4" />
            <span>{t("notes.backToDirectory")}</span>
          </Button>

          <div className="flex shrink-0 items-center gap-1">
            {/* Mobile Edit / Preview Switcher */}
            <div className="glass-pill flex rounded-[10px] p-0.5">
              {(
                [
                  { id: "edit", label: t("notes.viewEdit"), icon: Edit3 },
                  { id: "preview", label: t("notes.viewPreview"), icon: Eye },
                ] as const
              ).map(({ id, label, icon: Icon }) => {
                const active =
                  id === "edit"
                    ? viewMode === "edit" || viewMode === "split"
                    : viewMode === id;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => actions.setViewMode(id)}
                    className={`relative inline-flex items-center gap-1 rounded-[7px] px-2 py-1 text-[11.5px] font-medium transition-colors ${
                      active ? "text-foreground" : "text-muted-foreground"
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="notes-view-mode-pill-mobile"
                        transition={SPRING_SNAPPY}
                        className="glass-active-row absolute inset-0 rounded-[7px]"
                      />
                    )}
                    <Icon className="relative z-10 size-3" />
                    <span className="relative z-10">{label}</span>
                  </button>
                );
              })}
            </div>

            {/* Mobile Meta Toggle */}
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={metaExpanded ? t("notes.metaHide") : t("notes.metaShow")}
              className={`size-8 shrink-0 rounded-xl transition-colors ${
                metaExpanded
                  ? "bg-accent text-accent-foreground hover:bg-accent/80"
                  : "text-muted-foreground hover:text-foreground"
              }`}
              onClick={actions.toggleMeta}
            >
              <SlidersHorizontal className="size-3.5" />
            </Button>

            {noteMenu}

            {/* Mobile Primary Save Action */}
            {!readOnly && (
              <Button
                size="sm"
                className="h-8 shrink-0 rounded-[10px] px-2.5 text-xs"
                disabled={saving || attachments.progress !== null || !dirty}
                onClick={actions.save}
              >
                <Save className="size-3.5" />
                <span>
                  {saving
                    ? t("common.saving")
                    : dirty
                      ? t("common.save")
                      : t("common.saved")}
                </span>
              </Button>
            )}
          </div>
        </div>

        {/* Mobile Row 2: Dedicated Full-Width Group Breadcrumb + Editable Title */}
        <div className="flex flex-col gap-0.5 px-3.5 pt-0.5 pb-2.5">
          {groupTrail.length > 0 && (
            <button
              type="button"
              onClick={() => {
                if (note) actions.move();
              }}
              className="inline-flex max-w-full items-center gap-1 self-start rounded-md px-1 py-0.5 text-[11px] text-muted-foreground transition-colors hover:bg-foreground/[0.045] hover:text-foreground"
            >
              <Folder className="size-3 shrink-0 text-primary/75" />
              <span className="truncate">{groupTrail.join(" / ")}</span>
            </button>
          )}

          <div className="flex min-w-0 items-center gap-2">
            <span
              className={`size-2 shrink-0 rounded-full ${
                saving
                  ? "animate-pulse bg-primary"
                  : dirty
                    ? "bg-amber-400"
                    : "bg-emerald-500"
              }`}
            />
            <input
              value={title}
              onChange={(e) => actions.editTitle(e.target.value)}
              placeholder={derivedTitle || t("notes.untitledPlaceholder")}
              className="min-w-0 flex-1 rounded-lg bg-transparent py-0.5 text-[15px] leading-snug font-semibold text-foreground transition-colors outline-none placeholder:font-normal placeholder:text-muted-foreground/55 focus:bg-secondary/80 focus:px-2"
            />
            <EmbeddingBadge status={note?.embedding_status} side="bottom" />
            {isMobile && (
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={t("wiki.revisionsTitle")}
                className="rounded-xl text-muted-foreground"
                onClick={actions.openRevisions}
              >
                <History className="size-4" />
              </Button>
            )}
            {isMobile && attachmentButton}
          </div>
        </div>
      </div>

      {/* Desktop Ultra-Clean Single-Row Sheet Top Bar */}
      <div className="@container/toolbar hidden h-12.5 shrink-0 items-center justify-between gap-2 border-b border-border/60 px-3 md:flex lg:px-5">
        <div className="flex min-w-0 flex-1 items-center gap-1.5">
          {/* Collapsed Sidebar Mini Logo -> Hover to Expand */}
          <SidebarExpandLogoButton />

          {/* Editable File Breadcrumb Path: Group / [Editable Note Title] */}
          <div className="flex min-w-0 flex-1 items-center gap-1.5 text-xs">
            <SimpleTooltip
              content={
                saving
                  ? t("common.saving")
                  : dirty
                    ? t("notes.unsavedHint")
                    : statusMsg || t("common.saved")
              }
              side="bottom"
            >
              <span
                className={`size-1.75 shrink-0 rounded-full ${
                  saving
                    ? "animate-pulse bg-primary"
                    : dirty
                      ? "bg-amber-400"
                      : "bg-emerald-500"
                }`}
              />
            </SimpleTooltip>
            <div className="flex min-w-0 flex-1 items-center gap-1">
              {groupTrail.map((seg, idx) => (
                <span
                  key={`${seg}-${idx}`}
                  className="hidden min-w-0 items-center gap-1 text-muted-foreground @4xl/toolbar:inline-flex"
                >
                  <TruncatedText text={seg} side="bottom" className="max-w-28" />
                  <span className="text-muted-foreground/45">/</span>
                </span>
              ))}
              <Tooltip
                open={titleTooltipOpen}
                onOpenChange={(nextOpen) => {
                  if (!nextOpen) {
                    setTitleTooltipOpen(false);
                    return;
                  }
                  const el = titleInputRef.current;
                  const displayTitle = title || derivedTitle;
                  if (el && displayTitle && el.scrollWidth > el.clientWidth + 1) {
                    setTitleTooltipOpen(true);
                  } else {
                    setTitleTooltipOpen(false);
                  }
                }}
              >
                <TooltipTrigger
                  render={
                    <input
                      ref={titleInputRef}
                      value={title}
                      onChange={(e) => {
                        actions.editTitle(e.target.value);
                        setTitleTooltipOpen(false);
                      }}
                      placeholder={
                        derivedTitle || t("notes.untitledPlaceholder")
                      }
                      className="min-w-16 flex-1 truncate rounded-lg bg-transparent px-1.5 py-0.5 text-sm font-semibold text-foreground transition-colors outline-none placeholder:font-normal placeholder:text-muted-foreground/55 hover:bg-foreground/[0.045] focus:bg-secondary"
                    />
                  }
                />
                <TooltipContent side="bottom" sideOffset={6} className="max-w-sm break-words">
                  {title || derivedTitle}
                </TooltipContent>
              </Tooltip>
            </div>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-0.5 @xl/toolbar:gap-1.5">
          {/* Markdown View Mode Switcher */}
          <div className="glass-pill flex rounded-[11px] p-0.5">
            {(
              [
                { id: "edit", label: t("notes.viewEdit"), icon: Edit3 },
                { id: "split", label: t("notes.viewSplit"), icon: Columns2 },
                { id: "preview", label: t("notes.viewPreview"), icon: Eye },
              ] as const
            ).map(({ id, label, icon: Icon }) => {
              const active = viewMode === id;
              return (
                <button
                  key={id}
                  type="button"
                  aria-label={label}
                  title={label}
                  aria-pressed={active}
                  onClick={() => actions.setViewMode(id)}
                  className={`relative inline-flex items-center gap-1 rounded-[8px] px-2 py-1 @2xl/toolbar:px-2.5 text-[11.5px] font-medium transition-colors ${
                    active ? "text-foreground" : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="notes-view-mode-pill-desktop"
                      transition={SPRING_SNAPPY}
                      className="glass-active-row absolute inset-0 rounded-[8px]"
                    />
                  )}
                  <Icon className="relative z-10 size-3" />
                  <span className="relative z-10 hidden @2xl/toolbar:inline">{label}</span>
                </button>
              );
            })}
          </div>

          {viewMode === "preview" && (
            <SimpleTooltip
              content={outlineOpen ? t("notes.outlineHide") : t("notes.outlineShow")}
              side="bottom"
            >
              <Button
                variant="ghost"
                size="sm"
                className={`inline-flex h-7.5 rounded-[9px] px-2 text-xs @3xl/toolbar:px-2.5 transition-colors ${
                  outlineOpen
                    ? "bg-accent text-accent-foreground hover:bg-accent/80"
                    : "text-muted-foreground hover:text-foreground"
                }`}
                onClick={actions.toggleOutline}
              >
                <ListTree className="size-3.5" />
                <span className="hidden @3xl/toolbar:inline">{t("notes.outlineTitle")}</span>
              </Button>
            </SimpleTooltip>
          )}

          <EmbeddingBadge status={note?.embedding_status} side="bottom" />

          <SimpleTooltip content={t("wiki.revisionsTitle")} side="bottom">
            <Button
              variant="ghost"
              size="sm"
              aria-label={t("wiki.revisionsTitle")}
              className="h-7.5 rounded-[9px] px-2 text-xs text-muted-foreground transition-colors hover:text-foreground"
              onClick={actions.openRevisions}
            >
              <History className="size-3.5" />
            </Button>
          </SimpleTooltip>

          <SimpleTooltip
            content={metaExpanded ? t("notes.metaHide") : t("notes.metaShow")}
            side="bottom"
          >
            <Button
              variant="ghost"
              size="sm"
              aria-label={metaExpanded ? t("notes.metaHide") : t("notes.metaShow")}
              className={`h-7.5 rounded-[9px] px-2 text-xs transition-colors ${
                metaExpanded
                  ? "bg-accent text-accent-foreground hover:bg-accent/80"
                  : "text-muted-foreground hover:text-foreground"
              }`}
              onClick={actions.toggleMeta}
            >
              <SlidersHorizontal className="size-3.5" />
            </Button>
          </SimpleTooltip>

          {!isMobile && attachmentButton}
          {noteMenu}
          {readOnly ? (
            <span className="inline-flex h-7.5 items-center gap-1 rounded-[9px] bg-secondary px-2.5 text-xs font-medium text-muted-foreground">
              <Eye className="size-3.5" />
              {t("collab.readOnlyBadge")}
            </span>
          ) : (
            <Button
              size="sm"
              aria-label={dirty ? t("common.save") : t("common.saved")}
              className="h-8 shrink-0 rounded-[10px] px-2 text-xs @xl/toolbar:px-3"
              disabled={saving || attachments.progress !== null || !dirty}
              onClick={actions.save}
            >
              <Save className="size-3.5" />
              <span className="hidden @xl/toolbar:inline">{dirty ? t("common.save") : t("common.saved")}</span>
            </Button>
          )}
        </div>
      </div>

      {/* Collaboration Attribution Strip (shown when shared with friends) */}
      {note &&
        (note.is_shared_with_me || (note.collaborator_count ?? 0) > 0) && (
          <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border/50 bg-primary/[0.045] px-4 py-1.5 text-[11.5px] md:px-5">
            <div className="flex min-w-0 flex-wrap items-center gap-2 text-muted-foreground">
              <span className="inline-flex items-center gap-1 font-medium text-primary">
                <Users className="size-3.5" />
                {note.is_shared_with_me && note.owner
                  ? t("collab.sharedByShort", { name: note.owner.display_name })
                  : t("collab.collaboratingTooltip", {
                      count: note.collaborator_count ?? 0,
                    })}
              </span>
              {note.is_shared_with_me && (
                <span className="rounded-full bg-background/80 px-2 py-0.5 text-[10.5px] font-medium text-foreground">
                  {note.my_role === "viewer"
                    ? t("collab.roleViewer")
                    : t("collab.roleEditor")}
                </span>
              )}
              {note.last_edited_by && (
                <span className="inline-flex items-center gap-1.5">
                  <CatAvatar
                    preset={note.last_edited_by.avatar}
                    className="size-4 shrink-0"
                  />
                  <span>
                    {t("collab.lastEditedBy", {
                      name: note.last_edited_by.display_name,
                      time: dayjs(note.updated_at).format("MM-DD HH:mm"),
                    })}
                  </span>
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={actions.share}
              className="shrink-0 text-[11px] font-medium text-primary hover:underline"
            >
              {t("collab.manageMembersBtn")}
            </button>
          </div>
        )}
    </>
  );
});
