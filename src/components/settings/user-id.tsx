import { Check, Copy, IdCard } from "lucide-react";
import { useTranslation } from "react-i18next";
import { cn } from "cn";
import { DropdownMenuItem } from "@/components/ui/dropdown-menu";
import { useCopyText } from "@/hooks/use-copy-text";

interface UserIdProps {
  publicId: string;
  /** Rows span the container, with the label on the left and the ID on the right. */
  variant?: "inline" | "row" | "menu-row";
}

export function UserId({ publicId, variant = "inline" }: UserIdProps) {
  const { t } = useTranslation();
  const { copiedId, copyText } = useCopyText();
  const isRow = variant !== "inline";
  const copyProps = {
    title: t("settings.copyUserId"),
    "aria-label": t("settings.copyUserId"),
    "aria-description": publicId,
    onClick: () => void copyText("user-id", publicId),
  };
  const content = (
    <>
      <span
        className={cn(
          "inline-flex items-center gap-1",
          isRow ? "mr-auto" : "text-[11px] font-medium",
        )}
      >
        {isRow && <IdCard className="size-3" />}
        {t("settings.userId")}
      </span>
      <code
        className={cn(
          "font-medium text-foreground/85",
          isRow ? "text-[length:inherit] tabular-nums" : "text-xs tracking-wide",
        )}
      >
        {publicId}
      </code>
      {copiedId ? (
        <Check className={isRow ? "size-3 text-primary" : "size-3.5 text-primary"} />
      ) : (
        <Copy className={isRow ? "size-3" : "size-3.5"} />
      )}
    </>
  );
  const style =
    "flex cursor-pointer items-center gap-1.5 rounded-lg -mx-1.5 px-1.5 text-muted-foreground transition-colors hover:bg-primary/10 hover:text-primary";

  if (variant === "menu-row") {
    return (
      <DropdownMenuItem {...copyProps} closeOnClick={false} className={cn(style, "py-1 text-[11px]")}>
        {content}
      </DropdownMenuItem>
    );
  }

  return (
    <button
      {...copyProps}
      type="button"
      className={cn(
        style,
        "relative z-10 min-h-7 focus-visible:outline-2 focus-visible:outline-ring active:bg-primary/15 max-md:after:absolute max-md:after:-inset-y-1.5 max-md:after:inset-x-0",
        isRow ? "w-[calc(100%+0.75rem)] text-[13px]" : "w-fit",
      )}
    >
      {content}
    </button>
  );
}
