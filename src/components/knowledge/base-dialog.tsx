import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api, getApiError } from "@/lib/api";
import type { KnowledgeBase } from "@/types/api";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";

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
  const [saving, setSaving] = useState(false);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    try {
      const body = { name, description };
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
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="rounded-2xl sm:max-w-sm">
        <form onSubmit={(e) => void save(e)} className="flex min-h-0 flex-col gap-4">
          <DialogHeader>
            <DialogTitle>{base ? t("knowledge.editBase") : t("knowledge.newBase")}</DialogTitle>
          </DialogHeader>
          <DialogBody className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="knowledge-base-name" className="text-xs">
                {t("knowledge.baseName")}
              </Label>
              <Input
                id="knowledge-base-name"
                autoFocus
                required
                maxLength={80}
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder={t("knowledge.baseNamePlaceholder")}
                className="h-9.5 rounded-xl bg-secondary"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="knowledge-base-description" className="text-xs">
                {t("knowledge.baseDescription")}
              </Label>
              <Textarea
                id="knowledge-base-description"
                rows={3}
                maxLength={500}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder={t("knowledge.baseDescriptionPlaceholder")}
                className="rounded-xl bg-secondary text-sm"
              />
            </div>
          </DialogBody>
          <DialogFooter>
            <Button type="button" variant="outline" className="rounded-xl" onClick={onClose}>
              {t("common.cancel")}
            </Button>
            <Button type="submit" className="rounded-xl" disabled={saving || !name.trim()}>
              {t("common.save")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
