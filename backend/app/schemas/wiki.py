from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

LlmProvider = Literal[
    "openrouter",
    "openai",
    "anthropic",
    "deepseek",
    "zhipu",
    "kimi",
    "volcengine",
    "bailian",
    "custom",
]


# ---------------------------------------------------------------------------
# Wikilinks, Backlinks & Source Citations
# ---------------------------------------------------------------------------


class NoteLinkOut(BaseModel):
    id: str
    target_type: Literal["note", "knowledge"]
    target_note_id: str | None = None
    target_knowledge_doc_id: str | None = None
    target_ref: str
    display_text: str | None = None
    resolved_title: str | None = None
    is_broken: bool = False
    context_snippet: str = ""


class BacklinkOut(BaseModel):
    note_id: str
    title: str
    group_id: str | None = None
    context_snippet: str = ""
    updated_at: datetime


class CitedSourceOut(BaseModel):
    document_id: str
    base_id: str
    title: str
    kind: Literal["file", "text", "web"]
    source_url: str | None = None
    display_text: str | None = None
    context_snippet: str = ""


class NoteLinksOut(BaseModel):
    outlinks: list[NoteLinkOut] = Field(default_factory=list)
    backlinks: list[BacklinkOut] = Field(default_factory=list)
    cited_sources: list[CitedSourceOut] = Field(default_factory=list)


class KnowledgeCitationOut(BaseModel):
    note_id: str
    title: str
    group_id: str | None = None
    is_wiki: bool = False
    display_text: str | None = None
    context_snippet: str = ""
    updated_at: datetime


# ---------------------------------------------------------------------------
# Note Revisions & Surgical Patch
# ---------------------------------------------------------------------------


class NoteRevisionOut(BaseModel):
    id: str
    note_id: str
    version: int
    title: str
    content: str
    change_source: Literal["human", "mcp", "llm_wiki", "restore"]
    change_summary: str | None = None
    created_at: datetime


class NotePatchRequest(BaseModel):
    old_text: str = Field(min_length=1)
    new_text: str = ""
    replace_all: bool = False
    expected_version: int | None = None
    change_summary: str | None = Field(default=None, max_length=300)


# ---------------------------------------------------------------------------
# Chat LLM Model Configuration (Mode B)
# ---------------------------------------------------------------------------


class LlmModelIn(BaseModel):
    provider: LlmProvider
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    model: str = Field(min_length=1, max_length=255)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    top_p: float | None = Field(default=None, ge=0.0, le=1.0)
    max_tokens: int | None = Field(default=None, ge=128, le=128000)
    timeout_seconds: int | None = Field(default=None, ge=10, le=600)
    context_length: int | None = Field(
        default=None,
        ge=2000,
        le=10_000_000,
        description="In tokens. Found out by itself if it is left out.",
    )


class LlmModelTest(BaseModel):
    model_id: str | None = None
    provider: LlmProvider
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    model: str = Field(min_length=1, max_length=255)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    top_p: float | None = Field(default=None, ge=0.0, le=1.0)
    max_tokens: int | None = Field(default=None, ge=128, le=128000)
    timeout_seconds: int | None = Field(default=None, ge=10, le=600)


class LlmModelOut(BaseModel):
    id: str
    provider: LlmProvider
    base_url: str
    has_api_key: bool
    api_key_hint: str | None = None
    model: str
    temperature: float | None = None
    top_p: float | None = None
    max_tokens: int | None = None
    timeout_seconds: int | None = None
    context_length: int | None = None
    # What the provider says, used unless `context_length` is set.
    detected_context_length: int | None = None
    is_active: bool
    last_tested_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class LlmActiveUpdate(BaseModel):
    model_id: str | None = None


class LlmOverviewOut(BaseModel):
    models: list[LlmModelOut] = Field(default_factory=list)
    web_search_providers: list[LlmProvider] = Field(
        default_factory=list, description="Search the web with the key of the model."
    )


class LlmTestResponse(BaseModel):
    ok: bool
    latency_ms: int
    reply_preview: str | None = None
    error: str | None = None


class LlmRemoteModelsRequest(BaseModel):
    model_id: str | None = None
    provider: LlmProvider
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)


class LlmRemoteModelItem(BaseModel):
    id: str
    name: str | None = None
    owned_by: str | None = None
    context_length: int | None = None


