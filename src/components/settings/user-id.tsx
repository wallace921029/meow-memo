import { Check, Copy } from "lucide-react";
import { useTranslation } from "react-i18next";
import { DropdownMenuItem } from "@/components/ui/dropdown-menu";
import { useCopyText } from "@/hooks/use-copy-text";

interface UserIdProps {
  publicId: string;
  menuItem?: boolean;
}

export function UserId({ publicId, menuItem = false }: UserIdProps) {
  const { t } = useTranslation();
  const { copiedId, copyText } = useCopyText();
  const copyProps = {
    title: t("settings.copyUserId"),
    "aria-label": t("settings.copyUserId"),
    "aria-description": publicId,
    onClick: () => void copyText("user-id", publicId),
  };
  const content = (
    <>
      <span className="text-[11px] font-medium">{t("settings.userId")}</span>
      <code className="text-xs font-medium tracking-wide text-foreground/85">{publicId}</code>
      {copiedId ? <Check className="size-3.5 text-primary" /> : <Copy className="size-3.5" />}
    </>
  );
  const style = "flex w-fit cursor-pointer items-center gap-1.5 rounded-lg text-muted-foreground transition-colors hover:bg-primary/10 hover:text-primary";

  if (menuItem) {
    return (
      <DropdownMenuItem {...copyProps} closeOnClick={false} className={`${style} -mx-1.5 px-1.5 py-1`}>
        {content}
      </DropdownMenuItem>
    );
  }

  return (
    <button
      {...copyProps}
      type="button"
      className={`${style} relative z-10 -mx-1.5 min-h-7 px-1.5 focus-visible:outline-2 focus-visible:outline-ring active:bg-primary/15 max-md:after:absolute max-md:after:-inset-y-1.5 max-md:after:inset-x-0`}
    >
      {content}
    </button>
  );
}
