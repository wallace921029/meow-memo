import { useState } from "react";
import { useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import { Download, ExternalLink, FilePenLine, MoreHorizontal, Pencil, RotateCw, Trash2 } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import type { KnowledgeBase, KnowledgeDocument } from "@/types/api";
import { missingVectors } from "@/components/knowledge/document-status";
import { EditDocumentDialog } from "@/components/knowledge/edit-document-dialog";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { toast } from "@/components/ui/toast";

export function DocumentMenu({
  document,
  semantic,
  bases,
  onChanged,
  onDeleted,
}: {
  document: KnowledgeDocument;
  semantic: boolean;
  bases: KnowledgeBase[];
  onChanged: () => void;
  onDeleted: () => void;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const failed = document.status === "failed";

  const run = async (action: () => Promise<unknown>, done: () => void) => {
    try {
      await action();
      done();
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    }
  };

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger
          aria-label={t("knowledge.actions", { name: document.title })}
          className="grid size-8 shrink-0 place-items-center rounded-lg text-muted-foreground outline-none transition-colors hover:bg-foreground/[0.06] hover:text-foreground"
        >
          <MoreHorizontal className="size-4" />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-44">
          {document.kind === "text" && (
            <DropdownMenuItem onClick={() => void navigate(`/knowledge/${document.id}/edit`)}>
              <FilePenLine className="size-3.5" />
              {t("knowledge.editContent")}
            </DropdownMenuItem>
          )}
          <DropdownMenuItem onClick={() => setEditing(true)}>
            <Pencil className="size-3.5" />
            {t("knowledge.editDocument")}
          </DropdownMenuItem>
          {(failed || missingVectors(document, semantic) > 0) && (
            <DropdownMenuItem
              onClick={() =>
                void run(() => api.post(`/knowledge/documents/${document.id}/retry`), onChanged)
              }
            >
              <RotateCw className="size-3.5" />
              {t(failed ? "knowledge.retry" : "knowledge.computeVectors")}
            </DropdownMenuItem>
          )}
          {document.file && (
            <DropdownMenuItem
              onClick={() =>
                // The link in the list may have expired.
                void run(async () => {
                  const { data } = await api.get<KnowledgeDocument>(
                    `/knowledge/documents/${document.id}`,
                  );
                  if (data.file) window.location.assign(data.file.download_url);
                }, () => undefined)
              }
            >
              <Download className="size-3.5" />
              {t("knowledge.download")}
            </DropdownMenuItem>
          )}
          {document.source_url && (
            <DropdownMenuItem
              onClick={() => window.open(document.source_url!, "_blank", "noopener,noreferrer")}
            >
              <ExternalLink className="size-3.5" />
              {t("knowledge.openSource")}
            </DropdownMenuItem>
          )}
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="destructive" onClick={() => setConfirming(true)}>
            <Trash2 className="size-3.5" />
            {t("common.delete")}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      {editing && (
        <EditDocumentDialog
          document={document}
          bases={bases}
          onClose={() => setEditing(false)}
          onSaved={() => {
            setEditing(false);
            onChanged();
          }}
        />
      )}
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={t("knowledge.deleteTitle", { name: document.title })}
        description={t("knowledge.deleteDesc")}
        confirmLabel={t("common.delete")}
        destructive
        onConfirm={() =>
          run(() => api.delete(`/knowledge/documents/${document.id}`), () => {
            toast.add({ title: t("knowledge.movedToTrash"), type: "success" });
            onDeleted();
          })
        }
      />
    </>
  );
}
