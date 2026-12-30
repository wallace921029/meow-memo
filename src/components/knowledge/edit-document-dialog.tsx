import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api, getApiError } from "@/lib/api";
import type { KnowledgeBase, KnowledgeDocument } from "@/types/api";
import { parseTags } from "@/components/knowledge/add-document-dialog";
import { BaseSelect } from "@/components/knowledge/base-select";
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
import { toast } from "@/components/ui/toast";

/** Mount it with the document's id as `key`. */
export function EditDocumentDialog({
  document,
  bases,
  onClose,
  onSaved,
}: {
  document: KnowledgeDocument;
  bases: KnowledgeBase[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useTranslation();
  const [title, setTitle] = useState(document.title);
  const [tags, setTags] = useState(document.tags.join(", "));
  const [baseId, setBaseId] = useState(document.base_id);
  const [saving, setSaving] = useState(false);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    try {
      await api.patch(`/knowledge/documents/${document.id}`, {
        title,
        tags: parseTags(tags),
        base_id: baseId,
      });
      onSaved();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="rounded-2xl sm:max-w-sm">
        <form onSubmit={(e) => void save(e)} className="flex min-h-0 flex-col gap-4">
          <DialogHeader>
            <DialogTitle>{t("knowledge.editDocument")}</DialogTitle>
          </DialogHeader>
          <DialogBody className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="knowledge-edit-title" className="text-xs">
                {t("knowledge.titleLabel")}
              </Label>
              <Input
                id="knowledge-edit-title"
                autoFocus
                required
                maxLength={255}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="h-9.5 rounded-xl bg-secondary"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="knowledge-edit-tags" className="text-xs">
                {t("knowledge.tagsLabel")}
              </Label>
              <Input
                id="knowledge-edit-tags"
                value={tags}
                onChange={(e) => setTags(e.target.value)}
                placeholder={t("knowledge.tagsPlaceholder")}
                className="h-9.5 rounded-xl bg-secondary"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="knowledge-edit-base" className="text-xs">
                {t("knowledge.basesSection")}
              </Label>
              <BaseSelect
                id="knowledge-edit-base"
                bases={bases}
                value={baseId}
                onChange={setBaseId}
              />
            </div>
          </DialogBody>
          <DialogFooter>
            <Button type="button" variant="outline" className="rounded-xl" onClick={onClose}>
              {t("common.cancel")}
            </Button>
            <Button type="submit" className="rounded-xl" disabled={saving || !title.trim()}>
              {t("common.save")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
