import { createContext, useContext, type ComponentProps, type ReactNode } from "react";
import { cn } from "cn";
import { useIsMobile } from "@/hooks/use-mobile";
import {
  Dialog,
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

export type MobileModalVariant = "sheet" | "fullscreen";

interface ResponsiveModalCtx {
  isMobile: boolean;
  mobileVariant: MobileModalVariant;
}

const ModalContext = createContext<ResponsiveModalCtx>({
  isMobile: false,
  mobileVariant: "sheet",
});

interface ResponsiveModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  mobileVariant?: MobileModalVariant;
  desktopClassName?: string;
  mobileClassName?: string;
  showCloseButton?: boolean;
  children: ReactNode;
}

export function ResponsiveModal({
  open,
  onOpenChange,
  mobileVariant = "sheet",
  desktopClassName,
  mobileClassName,
  showCloseButton = true,
  children,
}: ResponsiveModalProps) {
  const isMobile = useIsMobile();

  if (isMobile) {
    const isFullscreen = mobileVariant === "fullscreen";
    return (
      <ModalContext.Provider value={{ isMobile: true, mobileVariant }}>
        <Sheet open={open} onOpenChange={onOpenChange}>
          <SheetContent
            side="bottom"
            showCloseButton={showCloseButton}
            className={cn(
              "flex flex-col gap-0 overflow-hidden p-0",
              isFullscreen
                ? "inset-0 h-[100dvh] max-h-[100dvh] w-full rounded-none border-0 bg-background pt-[env(safe-area-inset-top)] [&>button]:top-[calc(0.65rem+env(safe-area-inset-top))] [&>button]:right-3"
                : "glass-popover max-h-[90dvh] rounded-t-3xl border-t border-border/70 [&>button]:top-4 [&>button]:right-3.5",
              mobileClassName,
            )}
          >
            {!isFullscreen && (
              <span
                aria-hidden
                className="mx-auto mt-2.5 mb-1 h-1 w-9 shrink-0 rounded-full bg-foreground/15"
              />
            )}
            {children}
          </SheetContent>
        </Sheet>
      </ModalContext.Provider>
    );
  }

  return (
    <ModalContext.Provider value={{ isMobile: false, mobileVariant }}>
      <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent
          showCloseButton={showCloseButton}
          className={cn("flex flex-col gap-0 overflow-hidden rounded-2xl p-0 sm:max-w-md", desktopClassName)}
        >
          {children}
        </DialogContent>
      </Dialog>
    </ModalContext.Provider>
  );
}

/** Form container that preserves flex height constraints so Body scrolls and Footer never overflows. */
export function ResponsiveModalForm({ className, ...props }: ComponentProps<"form">) {
  return (
    <form
      noValidate
      className={cn("flex min-h-0 flex-1 flex-col overflow-hidden", className)}
      {...props}
    />
  );
}

export function ResponsiveModalHeader({ className, ...props }: ComponentProps<"div">) {
  const { isMobile, mobileVariant } = useContext(ModalContext);
  if (isMobile) {
    return (
      <SheetHeader
        className={cn(
          "shrink-0 border-b border-border/50 px-4 pr-11 text-left",
          mobileVariant === "fullscreen" ? "py-3" : "pt-2 pb-3",
          className,
        )}
        {...props}
      />
    );
  }
  return (
    <DialogHeader
      className={cn("shrink-0 border-b border-border/50 px-5 pt-5 pr-11 pb-3.5", className)}
      {...props}
    />
  );
}

export function ResponsiveModalTitle({ className, ...props }: ComponentProps<"h2">) {
  const { isMobile } = useContext(ModalContext);
  if (isMobile) {
    return <SheetTitle className={cn("text-base font-semibold leading-snug", className)} {...props} />;
  }
  return <DialogTitle className={cn("text-base font-semibold leading-snug", className)} {...props} />;
}

export function ResponsiveModalDescription({ className, ...props }: ComponentProps<"p">) {
  const { isMobile } = useContext(ModalContext);
  if (isMobile) {
    return (
      <SheetDescription
        className={cn("mt-0.5 text-xs leading-relaxed text-muted-foreground", className)}
        {...props}
      />
    );
  }
  return (
    <DialogDescription
      className={cn("mt-0.5 text-xs leading-relaxed text-muted-foreground", className)}
      {...props}
    />
  );
}

export function ResponsiveModalBody({ className, ...props }: ComponentProps<"div">) {
  const { isMobile } = useContext(ModalContext);
  return (
    <div
      className={cn(
        "min-h-0 flex-1 overflow-y-auto overscroll-contain",
        isMobile ? "px-4 py-4" : "px-5 py-4",
        className,
      )}
      {...props}
    />
  );
}

export function ResponsiveModalFooter({ className, ...props }: ComponentProps<"div">) {
  const { isMobile } = useContext(ModalContext);
  return (
    <div
      className={cn(
        "flex shrink-0 items-center justify-end gap-2 border-t border-border/60 bg-muted/40",
        isMobile
          ? "px-4 pt-3 pb-[calc(0.875rem+env(safe-area-inset-bottom))] [&>button]:flex-1"
          : "px-5 py-3.5",
        className,
      )}
      {...props}
    />
  );
}
