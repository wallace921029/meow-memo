import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Check, type LucideIcon, Pencil, Plus, Power, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

/** One kind of model with its heading. `count` is null while the models load. */
export function ModelSection({
  id,
  icon: Icon,
  title,
  description,
  count,
  emptyTitle,
  emptyDescription,
  addLabel,
  busy,
  onAdd,
  children,
}: {
  id: string;
  icon: LucideIcon;
  title: string;
  description: string;
  count: number | null;
  emptyTitle: string;
  emptyDescription: string;
  addLabel: string;
  busy: boolean;
  onAdd: () => void;
  children?: ReactNode;
}) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="scroll-mt-5 space-y-3">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 id={`${id}-title`} className="flex items-center gap-2 text-base font-semibold">
            <Icon className="size-4 text-primary" />
            {title}
          </h2>
          <p className="mt-1 text-xs leading-5 text-muted-foreground">{description}</p>
        </div>
        {count !== null && count > 0 && (
          <Button className="shrink-0 rounded-xl" disabled={busy} onClick={onAdd}>
            <Plus className="size-4" />
            {addLabel}
          </Button>
        )}
      </div>

      {count === 0 && (
        <div className="flex flex-col items-center rounded-2xl border border-dashed border-border/80 bg-card/50 px-6 py-9 text-center">
          <h3 className="text-sm font-semibold">{emptyTitle}</h3>
          <p className="mt-1.5 max-w-md text-xs leading-5 text-muted-foreground">
            {emptyDescription}
          </p>
          <Button className="mt-4 rounded-xl" onClick={onAdd}>
            <Plus className="size-4" />
            {addLabel}
          </Button>
        </div>
      )}
      {children}
    </section>
  );
}

export function ModelCard({
  name,
  badges,
  active,
  busy,
  onToggle,
  onEdit,
  onDelete,
  children,
}: {
  name: string;
  badges?: ReactNode;
  active: boolean;
  busy: boolean;
  onToggle: () => void;
  onEdit: () => void;
  onDelete: () => void;
  /** The lines below the name. */
  children?: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <div
      className={`flex flex-col gap-3 rounded-2xl border p-4 transition-colors sm:flex-row sm:items-center sm:justify-between ${
        active ? "border-primary/40 bg-primary/[0.04]" : "border-border/70 bg-card/70"
      }`}
    >
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="truncate font-mono text-sm font-semibold">{name}</span>
          {badges}
          {active && (
            <Badge className="rounded-md bg-primary/15 text-[10.5px] text-primary hover:bg-primary/15">
              <Check className="mr-1 size-3" />
              {t("llm.activeBadge")}
            </Badge>
          )}
        </div>
        {children}
      </div>

      <div className="flex shrink-0 items-center gap-1.5">
        <Button
          size="sm"
          variant={active ? "outline" : "secondary"}
          className="h-8 rounded-xl text-xs"
          disabled={busy}
          onClick={onToggle}
        >
          {active ? <Power className="size-3.5" /> : <Check className="size-3.5" />}
          {t(active ? "llm.disable" : "llm.useThis")}
        </Button>
        <Button
          size="icon-sm"
          variant="ghost"
          className="rounded-xl"
          disabled={busy}
          onClick={onEdit}
          aria-label={t("common.edit")}
        >
          <Pencil className="size-3.5" />
        </Button>
        <Button
          size="icon-sm"
          variant="ghost"
          className="rounded-xl text-muted-foreground hover:text-destructive"
          disabled={busy}
          onClick={onDelete}
          aria-label={t("common.delete")}
        >
          <Trash2 className="size-3.5" />
        </Button>
      </div>
    </div>
  );
}
