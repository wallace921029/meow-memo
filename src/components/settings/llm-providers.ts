import type { LlmProvider } from "@/types/api";
import { BAILIAN_REGIONS } from "./embedding-providers";

export { BAILIAN_REGIONS };

export const LLM_PROVIDER_IDS: LlmProvider[] = [
  "openrouter",
  "openai",
  "deepseek",
  "bailian",
  "custom",
];

export const LLM_PROVIDERS: Record<
  Exclude<LlmProvider, "custom">,
  {
    keyPlaceholder: string;
    keysUrl: string;
  }
> = {
  openrouter: {
    keyPlaceholder: "sk-or-v1-...",
    keysUrl: "https://openrouter.ai/settings/keys",
  },
  openai: {
    keyPlaceholder: "sk-...",
    keysUrl: "https://platform.openai.com/api-keys",
  },
  deepseek: {
    keyPlaceholder: "sk-...",
    keysUrl: "https://platform.deepseek.com/api_keys",
  },
  bailian: {
    keyPlaceholder: "sk-...",
    keysUrl: "https://help.aliyun.com/zh/model-studio/get-api-key",
  },
};
