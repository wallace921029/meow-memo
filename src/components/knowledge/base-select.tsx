import { useTranslation } from "react-i18next";
import { cn } from "cn";
import type { KnowledgeBase } from "@/types/api";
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
        <SelectValue>{selected?.name ?? t("knowledge.chooseBase")}</SelectValue>
      </SelectTrigger>
      <SelectContent>
        {bases.map((base) => (
          <SelectItem key={base.id} value={base.id}>
            {base.name}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
