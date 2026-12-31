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
  level?: number;
  storage_used_bytes?: number;
  storage_quota_bytes?: number | null;
  is_storage_unlimited?: boolean;
  max_file_bytes?: number;
  created_at: string;
}

export interface UserLevelTier {
  level: number;
  code: string;
  name_zh: string;
  name_en: string;
  quota_gb: number | null;
  quota_bytes: number | null;
  max_file_mb?: number;
  max_file_bytes?: number;
  is_hidden?: boolean;
  is_unlimited?: boolean;
}

export interface StorageBreakdown {
  notes_bytes: number;
  todos_bytes: number;
  tasks_bytes: number;
  knowledge_bytes: number;
  memories_bytes: number;
  files_bytes?: number;
  embeddings_bytes: number;
}

export interface UserStorageInfo {
  level: number;
  level_code: string;
  level_name_zh: string;
  level_name_en: string;
  quota_gb: number | null;
  quota_bytes: number | null;
  max_file_mb?: number;
  max_file_bytes?: number;
  is_unlimited?: boolean;
  is_hidden_tier?: boolean;
  used_bytes: number;
  usage_percent: number;
  breakdown: StorageBreakdown;
  tiers: UserLevelTier[];
}

export interface AdminUserItem {
  id: string;
  public_id: string;
  username: string;
  nickname: string | null;
  avatar: AvatarPreset;
  email: string;
  is_superadmin: boolean;
  level: number;
  storage_used_bytes: number;
  storage_quota_bytes: number | null;
  is_storage_unlimited?: boolean;
  breakdown: StorageBreakdown;
  created_at: string;
}

export interface AdminUsersSummary {
  total_users: number;
  total_storage_bytes: number;
  unlimited_users: number;
}

