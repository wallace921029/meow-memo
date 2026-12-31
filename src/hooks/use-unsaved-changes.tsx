import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useBlocker, type BlockerFunction } from "react-router";
import { useTranslation } from "react-i18next";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";

interface UnsavedChanges {
  /** Runs the action, after asking if it would lose changes. */
  guard: (action: () => void) => void;
  /** Leaves without asking, for example once the edited note is deleted. */
  release: () => void;
  /** Has to be rendered by the page. */
  dialog: ReactNode;
}

/**
 * Asks before the user leaves a page, or opens another note on it, with unsaved changes.
 * `onDiscard` puts the editor back to what is saved.
 */
export function useUnsavedChanges(dirty: boolean, onDiscard: () => void): UnsavedChanges {
  const { t } = useTranslation();
  const unsaved = useRef(dirty);
  const [pending, setPending] = useState<(() => void) | null>(null);

  useLayoutEffect(() => {
    unsaved.current = dirty;
  }, [dirty]);

  const shouldBlock = useCallback<BlockerFunction>(
    ({ currentLocation, nextLocation }) =>
      unsaved.current &&
      (currentLocation.pathname !== nextLocation.pathname ||
        currentLocation.search !== nextLocation.search),
    [],
  );
  const blocker = useBlocker(shouldBlock);

  // Closing or reloading the tab: the browser shows a dialog of its own.
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const release = useCallback(() => {
    unsaved.current = false;
  }, []);

  const guard = useCallback((action: () => void) => {
    if (unsaved.current) setPending(() => action);
    else action();
  }, []);

  const keepEditing = () => {
    setPending(null);
    if (blocker.state === "blocked") blocker.reset();
  };

  const discard = () => {
    release();
    onDiscard();
    setPending(null);
    if (blocker.state === "blocked") blocker.proceed();
    else pending?.();
  };

  const dialog = (
    <AlertDialog
      open={blocker.state === "blocked" || pending !== null}
      onOpenChange={(open) => !open && keepEditing()}
    >
      <AlertDialogContent className="rounded-2xl">
        <AlertDialogHeader>
          <AlertDialogTitle>{t("common.discardTitle")}</AlertDialogTitle>
          <AlertDialogDescription>{t("common.discardDesc")}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel className="rounded-xl">{t("common.keepEditing")}</AlertDialogCancel>
          <AlertDialogAction variant="destructive" className="rounded-xl" onClick={discard}>
            {t("common.discard")}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );

  return { guard, release, dialog };
}
