import { useTranslation } from "react-i18next";
import { Users } from "lucide-react";
import type { ResourceCollaborators, ShareableResourceType } from "@/types/api";
import { useIsMobile } from "@/hooks/use-mobile";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { CollaboratorsPanel } from "@/components/collaboration/collaborators-panel";

interface CollaboratorsDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  resourceType: ShareableResourceType;
  resourceId: string | null;
  resourceTitle: string;
  onChanged?: (data: ResourceCollaborators) => void;
  onLeft?: () => void;
}

export function CollaboratorsDialog({
  open,
  onOpenChange,
  resourceType,
  resourceId,
  resourceTitle,
  onChanged,
  onLeft,
}: CollaboratorsDialogProps) {
  const { t } = useTranslation();
  const isMobile = useIsMobile();

  const panel = (
    <CollaboratorsPanel
      resourceType={resourceType}
      resourceId={resourceId}
      active={open}
      onChanged={onChanged}
      onLeft={() => {
        onOpenChange(false);
        onLeft?.();
      }}
    />
  );

  if (isMobile) {
    return (
      <Sheet open={open} onOpenChange={onOpenChange}>
        <SheetContent
          side="bottom"
          className="glass-popover flex max-h-[88dvh] flex-col gap-0 overflow-hidden rounded-t-[24px] border-t border-border/70 p-0"
        >
          {/* Mobile Bottom Sheet Grabber Pill */}
          <div className="flex shrink-0 justify-center pt-2.5 pb-1">
            <span className="h-1 w-10 rounded-full bg-muted-foreground/30" />
          </div>
          <SheetHeader className="shrink-0 border-b border-border/60 px-4 pt-1.5 pb-3 pr-11">
            <SheetTitle className="flex items-center gap-2 text-[15px] font-semibold">
              <Users className="size-4 shrink-0 text-primary" />
              <span className="truncate">{t("collab.dialogTitle")}</span>
            </SheetTitle>
            <SheetDescription className="truncate text-xs">
              {resourceTitle}
            </SheetDescription>
          </SheetHeader>
          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pt-4 pb-[calc(1.25rem+env(safe-area-inset-bottom))]">
            {panel}
          </div>
        </SheetContent>
      </Sheet>
    );
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="rounded-2xl sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Users className="size-4 text-primary" />
            <span className="truncate">{t("collab.dialogTitle")}</span>
          </DialogTitle>
          <DialogDescription className="truncate text-xs">
            {resourceTitle}
          </DialogDescription>
        </DialogHeader>

        <DialogBody>{panel}</DialogBody>
      </DialogContent>
    </Dialog>
  );
}
