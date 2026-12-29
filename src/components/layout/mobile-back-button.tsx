import { ChevronLeft } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useLocation, useNavigate } from "react-router";

export function MobileBackButton({ fallback = "/me" }: { fallback?: "/me" | "/settings" }) {
  const { t } = useTranslation();
  const { state } = useLocation();
  const navigate = useNavigate();
  const parent = state?.from === "/me" ? "/me" : fallback;

  return (
    <button
      type="button"
      aria-label={parent === "/me" ? t("nav.backToMe") : t("settings.backToSettings")}
      onClick={() => {
        if (state?.from === parent) void navigate(-1);
        else void navigate(parent, { replace: true });
      }}
      className="absolute left-1 grid size-11 place-items-center rounded-xl text-primary active:bg-accent md:hidden"
    >
      <ChevronLeft className="size-6" />
    </button>
  );
}
