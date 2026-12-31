import { api } from "@/lib/api";

/** Downloads a note or Wiki entry as a Markdown file. */
export async function downloadNote(id: string, title: string): Promise<void> {
  const { data } = await api.get<Blob>(`/notes/${id}/export`, { responseType: "blob" });
  const url = URL.createObjectURL(data);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${title}.md`;
  link.click();
  URL.revokeObjectURL(url);
}
