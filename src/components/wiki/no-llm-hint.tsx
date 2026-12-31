import { useTranslation } from "react-i18next";
import { Link } from "react-router";

/** One quiet line: the Wiki also works without a model of its own, through external agents. */
export function NoLlmHint({ onNavigate }: { onNavigate?: () => void }) {
  const { t } = useTranslation();
  return (
    <p className="text-[11px] leading-4 text-muted-foreground">
      {t("wiki.noLlmNotice")}{" "}
      <Link
        to="/settings/ai"
        onClick={onNavigate}
        className="font-medium whitespace-nowrap text-primary hover:underline"
      >
        {t("llm.goConfigure")}
      </Link>
    </p>
  );
}
