import { useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { CheckCircle2, FileText, Upload, X } from "lucide-react";
import { api, getApiError } from "@/lib/api";
import { formatBytes } from "@/lib/user-levels";
import type { KnowledgeBase, KnowledgeDocument } from "@/types/api";
import { BaseSelect } from "@/components/knowledge/base-select";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";

const ACCEPTED = [".pdf", ".docx", ".md", ".markdown", ".txt"];

interface PickedFile {
  id: number;
  file: File;
  state: "waiting" | "uploading" | "done" | "failed";
  percent: number;
  error?: string;
}

export function parseTags(value: string): string[] {
  return value
    .split(/[,，、]/)
    .map((tag) => tag.trim())
    .filter(Boolean);
}

/** Mount it with a new `key` for every use. */
export function AddDocumentDialog({
  open,
  bases,
  initialBaseId,
  onClose,
  onAdded,
}: {
  open: boolean;
  bases: KnowledgeBase[];
  initialBaseId: string | null;
  onClose: () => void;
  onAdded: (baseId: string) => void;
}) {
  const { t } = useTranslation();
  const [baseId, setBaseId] = useState(initialBaseId ?? (bases.length === 1 ? bases[0].id : null));
  const [mode, setMode] = useState<"file" | "url" | "text">("file");
  const [files, setFiles] = useState<PickedFile[]>([]);
  const [rejected, setRejected] = useState<string[]>([]);
  const [dragging, setDragging] = useState(false);
  const [urls, setUrls] = useState("");
  const [urlErrors, setUrlErrors] = useState<string[]>([]);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [tags, setTags] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const nextId = useRef(0);

  const pick = (picked: File[]) => {
    const isSupported = (file: File) =>
      ACCEPTED.some((ext) => file.name.toLowerCase().endsWith(ext));
    const accepted = picked.filter(isSupported);
    setRejected(picked.filter((file) => !isSupported(file)).map((file) => file.name));
    setFiles((current) => [
      ...current,
      ...accepted.map((file): PickedFile => {
        nextId.current += 1;
        return { id: nextId.current, file, state: "waiting", percent: 0 };
      }),
    ]);
  };

  const change = (id: number, values: Partial<PickedFile>) =>
    setFiles((current) => current.map((f) => (f.id === id ? { ...f, ...values } : f)));

  const uploadFiles = async (target: string) => {
    let failed = 0;
    const waiting = files.filter((f) => f.state !== "done");
    // One after another, so a large selection does not compete for the connection.
    for (const item of waiting) {
      change(item.id, { state: "uploading", percent: 0, error: undefined });
      const form = new FormData();
      form.append("base_id", target);
      form.append("file", item.file);
      try {
        await api.post<KnowledgeDocument>("/knowledge/documents/upload", form, {
          headers: { "Content-Type": "multipart/form-data" },
          onUploadProgress: ({ loaded, total }) => {
            if (total) change(item.id, { percent: Math.round((loaded / total) * 100) });
          },
        });
        change(item.id, { state: "done", percent: 100 });
      } catch (err) {
        failed += 1;
        change(item.id, { state: "failed", error: getApiError(err) });
      }
    }
    if (failed < waiting.length) onAdded(target);
    if (failed) {
      toast.add({ title: t("knowledge.uploadFailed", { count: failed }), type: "error" });
      return;
    }
    toast.add({ title: t("knowledge.added", { count: waiting.length }), type: "success" });
    onClose();
  };

  const importPages = async (target: string) => {
    const lines = [...new Set(urls.split(/\s+/).filter(Boolean))];
    const failed: string[] = [];
    const errors: string[] = [];
    for (const url of lines) {
      try {
        await api.post("/knowledge/documents/url", {
          base_id: target,
          url,
          tags: parseTags(tags),
        });
      } catch (err) {
        failed.push(url);
        errors.push(`${url}: ${getApiError(err)}`);
      }
    }
    // Leave only what still needs attention.
    setUrls(failed.join("\n"));
    setUrlErrors(errors);
    if (failed.length < lines.length) onAdded(target);
    if (failed.length) return;
    toast.add({ title: t("knowledge.pagesAdded", { count: lines.length }), type: "success" });
    onClose();
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!baseId) return;
    setSubmitting(true);
    try {
      if (mode === "file") {
        await uploadFiles(baseId);
      } else if (mode === "url") {
        await importPages(baseId);
      } else {
        await api.post("/knowledge/documents/text", {
          base_id: baseId,
          title,
          text,
          tags: parseTags(tags),
        });
        toast.add({ title: t("knowledge.textAdded", { title }), type: "success" });
        onAdded(baseId);
        onClose();
      }
    } catch (err) {
      toast.add({ title: getApiError(err), type: "error" });
    } finally {
      setSubmitting(false);
    }
  };

  const complete =
    baseId !== null &&
    (mode === "file"
      ? files.some((f) => f.state !== "done")
      : mode === "url"
        ? Boolean(urls.trim())
        : Boolean(title.trim() && text.trim()));

  const tagsField = (
    <div className="space-y-1.5">
      <Label htmlFor="knowledge-add-tags" className="text-xs">
        {t("knowledge.tagsLabel")}
      </Label>
      <Input
        id="knowledge-add-tags"
        value={tags}
        onChange={(e) => setTags(e.target.value)}
        placeholder={t("knowledge.tagsPlaceholder")}
        className="h-9.5 rounded-xl bg-secondary"
      />
    </div>
  );

  return (
    <Dialog open={open} onOpenChange={(next) => !next && !submitting && onClose()}>
      <DialogContent className="rounded-2xl sm:max-w-lg" showCloseButton={!submitting}>
        <form onSubmit={(e) => void submit(e)} className="flex min-h-0 flex-col gap-4">
          <DialogHeader>
            <DialogTitle>{t("knowledge.addTitle")}</DialogTitle>
            <DialogDescription className="text-xs">{t("knowledge.addDesc")}</DialogDescription>
          </DialogHeader>
          <DialogBody className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="knowledge-add-base" className="text-xs">
                {t("knowledge.addTo")}
              </Label>
              <BaseSelect
                id="knowledge-add-base"
                bases={bases}
                value={baseId}
                onChange={setBaseId}
                disabled={submitting}
              />
            </div>

            <div role="tablist" className="grid grid-cols-3 gap-0.5 rounded-xl bg-muted/70 p-0.5">
              {(["file", "url", "text"] as const).map((id) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={mode === id}
                  disabled={submitting}
                  onClick={() => setMode(id)}
                  className={`rounded-[10px] py-1.5 text-xs font-medium transition-colors ${
                    mode === id
                      ? "bg-card text-foreground shadow-2xs"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {t(
                    id === "file"
                      ? "knowledge.tabFile"
                      : id === "url"
                        ? "knowledge.tabUrl"
                        : "knowledge.tabText",
                  )}
                </button>
              ))}
            </div>

            {mode === "file" ? (
              <div className="space-y-2">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => inputRef.current?.click()}
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragging(true);
                  }}
                  onDragLeave={() => setDragging(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDragging(false);
                    if (!submitting) pick(Array.from(e.dataTransfer.files));
                  }}
                  className={`flex w-full flex-col items-center gap-1.5 rounded-2xl border border-dashed px-4 py-7 text-center transition-colors ${
                    dragging
                      ? "border-primary bg-accent"
                      : "border-border bg-secondary/40 hover:border-primary/50"
                  }`}
                >
                  <Upload className="size-5 text-primary" />
                  <span className="text-[13px]">
                    <span className="font-semibold text-primary">{t("knowledge.chooseFiles")}</span>{" "}
                    {t("knowledge.dropHint")}
                  </span>
                  <span className="text-[11px] leading-4 text-muted-foreground">
                    {t("knowledge.fileHint")}
                  </span>
                </button>
                <input
                  ref={inputRef}
                  type="file"
                  multiple
                  hidden
                  accept={ACCEPTED.join(",")}
                  onChange={(e) => {
                    pick(Array.from(e.target.files ?? []));
                    e.target.value = "";
                  }}
                />
                {rejected.length > 0 && (
                  <p role="alert" className="px-1 text-[11px] leading-4 text-destructive">
                    {t("knowledge.unsupported", { name: rejected.join(", ") })}
                  </p>
                )}
                {files.map((item) => (
                  <div
                    key={item.id}
                    className="flex items-center gap-2.5 rounded-xl bg-secondary/60 px-3 py-2"
                  >
                    <FileText className="size-4 shrink-0 text-muted-foreground" />
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-xs font-medium">{item.file.name}</div>
                      <div
                        className={`truncate text-[11px] ${
                          item.state === "failed" ? "text-destructive" : "text-muted-foreground"
                        }`}
                        title={item.error}
                      >
                        {item.error ?? formatBytes(item.file.size)}
                      </div>
                    </div>
                    {item.state === "uploading" ? (
                      <span className="inline-flex items-center gap-1.5 text-[11px] text-muted-foreground tabular-nums">
                        <Spinner className="size-3.5" />
                        {item.percent}%
                      </span>
                    ) : item.state === "done" ? (
                      <CheckCircle2 className="size-4 text-emerald-500" />
                    ) : (
                      <button
                        type="button"
                        disabled={submitting}
                        aria-label={t("knowledge.removeFile", { name: item.file.name })}
                        onClick={() => setFiles((all) => all.filter((f) => f.id !== item.id))}
                        className="grid size-6 place-items-center rounded-md text-muted-foreground hover:bg-foreground/[0.06] hover:text-foreground"
                      >
                        <X className="size-3.5" />
                      </button>
                    )}
                  </div>
                ))}
              </div>
            ) : mode === "url" ? (
              <>
                <div className="space-y-1.5">
                  <Label htmlFor="knowledge-add-urls" className="text-xs">
                    {t("knowledge.urlLabel")}
                  </Label>
                  <Textarea
                    id="knowledge-add-urls"
                    rows={4}
                    inputMode="url"
                    value={urls}
                    onChange={(e) => setUrls(e.target.value)}
                    placeholder="https://example.com/article"
                    className="max-h-48 rounded-xl bg-secondary text-sm break-all"
                  />
                  {urlErrors.length > 0 && (
                    <ul role="alert" className="space-y-0.5 px-1 text-[11px] leading-4 break-all text-destructive">
                      {urlErrors.map((error) => (
                        <li key={error}>{error}</li>
                      ))}
                    </ul>
                  )}
                  <p className="px-1 text-[11px] leading-4 text-muted-foreground">
                    {t("knowledge.urlHint")}
                  </p>
                </div>
                {tagsField}
              </>
            ) : (
              <>
                <div className="space-y-1.5">
                  <Label htmlFor="knowledge-add-title" className="text-xs">
                    {t("knowledge.titleLabel")}
                  </Label>
                  <Input
                    id="knowledge-add-title"
                    required
                    maxLength={255}
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    className="h-9.5 rounded-xl bg-secondary"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="knowledge-add-text" className="text-xs">
                    {t("knowledge.textLabel")}
                  </Label>
                  <Textarea
                    id="knowledge-add-text"
                    required
                    rows={9}
                    value={text}
                    onChange={(e) => setText(e.target.value)}
                    placeholder={t("knowledge.textPlaceholder")}
                    className="max-h-72 rounded-xl bg-secondary text-sm"
                  />
                </div>
                {tagsField}
              </>
            )}
          </DialogBody>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              className="rounded-xl"
              disabled={submitting}
              onClick={onClose}
            >
              {t("common.cancel")}
            </Button>
            <Button type="submit" className="rounded-xl" disabled={submitting || !complete}>
              {t(submitting ? "knowledge.submitting" : "knowledge.submit")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
