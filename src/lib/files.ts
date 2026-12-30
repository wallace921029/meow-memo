import { api } from "@/lib/api";
import type { FileAsset, FileResourceType } from "@/types/api";

export async function uploadFileAsset(
  file: File,
  options?: {
    fromEditor?: boolean;
    resourceType?: FileResourceType;
    resourceId?: string;
    onProgress?: (percent: number) => void;
  },
): Promise<FileAsset> {
  const form = new FormData();
  form.append("file", file);
  if (options?.fromEditor) form.append("from_editor", "true");
  if (options?.resourceType) {
    form.append("resource_type", options.resourceType);
  }
  if (options?.resourceId) {
    form.append("resource_id", options.resourceId);
  }
  const res = await api.post<FileAsset>("/files/upload", form, {
    headers: { "Content-Type": "multipart/form-data" },
    onUploadProgress: (evt) => {
      if (options?.onProgress && evt.total && evt.total > 0) {
        options.onProgress(Math.min(100, Math.round((evt.loaded / evt.total) * 100)));
      }
    },
  });
  return res.data;
}

export async function deleteFileAsset(fileId: string): Promise<void> {
  await api.delete(`/files/${fileId}`);
}

export function buildMarkdownReference(asset: FileAsset): string {
  const safeAlt = asset.original_filename.replace(/([\\[\]`*_~<>|])/g, "\\$1");
  if (asset.is_image) {
    return `![${safeAlt}](${asset.content_url})`;
  }
  return `[${safeAlt}](${asset.content_url})`;
}
