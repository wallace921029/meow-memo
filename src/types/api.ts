export const AVATAR_PRESETS = [
  "lilac", "ginger", "snow", "midnight", "calico", "mint", "peach", "mocha",
  "tux", "berry", "latte", "sunny", "sailor", "panda", "cherry", "honey",
  "pumpkin", "cloud", "lucky", "melon", "cookie", "pearl", "frog", "royal",
] as const;

export type AvatarPreset = (typeof AVATAR_PRESETS)[number];

export interface UserProfile {
  nickname: string | null;
  avatar: AvatarPreset;
}

export interface User extends UserProfile {
  id: string;
  readonly uuid: string;
  readonly public_id: string;
  username: string;
  email: string;
  is_superadmin: boolean;
  created_at: string;
}

export interface RegistrationStatus {
  has_users: boolean;
  requires_invite_code: boolean;
}

export interface InviteCodeInfo {
  invite_code: string;
  usage_count: number;
  updated_at: string;
}

export interface AuthTokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: User;
}

export interface NoteGroup {
  id: string;
  parent_id: string | null;
  name: string;
  sort_order: number;
  note_count: number;
  created_at: string;
  updated_at: string;
  children: NoteGroup[];
}

export type NoteType = "md" | "txt";

export interface NoteSummary {
  id: string;
  group_id: string | null;
  title: string;
  note_type: NoteType;
  excerpt: string;
  tags: string[];
  is_pinned: boolean;
  source_type: string;
  source_label: string | null;
  created_at: string;
  updated_at: string;
}

export interface Note extends Omit<NoteSummary, "excerpt"> {
  content: string;
}

export type MemoryTier = "short" | "mid" | "long";
export type MemoryStatus = "active" | "promoted" | "archived";

export interface Memory {
  id: string;
  tier: MemoryTier;
  summary: string | null;
  content: string;
  importance: number;
  tags: string[];
  status: MemoryStatus;
  is_expired: boolean;
  expires_at: string | null;
  linked_note_id: string | null;
  promoted_from_ids: string[];
  source_type: string;
  source_label: string | null;
  access_count: number;
  last_accessed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface MemoryPromoteResponse {
  promoted_memory: Memory;
  source_memories: Memory[];
}

export interface MemoryPage {
  items: Memory[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface SearchHit {
  resource_type: "note" | "memory";
  id: string;
  title: string;
  snippet: string;
  score: number;
  tags: string[];
  tier: MemoryTier | null;
  note_type: NoteType | null;
  group_id: string | null;
  updated_at: string;
}

export interface SearchResponse {
  query: string;
  search_mode: "hybrid" | "keyword";
  fallback_reason: string | null;
  total: number;
  hits: SearchHit[];
}

export interface TrashItem {
  resource_type: "note" | "memory" | "note_group";
  id: string;
  title: string;
  preview: string;
  deleted_at: string;
  extra: Record<string, string | number | null>;
}

export interface EmbeddingConfig {
  base_url: string;
  has_api_key: boolean;
  api_key_masked: string | null;
  model: string;
  dimensions: number | null;
  is_enabled: boolean;
  last_indexed_at: string | null;
  indexed_count: number;
}

export interface EmbeddingTestResponse {
  ok: boolean;
  message: string;
  dimensions: number | null;
  latency_ms: number | null;
}

export interface ReindexResponse {
  ok: boolean;
  indexed_notes: number;
  indexed_memories: number;
  skipped: number;
  errors: number;
  message: string;
}

export type McpScope = "notes:read" | "notes:write" | "memories:read" | "memories:write";

export interface McpApiKey {
  id: string;
  name: string;
  key_prefix: string;
  raw_key: string | null;
  scopes: McpScope[];
  last_used_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
  created_at: string;
}

export interface McpApiKeyCreated extends McpApiKey {
  raw_key: string;
}

export interface AuditLog {
  id: string;
  actor_type: "user" | "mcp";
  api_key_id: string | null;
  api_key_name: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  summary: string;
  created_at: string;
}
