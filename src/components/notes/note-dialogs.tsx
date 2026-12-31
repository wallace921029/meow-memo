import { memo, type ComponentProps } from "react";
import { useTranslation } from "react-i18next";
import dayjs from "dayjs";
import { AlertTriangle } from "lucide-react";
import type { AccessRole, Note, NoteGroup, NoteSummary, UserBrief } from "@/types/api";
import { CollaboratorsDialog } from "@/components/collaboration/collaborators-dialog";
import { NoteShareDialog } from "@/components/notes/note-share-dialog";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { GroupTree } from "@/components/ui/group-tree";
import { Input } from "@/components/ui/input";
import { NoteRevisionsDialog } from "@/components/wiki/note-revisions-dialog";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { requiredText } from "@/lib/validation";

function countNotes(group: NoteGroup): number {
  return group.children.reduce((sum, child) => sum + countNotes(child), group.note_count);
}

type ShareDialogProps = ComponentProps<typeof NoteShareDialog>;

export interface NoteConflict {
  currentVersion: number;
  updatedAt: string;
  lastEditedBy: UserBrief | null;
  latestNote: Note;
}

export type NoteDialogsActions = {
  closeMove: () => void;
  setMoveDestGroupId: (groupId: string) => void;
  confirmMove: () => void;
  closeRename: () => void;
  setRenameNoteTitle: (title: string) => void;
  confirmRename: () => void;
  setGroupDialogOpen: (open: boolean) => void;
  setGroupDialogName: (name: string) => void;
  submitGroup: () => void;
  closeDeleteGroup: () => void;
  deleteGroup: (group: NoteGroup) => void;
  closeShare: () => void;
  shareStatusChanged: NonNullable<ShareDialogProps["onShareStatusChanged"]>;
  noteCollaboratorsChanged: NonNullable<ShareDialogProps["onCollaboratorsChanged"]>;
  leftShare: NonNullable<ShareDialogProps["onLeftShare"]>;
  closeCollaborators: () => void;
  collaboratorsChanged: () => void;
  leftGroup: () => void;
  closeConflict: () => void;
  loadLatest: () => void;
  forceSave: () => void;
  setRevisionsOpen: (open: boolean) => void;
  restored: (note: Note) => void;
};

interface NoteDialogsProps {
  note: Note | null;
  readOnly: boolean;
  groups: NoteGroup[];
  moveNoteTarget: NoteSummary | null;
  moveDestGroupId: string;
  renameNoteTarget: NoteSummary | null;
  renameNoteTitle: string;
  groupDialogOpen: boolean;
  groupDialogMode: "create" | "rename";
  groupDialogParentId: string | null;
  groupDialogName: string;
  deleteGroupTarget: NoteGroup | null;
  shareDialogNote: { id: string; title: string; myRole?: AccessRole } | null;
  collabGroupTarget: NoteGroup | null;
  conflictState: NoteConflict | null;
  revisionsOpen: boolean;
  /** Must stay the same between renders, or every key renders all dialogs again. */
  actions: NoteDialogsActions;
}

/** Unmounts with its dialog, so that errors are gone when it opens again. */
function NameForm({
  id,
  label,
  placeholder,
  maxLength,
  value,
  onChange,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  id: string;
  label: string;
  placeholder?: string;
  maxLength: number;
  value: string;
  onChange: (value: string) => void;
  submitLabel: string;
  onSubmit: () => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const form = useValidation(z.object({ name: requiredText(maxLength) }), { name: value });

  return (
    <form
      noValidate
      className="flex min-h-0 flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (form.validate()) onSubmit();
      }}
    >
      <DialogBody>
        <Field {...form.group("name")}>
          <FieldLabel htmlFor={id}>{label}</FieldLabel>
          <Input
            id={id}
            autoFocus
            value={value}
            onChange={(e) => onChange(e.target.value)}
            placeholder={placeholder}
            className="rounded-xl"
            {...form.field("name")}
          />
          <FieldError {...form.error("name")} />
        </Field>
      </DialogBody>
      <DialogFooter>
        <Button type="button" variant="outline" className="rounded-xl" onClick={onCancel}>
          {t("common.cancel")}
        </Button>
        <Button type="submit" className="rounded-xl">
          {submitLabel}
        </Button>
      </DialogFooter>
    </form>
  );
}

