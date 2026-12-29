import { useEffect, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import { MemoryEditor } from "@/components/memories/memory-editor";
import { Button } from "@/components/ui/button";
import { api, getApiError } from "@/lib/api";
import type { Memory } from "@/types/api";

export default function MemoryEditorPage() {
  const { memoryId } = useParams();
  return <Editor key={memoryId ?? "new"} memoryId={memoryId} />;
}

function Editor({ memoryId }: { memoryId?: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { state } = useLocation();
  const [params] = useSearchParams();
  const tier = params.get("tier");
  const [memory, setMemory] = useState<Memory>();
  const [error, setError] = useState("");

  useEffect(() => {
    if (!memoryId) return;
    const controller = new AbortController();
    api.get<Memory>(`/memories/${encodeURIComponent(memoryId)}`, { signal: controller.signal })
      .then(({ data }) => setMemory(data))
      .catch((err) => {
        if (!controller.signal.aborted) setError(getApiError(err, t("memories.loadFailed")));
      });
    return () => controller.abort();
  }, [memoryId, t]);

  function backToList() {
    if (state?.from === "/memories") void navigate(-1);
    else void navigate("/memories", { replace: true });
  }

  if (memoryId && !memory) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-4 text-sm text-muted-foreground">
        <p role="status">{error || t("memories.loadingList")}</p>
        <Button variant="outline" onClick={backToList}>{t("memories.backToList")}</Button>
      </div>
    );
  }

  return (
    <MemoryEditor
      page
      memory={memory}
      defaultTier={tier === "mid" || tier === "long" ? tier : "short"}
      onCancel={backToList}
      onSaved={backToList}
    />
  );
}