export interface AdminUsersPage {
  items: AdminUserItem[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
  summary: AdminUsersSummary;
}

export interface RegistrationStatus {
  has_users: boolean;
  requires_invite_code: boolean;
}

export type InviteCodeStatus = "active" | "used_up" | "expired";

export interface InviteCode {
  id: string;
  code: string;
  note: string | null;
  status: InviteCodeStatus;
  /** null = unlimited */
  max_uses: number | null;
  used_count: number;
  /** null = never expires */
  expires_at: string | null;
  created_at: string;
}

export interface InviteCodesSummary {
  total_codes: number;
  active_codes: number;
  total_registrations: number;
}

export interface InviteCodesPage {
  items: InviteCode[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
  summary: InviteCodesSummary;
  open_registration: boolean;
}

export interface AuthTokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: User;
}

export type AccessRole = "owner" | "editor" | "viewer";
export type CollaboratorRole = "editor" | "viewer";
export type ShareableResourceType = "note" | "note_group" | "todo_list" | "task_project";

export interface UserBrief {
  id: string;
  public_id: string;
  username: string;
  nickname: string | null;
  remark?: string | null;
  display_name: string;
  avatar: AvatarPreset;
}

export interface FriendUserSearch {
  found: boolean;
  user: UserBrief | null;
  relation: "self" | "friend" | "outgoing_pending" | "incoming_pending" | "none";
  request_id: string | null;
}

export interface FriendItem {
  id: string;
  friend: UserBrief;
  remark: string | null;
  created_at: string;
}

export interface FriendRequest {
  id: string;
  direction: "incoming" | "outgoing";
  peer: UserBrief;
  message: string | null;
  status: "pending" | "accepted" | "rejected" | "cancelled";
  created_at: string;
  responded_at: string | null;
}

export interface FriendSummary {
  friend_count: number;
  pending_incoming_count: number;
}

export interface CollaboratorItem {
  id: string;
  user: UserBrief;
  role: CollaboratorRole;
  created_at: string;
}

export interface ResourceCollaborators {
  resource_type: ShareableResourceType;
  resource_id: string;
  owner: UserBrief;
  my_role: AccessRole;
  collaborators: CollaboratorItem[];
  inherited_from_group_id?: string | null;
  inherited_from_group_name?: string | null;
}

export interface NoteGroup {
  id: string;
  parent_id: string | null;
  name: string;
  sort_order: number;
  note_count: number;
  owner?: UserBrief | null;
  my_role?: AccessRole;
  is_shared_with_me?: boolean;
  collaborator_count?: number;
  created_at: string;
  updated_at: string;
  children: NoteGroup[];
}

export type NoteType = "md" | "txt";

export type EmbeddingItemStatus = "indexed" | "pending" | "disabled";

export interface NoteSummary {
  id: string;
  group_id: string | null;
  title: string;
  note_type: NoteType;
  excerpt: string;
  tags: string[];
  is_pinned: boolean;
  is_shared?: boolean;
  version?: number;
  owner?: UserBrief | null;
  my_role?: AccessRole;
  is_shared_with_me?: boolean;
  collaborator_count?: number;
  last_edited_by?: UserBrief | null;
  embedding_status?: EmbeddingItemStatus;
  source_type: string;
  source_label: string | null;
  created_at: string;
  updated_at: string;
}

export interface Note extends Omit<NoteSummary, "excerpt"> {
  content: string;
}

export interface NoteShare {
  id: string;
  note_id: string;
  note_title: string;
  share_token: string;
  share_path: string;
  is_enabled: boolean;
  has_password: boolean;
  expires_at: string | null;
  is_expired: boolean;
  show_author: boolean;
  view_count: number;
  created_at: string;
  updated_at: string;
}

export interface PublicShareAttachment {
  id: string;
  original_filename: string;
  mime_type: string;
  category: FileCategory;
  size_bytes: number;
  is_image: boolean;
  url: string;
  download_url: string;
}

export interface PublicNoteShare {
  share_token: string;
  requires_password: boolean;
  title: string;
  content: string | null;
  tags: string[];
  updated_at: string | null;
  view_count: number | null;
  author_name: string | null;
  author_avatar: AvatarPreset | null;
  access_token?: string | null;
  attachments?: PublicShareAttachment[];
  inline_images?: PublicShareAttachment[];
}

export type FileResourceType = "note" | "todo" | "task" | "knowledge";
export type FileCategory = "image" | "document" | "media" | "archive" | "other";

export interface FileAsset {
  placement: "attachment" | "inline" | "unlinked";
  id: string;
  tenant_id: string;
  uploaded_by_user_id: string | null;
  uploader?: UserBrief | null;
  resource_type: FileResourceType | null;
  resource_id: string | null;
  resource_title?: string | null;
  original_filename: string;
  mime_type: string;
  extension: string;
  category: FileCategory;
  size_bytes: number;
  sha256: string;
  storage_backend: string;
  is_image: boolean;
  content_url: string;
  signed_url: string;
  download_url: string;
  can_delete: boolean;
  created_at: string;
}

export interface FileListSummary {
  total_files: number;
  total_bytes: number;
  max_file_bytes: number;
  max_file_mb: number;
  storage_backend: string;
}

export interface FileListPage {
  items: FileAsset[];
  inline_images: FileAsset[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
  summary: FileListSummary;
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
  embedding_status?: EmbeddingItemStatus;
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

export type TodoPriority = "low" | "medium" | "high";
export type TodoSmartView = "inbox" | "today" | "upcoming" | "all" | "completed";

export interface TodoList {
  id: string;
  name: string;
  color: string | null;
  sort_order: number;
  pending_count: number;
  total_count: number;
  owner?: UserBrief | null;
  my_role?: AccessRole;
  is_shared_with_me?: boolean;
  collaborator_count?: number;
  created_at: string;
  updated_at: string;
}

export interface TodoSubtask {
  id: string;
  todo_id: string;
  title: string;
  is_completed: boolean;
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export interface TodoItem {
  id: string;
  list_id: string | null;
  list_name?: string | null;
  title: string;
  description: string;
  is_completed: boolean;
  completed_at: string | null;
  priority: TodoPriority;
  due_date: string | null;
  is_overdue: boolean;
  tags: string[];
  linked_note_id: string | null;
  owner?: UserBrief | null;
  my_role?: AccessRole;
  is_shared_with_me?: boolean;
  assignee_user_id?: string | null;
  assignee?: UserBrief | null;
  last_edited_by?: UserBrief | null;
  source_type: string;
  source_label: string | null;
  sort_order: number;
  subtasks: TodoSubtask[];
  created_at: string;
  updated_at: string;
}

export interface TodoViewCounts {
  inbox: number;
  today: number;
  upcoming: number;
  all: number;
  completed: number;
}

export interface TodoPage {
  items: TodoItem[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
  counts: TodoViewCounts;
}

export type TaskIssueType = "task" | "story" | "bug" | "epic";
export type TaskPriority = "low" | "medium" | "high" | "urgent";
export type TaskColumnCategory = "todo" | "in_progress" | "done";
export type TaskSubtaskStatus = "todo" | "in_progress" | "done";
export type TaskSubtaskPriority = "low" | "medium" | "high";

export interface TaskColumn {
  id: string;
  project_id: string;
  name: string;
  category: TaskColumnCategory;
  color: string | null;
  wip_limit: number | null;
  sort_order: number;
  task_count: number;
  created_at: string;
  updated_at: string;
}

export interface TaskProject {
  id: string;
  key: string;
  name: string;
  description: string;
  color: string | null;
  sort_order: number;
  open_count: number;
  total_count: number;
  owner?: UserBrief | null;
  my_role?: AccessRole;
  is_shared_with_me?: boolean;
  collaborator_count?: number;
  columns: TaskColumn[];
  created_at: string;
  updated_at: string;
}

export interface TaskSubtask {
  id: string;
  task_id: string;
  title: string;
  status: TaskSubtaskStatus;
  is_completed: boolean;
  priority: TaskSubtaskPriority;
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export interface TaskItem {
  id: string;
  project_id: string;
  project_key: string;
  project_name: string;
  column_id: string;
  column_name: string;
  column_category: TaskColumnCategory;
  issue_number: number;
  issue_key: string;
  issue_type: TaskIssueType;
  title: string;
  description: string;
  priority: TaskPriority;
  due_date: string | null;
  is_overdue: boolean;
  is_completed: boolean;
  completed_at: string | null;
  tags: string[];
  linked_note_id: string | null;
  owner?: UserBrief | null;
  my_role?: AccessRole;
  is_shared_with_me?: boolean;
  assignee_user_id?: string | null;
  assignee?: UserBrief | null;
  last_edited_by?: UserBrief | null;
  source_type: string;
  source_label: string | null;
  sort_order: number;
  subtasks: TaskSubtask[];
  created_at: string;
  updated_at: string;
}

export interface TaskBoardLane {
  column: TaskColumn;
  tasks: TaskItem[];
}

export interface TaskBoard {
  project: TaskProject;
  lanes: TaskBoardLane[];
  total_tasks: number;
}

export interface TaskPage {
  items: TaskItem[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface SearchHit {
  resource_type: "note" | "todo" | "task" | "knowledge" | "memory";
  id: string;
  title: string;
  snippet: string;
  score: number;
  tags: string[];
  tier: MemoryTier | null;
  note_type: NoteType | null;
  group_id: string | null;
  priority?: TaskPriority | null;
  is_completed?: boolean | null;
  due_date?: string | null;
  issue_key?: string | null;
  project_id?: string | null;
  column_name?: string | null;
  issue_type?: TaskIssueType | null;
  base_name?: string | null;
  passage_index?: number | null;
  page?: number | null;
  headings?: string | null;
  is_shared_with_me?: boolean;
  my_role?: AccessRole;
  owner_name?: string | null;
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
  resource_type:
    | "note"
    | "note_group"
    | "memory"
    | "todo"
    | "todo_list"
    | "todo_subtask"
    | "task"
    | "task_project"
    | "task_column"
    | "task_subtask"
    | "knowledge_base"
    | "knowledge_document"
    | "file"
    | "invite_code"
    | "embedding_model";
  id: string;
  title: string;
  preview: string;
  deleted_at: string;
  extra: Record<string, string | number | null>;
}

export type EmbeddingProvider = "openrouter" | "bailian" | "custom";

export interface EmbeddingModel {
  id: string;
  provider: EmbeddingProvider;
  base_url: string;
  has_api_key: boolean;
  api_key_masked: string | null;
  model: string;
  dimensions: number | null;
  is_active: boolean;
  last_indexed_at: string | null;
}

export interface EmbeddingOverview {
  models: EmbeddingModel[];
  indexed_count: number;
  indexable_count: number;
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
  indexed_documents: number;
  skipped: number;
  errors: number;
  stopped: boolean;
  message: string;
  error: string | null;
  next_cursor: string | null;
}

export type McpScope =
  | "notes:read"
  | "notes:write"
  | "todos:read"
  | "todos:write"
  | "tasks:read"
  | "tasks:write"
  | "knowledge:read"
  | "knowledge:write"
  | "memories:read"
  | "memories:write"
  | "friends:read"
  | "friends:write"
  | "account:read"
  | "account:write";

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

export interface AuditLogPage {
  items: AuditLog[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface KnowledgeBase {
  id: string;
  name: string;
  description: string;
  color?: string | null;
  document_count: number;
  created_at: string;
  updated_at: string;
}

export type KnowledgeDocumentStatus = "pending" | "parsing" | "indexing" | "ready" | "failed";

export interface KnowledgeDocument {
  id: string;
  base_id: string;
  base_name: string;
  title: string;
  kind: "file" | "text" | "web";
  source_url: string | null;
  tags: string[];
  status: KnowledgeDocumentStatus;
  error: string | null;
  index_error: string | null;
  char_count: number;
  page_count: number | null;
  passage_count: number;
  indexed_count: number;
  file: {
    id: string;
    filename: string;
    size_bytes: number;
    mime_type: string;
    signed_url: string;
    download_url: string;
  } | null;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeDocumentContent {
  document_id: string;
  base_id: string;
  base_name: string;
  title: string;
  tags: string[];
  text: string;
  updated_at: string;
}

export interface KnowledgeDocumentPage {
  items: KnowledgeDocument[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
  semantic: boolean;
  failed_count?: number;
  unindexed_count?: number;
}

export interface KnowledgePassage {
  index: number;
  page: number | null;
  headings: string;
  lead: string;
  text: string;
  follows_directly: boolean;
  page_breaks: { page: number; offset: number }[];
}

export interface KnowledgePassagePage {
  document_id: string;
  title: string;
  is_markdown: boolean;
  items: KnowledgePassage[];
  total: number;
}

export interface KnowledgeSearchHit {
  document_id: string;
  title: string;
  base_id: string;
  base_name: string;
  tags: string[];
  passage_index: number;
  page: number | null;
  headings: string;
  text: string;
  score: number;
  updated_at: string;
}

export interface KnowledgeSearchResponse {
  query: string;
  search_mode: "hybrid" | "keyword";
  fallback_reason: string | null;
  hits: KnowledgeSearchHit[];
}