/** The dialogs of the notes page, which are closed while a note is written. */
export const NoteDialogs = memo(function NoteDialogs({
  note,
  readOnly,
  groups,
  moveNoteTarget,
  moveDestGroupId,
  renameNoteTarget,
  renameNoteTitle,
  groupDialogOpen,
  groupDialogMode,
  groupDialogParentId,
  groupDialogName,
  deleteGroupTarget,
  shareDialogNote,
  collabGroupTarget,
  conflictState,
  revisionsOpen,
  actions,
}: NoteDialogsProps) {
  const { t } = useTranslation();

  return (
    <>
      {/* Move Note to Group Dialog (shadcn/ui Collapsible Tree) */}
      <Dialog
        open={Boolean(moveNoteTarget)}
        onOpenChange={(open) => !open && actions.closeMove()}
      >
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>{t("notes.moveDialogTitle")}</DialogTitle>
            <DialogDescription>
              {t("notes.moveDialogDesc", { title: moveNoteTarget?.title || "" })}
            </DialogDescription>
          </DialogHeader>
          <DialogBody>
            <GroupTree
              key={moveNoteTarget?.id || "move-tree"}
              groups={groups}
              selectedGroupId={moveDestGroupId}
              onSelect={actions.setMoveDestGroupId}
            />
          </DialogBody>
          <DialogFooter>
            <Button
              variant="outline"
              className="rounded-xl"
              onClick={() => actions.closeMove()}
            >
              {t("common.cancel")}
            </Button>
            <Button className="rounded-xl" onClick={() => actions.confirmMove()}>
              {t("notes.confirmMove")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Rename Note Dialog */}
      <Dialog
        open={Boolean(renameNoteTarget)}
        onOpenChange={(open) => !open && actions.closeRename()}
      >
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>{t("notes.renameDialogTitle")}</DialogTitle>
            <DialogDescription>{t("notes.renameDialogDesc")}</DialogDescription>
          </DialogHeader>
          <NameForm
            id="rename-note-input"
            label={t("notes.noteTitleLabel")}
            maxLength={255}
            value={renameNoteTitle}
            onChange={actions.setRenameNoteTitle}
            submitLabel={t("common.save")}
            onSubmit={actions.confirmRename}
            onCancel={actions.closeRename}
          />
        </DialogContent>
      </Dialog>

      {/* Group Create/Rename Dialog */}
      <Dialog open={groupDialogOpen} onOpenChange={actions.setGroupDialogOpen}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>
              {groupDialogMode === "create"
                ? t("notes.groupDialogCreateTitle")
                : t("notes.groupDialogRenameTitle")}
            </DialogTitle>
            <DialogDescription>
              {groupDialogMode === "create"
                ? groupDialogParentId
                  ? t("notes.groupDialogCreateSubDesc")
                  : t("notes.groupDialogCreateRootDesc")
                : t("notes.groupDialogRenameDesc")}
            </DialogDescription>
          </DialogHeader>
          <NameForm
            id="group-name"
            label={t("notes.groupNameLabel")}
            placeholder={t("notes.groupNamePlaceholder")}
            maxLength={120}
            value={groupDialogName}
            onChange={actions.setGroupDialogName}
            submitLabel={t("common.confirm")}
            onSubmit={actions.submitGroup}
            onCancel={() => actions.setGroupDialogOpen(false)}
          />
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={Boolean(deleteGroupTarget)}
        onOpenChange={(open) => !open && actions.closeDeleteGroup()}
        title={t("notes.deleteGroupTitle")}
        description={t("notes.deleteGroupDesc", {
          name: deleteGroupTarget?.name || "",
          count: deleteGroupTarget ? countNotes(deleteGroupTarget) : 0,
        })}
        confirmLabel={t("notes.confirmDelete")}
        destructive
        onConfirm={() => {
          if (deleteGroupTarget) actions.deleteGroup(deleteGroupTarget);
        }}
      />

      <NoteShareDialog
        open={Boolean(shareDialogNote)}
        onOpenChange={(open) => !open && actions.closeShare()}
        noteId={shareDialogNote?.id ?? null}
        noteTitle={shareDialogNote?.title ?? ""}
        myRole={shareDialogNote?.myRole ?? "owner"}
        onShareStatusChanged={actions.shareStatusChanged}
        onCollaboratorsChanged={actions.noteCollaboratorsChanged}
        onLeftShare={actions.leftShare}
      />

      <CollaboratorsDialog
        open={Boolean(collabGroupTarget)}
        onOpenChange={(open) => !open && actions.closeCollaborators()}
        resourceType="note_group"
        resourceId={collabGroupTarget?.id ?? null}
        resourceTitle={collabGroupTarget?.name ?? ""}
        onChanged={actions.collaboratorsChanged}
        onLeft={actions.leftGroup}
      />

      {/* Optimistic Locking Conflict Dialog */}
      <Dialog
        open={Boolean(conflictState)}
        onOpenChange={(open) => !open && actions.closeConflict()}
      >
        <DialogContent className="rounded-2xl sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-amber-600 dark:text-amber-400">
              <AlertTriangle className="size-4.5" />
              {t("collab.conflictTitle")}
            </DialogTitle>
            <DialogDescription className="text-xs leading-relaxed">
              {t("collab.conflictDesc", {
                name:
                  conflictState?.lastEditedBy?.display_name ?? t("collab.anotherCollaborator"),
                time: conflictState
                  ? dayjs(conflictState.updatedAt).format("YYYY-MM-DD HH:mm:ss")
                  : "",
              })}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2 sm:justify-end">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="rounded-xl text-xs"
              onClick={actions.loadLatest}
            >
              {t("collab.loadLatestBtn")}
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              className="rounded-xl text-xs"
              onClick={() => actions.forceSave()}
            >
              {t("collab.forceOverwriteBtn")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <NoteRevisionsDialog
        open={revisionsOpen}
        onOpenChange={actions.setRevisionsOpen}
        note={note}
        readOnly={readOnly}
        onRestored={actions.restored}
      />
    </>
  );
});
