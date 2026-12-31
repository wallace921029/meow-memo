import dayjs from "dayjs";
import { dump as dumpYaml, load as loadYaml } from "js-yaml";
import i18n from "@/i18n";

const FRONTMATTER_RE = /^\ufeff?---[ \t]*\r?\n([\s\S]*?)(?:\r?\n)?---[ \t]*(?:\r?\n|$)/;
const PARTIAL_FRONTMATTER_RE = /^\ufeff?---[ \t]*\r?\n/;

export interface FrontmatterEntry {
  key: string;
  rawValue: unknown;
  kind: "array" | "boolean" | "url" | "date" | "text";
  displayValue: string;
  items?: string[];
}

export interface ParsedFrontmatter {
  hasFrontmatter: boolean;
  rawPrefix: string;
  data: Record<string, unknown>;
  body: string;
  entries: FrontmatterEntry[];
  title: string | null;
  tags: string[];
  error: string | null;
}

function formatScalar(val: unknown): string {
  if (val === null || val === undefined) return "";
  if (val instanceof Date) {
    return dayjs(val).format("YYYY-MM-DD");
  }
  if (typeof val === "object") {
    try {
      return JSON.stringify(val);
    } catch {
      return String(val);
    }
  }
  return String(val);
}

function extractTagsFromMeta(data: Record<string, unknown>): string[] {
  const raw = data.tags ?? data.tag;
  if (Array.isArray(raw)) {
    return raw
      .map((item) => String(item).trim().replace(/^#/, ""))
      .filter(Boolean);
  }
  if (typeof raw === "string") {
    return raw
      .split(/[,，\s]+/)
      .map((item) => item.trim().replace(/^#/, ""))
      .filter(Boolean);
  }
  return [];
}

export function parseFrontmatter(content: string): ParsedFrontmatter {
  if (!content) {
    return {
      hasFrontmatter: false,
      rawPrefix: "",
      data: {},
      body: "",
      entries: [],
      title: null,
      tags: [],
      error: null,
    };
  }

  const match = FRONTMATTER_RE.exec(content);
  if (!match) {
    if (PARTIAL_FRONTMATTER_RE.test(content)) {
      return {
        hasFrontmatter: true,
        rawPrefix: "",
        data: {},
        body: content,
        entries: [],
        title: null,
        tags: [],
        error: i18n.t("frontmatter.unclosed"),
      };
    }
    return {
      hasFrontmatter: false,
      rawPrefix: "",
      data: {},
      body: content,
      entries: [],
      title: null,
      tags: [],
      error: null,
    };
  }

  const rawPrefix = match[0];
  const rawYaml = match[1];
  const body = content.slice(match[0].length);

  try {
    const loaded = loadYaml(rawYaml);
    if (loaded === null || loaded === undefined) {
      return {
        hasFrontmatter: true,
        rawPrefix,
        data: {},
        body,
        entries: [],
        title: null,
        tags: [],
        error: null,
      };
    }
    if (typeof loaded !== "object" || Array.isArray(loaded)) {
      return {
        hasFrontmatter: true,
        rawPrefix,
        data: {},
        body,
        entries: [],
        title: null,
        tags: [],
        error: i18n.t("frontmatter.invalidMapping"),
      };
    }

    const data = loaded as Record<string, unknown>;
    const entries: FrontmatterEntry[] = Object.entries(data).map(([key, rawValue]) => {
      if (Array.isArray(rawValue)) {
        const items = rawValue.map((x) => formatScalar(x)).filter(Boolean);
        return {
          key,
          rawValue,
          kind: "array",
          displayValue: items.join(", "),
          items,
        };
      }
      if (typeof rawValue === "boolean") {
        return {
          key,
          rawValue,
          kind: "boolean",
          displayValue: rawValue ? i18n.t("common.yes") : i18n.t("common.no"),
        };
      }
      if (rawValue instanceof Date) {
        return {
          key,
          rawValue,
          kind: "date",
          displayValue: dayjs(rawValue).format("YYYY-MM-DD"),
        };
      }
      const str = formatScalar(rawValue);
      if (/^https?:\/\/\S+$/i.test(str)) {
        return {
          key,
          rawValue,
          kind: "url",
          displayValue: str,
        };
      }
      return {
        key,
        rawValue,
        kind: "text",
        displayValue: str,
      };
    });

    const title =
      typeof data.title === "string" && data.title.trim() ? data.title.trim() : null;
    const tags = extractTagsFromMeta(data);

    return {
      hasFrontmatter: true,
      rawPrefix,
      data,
      body,
      entries,
      title,
      tags,
      error: null,
    };
  } catch {
    return {
      hasFrontmatter: true,
      rawPrefix,
      data: {},
      body,
      entries: [],
      title: null,
      tags: [],
      error: i18n.t("frontmatter.invalidYaml"),
    };
  }
}

export function replaceFrontmatterBody(content: string, nextBody: string): string {
  const parsed = parseFrontmatter(content);
  if (!parsed.hasFrontmatter || !parsed.rawPrefix) {
    return nextBody;
  }
  const cleanBody = nextBody.replace(/^\r?\n+/, "");
  if (!cleanBody) {
    return parsed.rawPrefix.trimEnd() + "\n";
  }
  const normalizedPrefix = parsed.rawPrefix.endsWith("\n\n")
    ? parsed.rawPrefix
    : parsed.rawPrefix.endsWith("\n")
      ? `${parsed.rawPrefix}\n`
      : `${parsed.rawPrefix}\n\n`;
  return `${normalizedPrefix}${cleanBody}`;
}

export function serializeFrontmatter(data: Record<string, unknown>, body: string): string {
  const cleanedEntries = Object.entries(data).filter(([k]) => k.trim().length > 0);
  const normalizedBody = body.replace(/^\r?\n+/, "");
  if (cleanedEntries.length === 0) {
    return normalizedBody;
  }

  // Convert Date instances back to YYYY-MM-DD strings so YAML stays concise
  const serializable: Record<string, unknown> = {};
  for (const [k, v] of cleanedEntries) {
    serializable[k] = v instanceof Date ? dayjs(v).format("YYYY-MM-DD") : v;
  }

  const yamlText = dumpYaml(serializable, {
    lineWidth: -1,
    noRefs: true,
    sortKeys: false,
  }).trimEnd();

  return normalizedBody ? `---\n${yamlText}\n---\n\n${normalizedBody}` : `---\n${yamlText}\n---\n`;
}

export function coerceMetaInputValue(
  rawInput: string,
  existingKind?: FrontmatterEntry["kind"],
): unknown {
  const trimmed = rawInput.trim();
  if (existingKind === "array") {
    return trimmed
      .split(/[,，]/)
      .map((item) => item.trim())
      .filter(Boolean);
  }
  if (trimmed === "true") return true;
  if (trimmed === "false") return false;
  if (trimmed.startsWith("[") && trimmed.endsWith("]")) {
    const inner = trimmed.slice(1, -1).trim();
    if (!inner) return [];
    return inner
      .split(/[,，]/)
      .map((item) => item.trim().replace(/^["']|["']$/g, ""))
      .filter(Boolean);
  }
  return trimmed;
}

export function upsertFrontmatterProperty(
  content: string,
  key: string,
  value: unknown,
): string {
  const cleanKey = key.trim();
  if (!cleanKey) return content;
  const parsed = parseFrontmatter(content);
  const nextData = { ...parsed.data, [cleanKey]: value };
  return serializeFrontmatter(nextData, parsed.body);
}

export function removeFrontmatterProperty(content: string, key: string): string {
  const parsed = parseFrontmatter(content);
  if (!parsed.hasFrontmatter) return content;
  const nextData = { ...parsed.data };
  delete nextData[key];
  return serializeFrontmatter(nextData, parsed.body);
}

export function deriveTitleFromContent(content: string): string {
  const fm = parseFrontmatter(content);
  if (fm.title) return fm.title.slice(0, 80);

  for (const rawLine of fm.body.split("\n")) {
    let line = rawLine.trim();
    if (!line) continue;
    line = line
      .replace(/^#{1,6}\s+/, "")
      .replace(/^>\s+/, "")
      .replace(/^-\s+\[[ xX]\]\s+/, "")
      .replace(/^(?:[-*+]|\d+\.)\s+/, "")
      .replace(/[*_`~]+/g, "")
      .trim();
    if (line) return line.slice(0, 80);
  }
  return "";
}
