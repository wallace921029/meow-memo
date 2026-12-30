import type { EmbeddingProvider } from "@/types/api";

export const BAILIAN_REGIONS = [
  { id: "beijing", url: "https://dashscope.aliyuncs.com/compatible-mode/v1" },
  { id: "singapore", url: "https://dashscope-intl.aliyuncs.com/compatible-mode/v1" },
] as const;

export const PROVIDER_IDS: EmbeddingProvider[] = ["openrouter", "bailian", "custom"];

interface Preset {
  id: string;
  hintKey:
    | "embedding.hintDefaultCheap"
    | "embedding.hintLarge"
    | "embedding.hintMultiCheap"
    | "embedding.hintMultiPricey"
    | "embedding.hintBest"
    | "embedding.hintFlash"
    | "embedding.hintV4"
    | "embedding.hintV3";
  /** Only offered in this Bailian region. */
  region?: (typeof BAILIAN_REGIONS)[number]["url"];
}

// Models that take a whole note as input. Many others on OpenRouter stop at 512 tokens.
export const PROVIDERS: Record<
  "openrouter" | "bailian",
  { keyPlaceholder: string; keysUrl: string; modelsUrl: string; models: Preset[] }
> = {
  openrouter: {
    keyPlaceholder: "sk-or-v1-...",
    keysUrl: "https://openrouter.ai/settings/keys",
    modelsUrl: "https://openrouter.ai/models?output_modalities=embeddings",
    models: [
      { id: "openai/text-embedding-3-small", hintKey: "embedding.hintDefaultCheap" },
      { id: "openai/text-embedding-3-large", hintKey: "embedding.hintLarge" },
      { id: "qwen/qwen3-embedding-8b", hintKey: "embedding.hintMultiCheap" },
      { id: "baai/bge-m3", hintKey: "embedding.hintMultiCheap" },
      { id: "google/gemini-embedding-2", hintKey: "embedding.hintMultiPricey" },
    ],
  },
  bailian: {
    keyPlaceholder: "sk-...",
    keysUrl: "https://help.aliyun.com/zh/model-studio/get-api-key",
    modelsUrl: "https://help.aliyun.com/zh/model-studio/embedding",
    models: [
      { id: "qwen3.7-text-embedding", hintKey: "embedding.hintBest" },
      {
        id: "qwen3.7-text-embedding-flash",
        hintKey: "embedding.hintFlash",
        region: BAILIAN_REGIONS[0].url,
      },
      { id: "text-embedding-v4", hintKey: "embedding.hintV4" },
      { id: "text-embedding-v3", hintKey: "embedding.hintV3" },
    ],
  },
};
