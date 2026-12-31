import { useTranslation } from "react-i18next";
import { cn } from "cn";
import type { KnowledgeBase } from "@/types/api";
import { getListDotClass, getListDotStyle } from "@/components/todos/todo-editor";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

export function BaseSelect({
  id,
  bases,
  value,
  onChange,
  disabled,
  className,
}: {
  id: string;
  bases: KnowledgeBase[];
  value: string | null;
  onChange: (id: string) => void;
  disabled?: boolean;
  className?: string;
}) {
  const { t } = useTranslation();
  const selected = bases.find((base) => base.id === value);
  return (
    <Select value={value} disabled={disabled} onValueChange={(next) => next && onChange(next)}>
      <SelectTrigger
        id={id}
        className={cn("h-9.5 w-full rounded-xl bg-secondary text-sm", className)}
      >
        <SelectValue>
          {selected ? (
            <span className="inline-flex min-w-0 items-center gap-2">
              <span
                className={`size-2 shrink-0 rounded-full ${getListDotClass(selected.color || "cyan")}`}
                style={getListDotStyle(selected.color)}
              />
              <span className="truncate">{selected.name}</span>
            </span>
          ) : (
            t("knowledge.chooseBase")
          )}
        </SelectValue>
      </SelectTrigger>
      <SelectContent>
        {bases.map((base) => (
          <SelectItem key={base.id} value={base.id}>
            <span className="inline-flex min-w-0 items-center gap-2">
              <span
                className={`size-2 shrink-0 rounded-full ${getListDotClass(base.color || "cyan")}`}
                style={getListDotStyle(base.color)}
              />
              <span className="truncate">{base.name}</span>
            </span>
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
