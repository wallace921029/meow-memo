import { useTranslation } from "react-i18next";
import { AlertCircle, RotateCw } from "lucide-react";
import type { KnowledgeDocument } from "@/types/api";
import { useIsMobile } from "@/hooks/use-mobile";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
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

export function FailedReasonModal({
  document,
  retrying,
  onClose,
  onRetry,
  onOpenSource,
}: {
  document: KnowledgeDocument | null;
  retrying?: boolean;
  onClose: () => void;
  onRetry: (document: KnowledgeDocument) => void;
  onOpenSource?: (document: KnowledgeDocument) => void;
}) {
  const { t } = useTranslation();
  const isMobile = useIsMobile();
  const open = Boolean(document);
  const canOpenSource = Boolean(
    onOpenSource && document && (document.file || document.source_url),
  );

  const reasonBox = (
    <div className="rounded-2xl border border-destructive/20 bg-destructive/[0.06] px-3.5 py-3 text-xs leading-5 break-words text-destructive">
      {document?.error || t("knowledge.statusFailed")}
    </div>
  );

  const actions = (
    <>
      {document && (
        <Button
          size="sm"
          className={isMobile ? "flex-1 rounded-xl" : "rounded-xl"}
          disabled={retrying}
          onClick={() => onRetry(document)}
        >
          <RotateCw className={`size-3.5 ${retrying ? "animate-spin" : ""}`} />
          {t("knowledge.retry")}
        </Button>
      )}
      {canOpenSource && document && (
        <Button
          size="sm"
          variant="outline"
          className={isMobile ? "flex-1 rounded-xl" : "rounded-xl"}
          onClick={() => onOpenSource!(document)}
        >
          {t(document.file ? "knowledge.viewSource" : "knowledge.openSource")}
        </Button>
      )}
    </>
  );

  if (isMobile) {
    return (
      <Sheet open={open} onOpenChange={(next) => !next && onClose()}>
        <SheetContent
          side="bottom"
          className="gap-0 rounded-t-[24px] p-0 pb-[calc(env(safe-area-inset-bottom)+16px)]"
        >
          <div className="flex justify-center pt-2.5 pb-1">
            <span className="h-1 w-9 rounded-full bg-foreground/15" />
          </div>
          <SheetHeader className="px-5 pt-2 pb-3 text-left">
            <SheetTitle className="flex items-center gap-2 text-base font-bold text-destructive">
              <AlertCircle className="size-4.5 shrink-0" />
              {t("knowledge.statusFailed")}
            </SheetTitle>
            <SheetDescription className="truncate text-xs">{document?.title}</SheetDescription>
          </SheetHeader>
          <div className="px-5 pb-4">{reasonBox}</div>
          <div className="flex items-center gap-2.5 border-t border-border/60 px-5 pt-3">
            {actions}
          </div>
        </SheetContent>
      </Sheet>
    );
  }

  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="rounded-2xl sm:max-w-sm">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-destructive">
            <AlertCircle className="size-4 shrink-0" />
            {t("knowledge.statusFailed")}
          </DialogTitle>
          <DialogDescription className="truncate text-xs">{document?.title}</DialogDescription>
        </DialogHeader>
        <DialogBody>{reasonBox}</DialogBody>
        <DialogFooter>{actions}</DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