class LlmRemoteModelsResponse(BaseModel):
    ok: bool
    models: list[LlmRemoteModelItem] = Field(default_factory=list)
    error: str | None = None


# ---------------------------------------------------------------------------
# Wiki Config, Lint, Compile & Query
# ---------------------------------------------------------------------------


class WikiConfigOut(BaseModel):
    wiki_group_id: str | None = None
    wiki_group_name: str | None = None
    custom_schema: str = ""
    effective_schema: str
    auto_embedding: bool = False
    auto_wiki_compile: bool = False
    auto_wiki_organize: bool = False
    has_active_llm: bool = False
    active_llm_model: str | None = None
    supports_web_search: bool = False


class WikiConfigUpdate(BaseModel):
    wiki_group_id: str | None = None
    custom_schema: str | None = Field(default=None, max_length=12000)
    auto_embedding: bool | None = None
    auto_wiki_compile: bool | None = None
    auto_wiki_organize: bool | None = None


class WikiHeldItemOut(BaseModel):
    kind: Literal["document", "note"]
    id: str
    title: str
    # About how many requests it takes, each for one part.
    parts: int


class WikiHeldRequest(BaseModel):
    """What to do with items that are too long to be compiled without being asked."""

    action: Literal["start", "skip"]
    ids: list[str] = Field(min_length=1, max_length=200)


class AutomationStatusOut(BaseModel):
    auto_embedding: bool = False
    auto_wiki_compile: bool = False
    has_active_embedding: bool = False
    active_embedding_model: str | None = None
    embedding_indexed_count: int = 0
    embedding_total_count: int = 0
    embedding_running: bool = False
    embedding_last_error: str | None = None
    # Set if the vectors that failed are computed again.
    embedding_retry_at: datetime | None = None
    has_active_llm: bool = False
    active_llm_model: str | None = None
    wiki_compiled_docs: int = 0
    wiki_uncompiled_docs: int = 0
    # Documents and notes that a build has to handle, also while it is switched off.
    wiki_unbuilt_count: int = 0
    # All documents and notes outside of the Wiki that have text.
    wiki_source_count: int = 0
    wiki_queue_pending: int = 0
    wiki_running: bool = False
    # One build of everything was asked for and is not through yet.
    wiki_build_requested: bool = False
    wiki_current_item: str | None = None
    wiki_last_error: str | None = None
    # Where the current item is, if it is a long one that is compiled in parts.
    wiki_current_part: int | None = None
    wiki_current_parts: int | None = None
    # Too long to be compiled without being asked.
    wiki_held_items: list[WikiHeldItemOut] = Field(default_factory=list)
    # Set if the item that failed last is tried again.
    wiki_retry_at: datetime | None = None
    wiki_failed_count: int = 0
    auto_wiki_organize: bool = False
    wiki_organized_at: datetime | None = None


class WikiTopicAssignment(BaseModel):
    note_id: str
    # None takes the entry out of its topic. A topic that does not exist yet is created.
    topic: str | None = Field(default=None, max_length=60)
    # Chosen by the user: the model does not move the entry elsewhere.
    pinned: bool = False


class WikiTopicAssignRequest(BaseModel):
    assignments: list[WikiTopicAssignment] = Field(min_length=1, max_length=2000)
    # Confirms a suggestion, so the topics need no other look until there are new entries.
    reviewed: bool = False


class WikiTopicRenameRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class WikiTopicsChangedOut(BaseModel):
    changed: int


class WikiTopicSuggestionOut(BaseModel):
    note_id: str
    title: str
    current: str | None = None
    topic: str | None = None


class WikiTopicSuggestOut(BaseModel):
    suggestions: list[WikiTopicSuggestionOut] = Field(default_factory=list)
    # Entries without a topic that did not fit into this request.
    remaining: int = 0


class WikiBrokenLinkOut(BaseModel):
    source_note_id: str
    source_note_title: str
    target_type: Literal["note", "knowledge"]
    target_ref: str
    display_text: str | None = None
    context_snippet: str = ""


class WikiOrphanNoteOut(BaseModel):
    note_id: str
    title: str
    group_id: str | None = None
    updated_at: datetime


class WikiUncompiledDocOut(BaseModel):
    document_id: str
    base_id: str
    title: str
    kind: Literal["file", "text", "web"]
    char_count: int = 0
    updated_at: datetime


