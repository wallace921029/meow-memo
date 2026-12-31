import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "@/components/ui/toast";
import { useAuth } from "@/context/auth-context";
import { useStableHandlers } from "@/hooks/use-stable-handlers";
import { api, getApiError } from "@/lib/api";
import { uploadFileAsset } from "@/lib/files";
import { formatFileSizeLimit, getUserLevelMeta, MIB } from "@/lib/user-levels";
import type { FileAsset, FileListPage, FileResourceType } from "@/types/api";

export function useFilePage(query: string | null) {
  const [version, setVersion] = useState(0);
  const [result, setResult] = useState<{ query: string; data?: FileListPage; error?: string }>();
  const reload = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    if (!query) return;
    const controller = new AbortController();
    void api
      .get<FileListPage>(`/files?${query}`, { signal: controller.signal })
      .then(({ data }) => setResult({ query, data }))
      .catch((error) => {
        if (!controller.signal.aborted) setResult({ query, error: getApiError(error) });
      });
    return () => controller.abort();
  }, [query, version]);

  // Private preview/download URLs expire after 15 minutes.
  const hasFiles =
    result?.query === query &&
    Boolean(result?.data?.items.length || result?.data?.inline_images?.length);
  useEffect(() => {
    if (!hasFiles) return;
    const timer = window.setTimeout(reload, 12 * 60_000);
    return () => window.clearTimeout(timer);
  }, [hasFiles, query, version, reload]);

  const current = result?.query === query ? result : undefined;
  return {
    data: current?.data,
    loading: Boolean(query && !current),
    error: current?.error,
    reload,
  };
}

export function useAttachments(type: FileResourceType, id?: string, sharedDraft = false) {
  const { user, refreshMe } = useAuth();
  const { t } = useTranslation();
  const [drafts, setDrafts] = useState<File[]>([]);
  const [progress, setProgress] = useState<number | null>(null);
  const busy = useRef(false);
  const [fromEditor, setFromEditor] = useState(false);
  const page = useFilePage(
    id ? new URLSearchParams({ resource_type: type, resource_id: id }).toString() : null,
  );
  const limit = id
    ? page.data?.summary.max_file_bytes
    : sharedDraft
      ? undefined
      : (user?.max_file_bytes ?? getUserLevelMeta(user?.level).maxFileBytes);
  const maxMb = limit ? Math.round(limit / MIB) : undefined;

  async function upload(files: File[], resourceId: string, editor = false) {
    if (!files.length || busy.current) return [];
    busy.current = true;
    setFromEditor(editor);
    setProgress(0);
    const uploaded: FileAsset[] = [];
    try {
      for (const [index, file] of files.entries()) {
        try {
          const asset = await uploadFileAsset(file, {
            fromEditor: editor,
            resourceType: type,
            resourceId,
            onProgress: (percent) =>
              setProgress(Math.round((index * 100 + percent) / files.length)),
          });
          uploaded.push(asset);
        } catch (error) {
          toast.add({
            title: t(id ? "files.uploadFailed" : "files.draftFailed", {
              name: file.name,
              reason: getApiError(error),
            }),
            type: "error",
          });
        }
      }
      if (uploaded.length) {
        page.reload();
        void refreshMe();
        if (id)
          toast.add({
            title: t(
              editor && uploaded.every((asset) => asset.is_image)
                ? "files.imagesUploaded"
                : "files.uploadSuccess",
              { count: uploaded.length },
            ),
            type: "success",
          });
      }
      return uploaded;
    } finally {
      busy.current = false;
      setFromEditor(false);
      setProgress(null);
    }
  }

  async function add(selected: FileList, editor = false) {
    const valid = Array.from(selected).filter((file) => {
      if (file.size === 0 || (limit && file.size > limit)) {
        toast.add({
          title: file.size
            ? t("files.tooLargeError", {
                name: file.name,
                size: formatFileSizeLimit(maxMb ?? 10),
              })
            : t("files.emptyFileError"),
          type: "error",
        });
        return false;
      }
      return true;
    });
    if (id) return upload(valid, id, editor);
    setDrafts((files) => [...files, ...valid]);
    return [];
  }

  const handlers = useStableHandlers({
    add,
    removeDraft: (index: number) => setDrafts((files) => files.filter((_, i) => i !== index)),
    saveDrafts: (resourceId: string) => upload(drafts, resourceId),
  });
  const { data, loading, error, reload } = page;

  // The same object until something in it changes, so that `memo` components can use it.
  return useMemo(
    () => ({
      data,
      loading,
      error,
      reload,
      ...handlers,
      files: data?.items ?? [],
      drafts,
      progress,
      fromEditor,
      maxMb,
    }),
    [data, loading, error, reload, handlers, drafts, progress, fromEditor, maxMb],
  );
}
