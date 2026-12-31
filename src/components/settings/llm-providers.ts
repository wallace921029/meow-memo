import type { LlmProvider } from "@/types/api";
import { BAILIAN_REGIONS } from "./embedding-providers";

export { BAILIAN_REGIONS };

export const LLM_PROVIDER_IDS: LlmProvider[] = [
  "openrouter",
  "openai",
  "anthropic",
  "deepseek",
  "zhipu",
  "kimi",
  "volcengine",
  "bailian",
  "custom",
];

export const LLM_PROVIDERS: Record<
  Exclude<LlmProvider, "custom">,
  {
    keyPlaceholder: string;
    keysUrl: string;
    /** The models take no temperature and top-p, or only their own. */
    fixedSampling?: boolean;
    /** The defaults of the provider apply in place of ours. */
    ownDefaults?: boolean;
    /** Web search works with the key of the model, once it was activated in the console. */
    searchNeedsActivation?: boolean;
  }
> = {
  openrouter: {
    keyPlaceholder: "sk-or-v1-...",
    keysUrl: "https://openrouter.ai/settings/keys",
  },
  openai: {
    keyPlaceholder: "sk-...",
    keysUrl: "https://platform.openai.com/api-keys",
    ownDefaults: true,
  },
  anthropic: {
    keyPlaceholder: "sk-ant-...",
    keysUrl: "https://platform.claude.com/keys/api-keys",
    fixedSampling: true,
    ownDefaults: true,
  },
  zhipu: {
    keyPlaceholder: "API Key",
    keysUrl: "https://bigmodel.cn/usercenter/proj-mgmt/apikeys",
    ownDefaults: true,
  },
  kimi: {
    keyPlaceholder: "sk-...",
    keysUrl: "https://platform.kimi.com/console/api-keys",
    fixedSampling: true,
    ownDefaults: true,
  },
  volcengine: {
    keyPlaceholder: "API Key",
    keysUrl: "https://console.volcengine.com/ark/region:ark+cn-beijing/apiKey",
    ownDefaults: true,
    searchNeedsActivation: true,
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

export function searchNeedsActivation(provider: LlmProvider): boolean {
  return provider !== "custom" && Boolean(LLM_PROVIDERS[provider].searchNeedsActivation);
}
