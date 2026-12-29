import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "@/components/ui/toast";
import { getApiError } from "@/lib/api";

export function useCopyText() {
  const { t } = useTranslation();
  const [copiedId, setCopiedId] = useState<string | null>(null);

  useEffect(() => {
    if (!copiedId) return;
    const timer = setTimeout(() => setCopiedId(null), 1800);
    return () => clearTimeout(timer);
  }, [copiedId]);

  async function copyText(id: string, text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      toast.add({ title: t("common.copiedToClipboard"), type: "success" });
    } catch (error) {
      toast.add({ title: getApiError(error), type: "error" });
    }
  }

  return { copiedId, copyText };
}