class WikiSemanticIssueOut(BaseModel):
    severity: Literal["warning", "info"] = "warning"
    kind: Literal["contradiction", "stale", "missing_link", "duplicate", "suggestion"] = "suggestion"
    title: str
    detail: str
    note_titles: list[str] = Field(default_factory=list)


class WikiLintStatsOut(BaseModel):
    total_notes: int = 0
    total_links: int = 0
    broken_link_count: int = 0
    orphan_note_count: int = 0
    cited_document_count: int = 0
    uncompiled_document_count: int = 0


class WikiLintOut(BaseModel):
    group_id: str | None = None
    stats: WikiLintStatsOut
    broken_links: list[WikiBrokenLinkOut] = Field(default_factory=list)
    orphan_notes: list[WikiOrphanNoteOut] = Field(default_factory=list)
    uncompiled_documents: list[WikiUncompiledDocOut] = Field(default_factory=list)
    semantic_issues: list[WikiSemanticIssueOut] = Field(default_factory=list)
    # The model reads a large Wiki in steps: send `next_cursor` back to go on.
    next_cursor: str | None = None
    checked_entries: int = 0
    total_entries: int = 0


class WikiLintRequest(BaseModel):
    group_id: str | None = None
    use_llm: bool = False
    cursor: str | None = Field(default=None, max_length=40)


class WikiCompileRequest(BaseModel):
    document_ids: list[str] = Field(default_factory=list, max_length=50)
    note_ids: list[str] = Field(default_factory=list, max_length=50)
    wiki_group_id: str | None = None
    instruction: str | None = Field(default=None, max_length=2000)


class WikiCompiledNoteOut(BaseModel):
    note_id: str
    title: str
    action: Literal["created", "updated", "unchanged"]
    summary: str = ""


class WikiSourceProgressOut(BaseModel):
    kind: Literal["document", "note"]
    id: str
    title: str
    parts_done: int
    # An estimate until the last part is done.
    parts_total: int
    # Parts that the model refused to work with.
    refused_parts: int = 0


class WikiCompileResultOut(BaseModel):
    """What one step has done. Long sources, or many of them, take several steps: as long as
    `complete` is false, send the pending ids again."""

    wiki_group_id: str
    summary: str
    notes: list[WikiCompiledNoteOut] = Field(default_factory=list)
    complete: bool = True
    pending_document_ids: list[str] = Field(default_factory=list)
    pending_note_ids: list[str] = Field(default_factory=list)
    progress: list[WikiSourceProgressOut] = Field(default_factory=list)
    skipped_titles: list[str] = Field(
        default_factory=list, description="Sources without any text to compile."
    )
    index_note_id: str | None = None
    log_note_id: str | None = None


class WikiQueryTurn(BaseModel):
    question: str = Field(max_length=2000)
    answer: str = Field(max_length=100_000)


class WikiQueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    group_id: str | None = None
    history: list[WikiQueryTurn] = Field(
        default_factory=list, max_length=50, description="Earlier turns, for a follow-up question."
    )
    use_web: bool = Field(default=False, description="Also search the web.")


class WikiQueryStepOut(BaseModel):
    """Something that was looked up for an answer."""

    id: int
    kind: Literal["search", "note", "document", "links", "web_search", "web_page"]
    label: str
    status: Literal["running", "done", "failed"] = "running"
    found: int | None = Field(default=None, description="Results of a search.")


class WikiWebSourceOut(BaseModel):
    url: str
    title: str


class WikiQueryOut(BaseModel):
    answer: str
    suggested_title: str
    cited_notes: list[BacklinkOut] = Field(default_factory=list)
    cited_documents: list[CitedSourceOut] = Field(default_factory=list)
    web_sources: list[WikiWebSourceOut] = Field(default_factory=list)
    steps: list[WikiQueryStepOut] = Field(default_factory=list)
    single_pass: bool = Field(
        default=False,
        description="The model cannot use tools: it only saw the first search, and nothing of the web.",
    )
    shortened: bool = Field(
        default=False, description="Not all that was found fitted into the context of the model."
    )
    incomplete: bool = Field(
        default=False, description="The answer was still not finished after going on several times."
    )


class WikiEntryCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1)
    summary: str | None = Field(default=None, max_length=200, description="For the index.")
    topic_id: str | None = Field(default=None, description="A folder in the Wiki.")
    tags: list[str] = Field(default_factory=list)


class WikiSaveAnswerRequest(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1)
    wiki_group_id: str | None = None
    tags: list[str] = Field(default_factory=list)
