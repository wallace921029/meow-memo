import { useState } from "react";
import { useTranslation } from "react-i18next";

/** Shows the page that is being read. Typing another number and Enter goes there. */
export function PageJump({
  page,
  total,
  onJump,
}: {
  page: number;
  total: number;
  onJump: (page: number) => void;
}) {
  const { t } = useTranslation();
  const [typed, setTyped] = useState<string | null>(null);
  const width = `${String(total).length + 1.5}ch`;

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        const wanted = Number.parseInt(typed ?? "", 10);
        if (wanted >= 1) onJump(Math.min(wanted, total));
        setTyped(null);
      }}
      className="flex shrink-0 items-center gap-1 text-xs text-muted-foreground tabular-nums"
    >
      <input
        type="text"
        inputMode="numeric"
        enterKeyHint="go"
        aria-label={t("knowledge.jumpToPage", { total })}
        title={t("knowledge.jumpToPage", { total })}
        value={typed ?? page}
        onFocus={(event) => event.target.select()}
        onChange={(event) => setTyped(event.target.value.replace(/\D/g, ""))}
        onBlur={() => setTyped(null)}
        style={{ width }}
        className="box-content h-7 rounded-lg bg-secondary px-1.5 text-center text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring"
      />
      / {total}
    </form>
  );
}
