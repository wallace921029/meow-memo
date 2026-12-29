import { useCallback, useEffect } from "react";
import { api, getApiError } from "@/lib/api";
import { toast } from "@/components/ui/toast";

export function useSettingsData<T>(url: string, onLoad: (data: T) => void) {
  const reload = useCallback(async (signal?: AbortSignal) => {
    const { data } = await api.get<T>(url, { signal });
    onLoad(data);
  }, [url, onLoad]);

  useEffect(() => {
    const controller = new AbortController();
    void reload(controller.signal).catch((error) => {
      if (!controller.signal.aborted) {
        toast.add({ title: getApiError(error), type: "error" });
      }
    });
    return () => controller.abort();
  }, [reload]);

  return reload;
}
