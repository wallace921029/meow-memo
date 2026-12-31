import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Check } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import type { KnowledgeBase } from "@/types/api";
import { getListDotClass, getListDotStyle, isCustomHexColor, resolveListHex, TODO_LIST_COLORS } from "@/components/todos/todo-meta";
import { Button } from "@/components/ui/button";
import {
  ResponsiveModal,
  ResponsiveModalBody,
  ResponsiveModalFooter,
  ResponsiveModalForm,
  ResponsiveModalHeader,
  ResponsiveModalTitle,
} from "@/components/ui/responsive-modal";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { optionalText, requiredText } from "@/lib/validation";

const DEFAULT_BASE_COLOR = "cyan";
const schema = z.object({ name: requiredText(80), description: optionalText(500) });

/** Mount it with a new `key` for every use, so it starts from the given values. */
export function BaseDialog({
  open,
  base,
  onClose,
  onSaved,
}: {
  open: boolean;
  base?: KnowledgeBase;
  onClose: () => void;
  onSaved: (base: KnowledgeBase) => void;
}) {
  const { t } = useTranslation();
  const [name, setName] = useState(base?.name ?? "");
  const [description, setDescription] = useState(base?.description ?? "");
  const [color, setColor] = useState(base?.color || DEFAULT_BASE_COLOR);
  const [saving, setSaving] = useState(false);

  const form = useValidation(schema, { name, description });

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!form.validate()) return;
    setSaving(true);
    try {
      const body = { name, description, color };
      const { data } = base
        ? await api.patch<KnowledgeBase>(`/knowledge/bases/${base.id}`, body)
        : await api.post<KnowledgeBase>("/knowledge/bases", body);
      onSaved(data);
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setSaving(false);
    }
  };

  return (
    <ResponsiveModal
      open={open}
      onOpenChange={(next) => !next && onClose()}
      mobileVariant="sheet"
      desktopClassName="sm:max-w-sm"
    >
      <ResponsiveModalForm onSubmit={(e) => void save(e)}>
        <ResponsiveModalHeader>
          <ResponsiveModalTitle>
            {base ? t("knowledge.editBase") : t("knowledge.newBase")}
          </ResponsiveModalTitle>
        </ResponsiveModalHeader>
        <ResponsiveModalBody className="space-y-4">
            <Field {...form.group("name")} className="gap-1.5">
              <FieldLabel htmlFor="knowledge-base-name" className="text-xs">
                {t("knowledge.baseName")}
              </FieldLabel>
              <Input
                id="knowledge-base-name"
                autoFocus
                maxLength={80}
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder={t("knowledge.baseNamePlaceholder")}
                className="h-9.5 rounded-xl bg-secondary"
                {...form.field("name")}
              />
              <FieldError {...form.error("name")} />
            </Field>

            <Field {...form.group("description")} className="gap-1.5">
              <FieldLabel htmlFor="knowledge-base-description" className="text-xs">
                {t("knowledge.baseDescription")}
              </FieldLabel>
              <Textarea
                id="knowledge-base-description"
                rows={3}
                maxLength={500}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder={t("knowledge.baseDescriptionPlaceholder")}
                className="rounded-xl bg-secondary text-sm"
                {...form.field("description")}
              />
              <FieldError {...form.error("description")} />
            </Field>

            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <Label className="text-xs">{t("knowledge.baseColor")}</Label>
                <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-muted-foreground">
                  <span
                    className={`size-2.5 rounded-full ${getListDotClass(color)}`}
                    style={getListDotStyle(color)}
                  />
                  {resolveListHex(color).toUpperCase()}
                </span>
              </div>

              <div className="grid grid-cols-6 gap-2">
                {Object.entries(TODO_LIST_COLORS).map(([key, meta]) => {
                  const selected = color === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      aria-label={meta.label}
                      onClick={() => setColor(key)}
                      className={`mx-auto flex size-8 items-center justify-center rounded-full transition-transform hover:scale-110 ${
                        selected
                          ? "scale-110 ring-2 ring-primary ring-offset-2 ring-offset-card"
                          : ""
                      }`}
                    >
                      <span
                        className={`flex size-6 items-center justify-center rounded-full ${meta.dot}`}
                      >
                        {selected && <Check className="size-3.5 text-white" strokeWidth={2.8} />}
                      </span>
                    </button>
                  );
                })}
              </div>

              <label className="flex cursor-pointer items-center justify-between rounded-xl border border-border/70 bg-secondary/60 px-3 py-2 text-xs transition-colors hover:border-primary/40">
                <span className="font-medium text-foreground/85">
                  {t("todos.listCustomColor")}
                </span>
                <div className="flex items-center gap-2">
                  {isCustomHexColor(color) && (
                    <span className="rounded-md bg-accent px-1.5 py-0.5 text-[10px] font-medium text-primary">
                      {t("todos.listCustomActive")}
                    </span>
                  )}
                  <input
                    type="color"
                    value={resolveListHex(color)}
                    onChange={(e) => setColor(e.target.value)}
                    className="size-6 cursor-pointer rounded-md border-0 bg-transparent p-0"
                  />
                </div>
              </label>
            </div>
        </ResponsiveModalBody>
        <ResponsiveModalFooter>
          <Button type="button" variant="outline" className="rounded-xl" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button type="submit" className="rounded-xl" disabled={saving}>
            {t("common.save")}
          </Button>
        </ResponsiveModalFooter>
      </ResponsiveModalForm>
    </ResponsiveModal>
  );
}
