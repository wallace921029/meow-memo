from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.schemas.todos import _validate_list_color

DocumentStatus = Literal["pending", "parsing", "indexing", "ready", "failed"]

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class KnowledgeBaseCreate(BaseModel):
    name: Name
    description: Description = ""
    color: str | None = Field(default=None, max_length=24)

    @field_validator("color")
    @classmethod
    def _v_color(cls, v: str | None) -> str | None:
        return _validate_list_color(v)


class KnowledgeBaseUpdate(BaseModel):
    name: Name | None = None
    description: Description | None = None
    color: str | None = Field(default=None, max_length=24)

    @field_validator("color")
    @classmethod
    def _v_color(cls, v: str | None) -> str | None:
        return _validate_list_color(v)


class KnowledgeBaseOut(BaseModel):
    id: str
    name: str
    description: str
    color: str | None = None
    document_count: int = 0
    created_at: datetime
    updated_at: datetime


class KnowledgeTextCreate(BaseModel):
    base_id: str
    title: Title
    text: str = Field(min_length=1, max_length=1_000_000)
    tags: list[str] = Field(default_factory=list, max_length=20)


class KnowledgeUrlCreate(BaseModel):
    base_id: str
    url: str = Field(min_length=1, max_length=4000)
    tags: list[str] = Field(default_factory=list, max_length=20)


class KnowledgeDocumentUpdate(BaseModel):
    base_id: str | None = Field(default=None, description="Move to another base.")
    title: Title | None = None
    tags: list[str] | None = Field(default=None, max_length=20)
    text: str | None = Field(
        default=None,
        min_length=1,
        max_length=1_000_000,
        description="Updated body text (only for text documents).",
    )


class KnowledgeDocumentContentOut(BaseModel):
    document_id: str
    base_id: str
    base_name: str
    title: str
    tags: list[str]
    text: str
    updated_at: datetime


class KnowledgeFileOut(BaseModel):
    id: str
    filename: str
    size_bytes: int
    mime_type: str
    signed_url: str
    download_url: str


class KnowledgeDocumentOut(BaseModel):
    id: str
    base_id: str
    base_name: str
    title: str
    kind: Literal["file", "text", "web"]
    source_url: str | None = Field(description="The web page it was imported from.")
    tags: list[str]
    status: DocumentStatus
    error: str | None = Field(description="Why the text could not be read.")
    index_error: str | None = Field(
        description="Why vectors are missing. The document is then found by keywords only."
    )
    char_count: int
    page_count: int | None
    passage_count: int
    # Passages with a vector of the embedding model in use.
    indexed_count: int
    file: KnowledgeFileOut | None
    created_at: datetime
    updated_at: datetime


class KnowledgeDocumentPage(BaseModel):
    items: list[KnowledgeDocumentOut]
    total: int
    limit: int
    offset: int
    has_more: bool
    semantic: bool = Field(description="Whether an embedding model is in use.")
    failed_count: int = Field(default=0, description="Failed documents in the current scope.")
    unindexed_count: int = Field(
        default=0, description="Ready documents missing vectors for the active embedding model."
    )


class KnowledgePageBreak(BaseModel):
    page: int
    offset: int = Field(description="Where the page begins in the text of the passage.")


class KnowledgePassageOut(BaseModel):
    index: int
    page: int | None
    headings: str
    lead: str = Field(description="Context from before the passage, such as a table header.")
    text: str
    follows_directly: bool = Field(
        description="Nothing was left out before this passage, so append it as it is."
    )
    page_breaks: list[KnowledgePageBreak] = Field(
        description="Pages that begin in this passage. Nothing follows the mark of a page without text."
    )


class KnowledgePassagePage(BaseModel):
    document_id: str
    title: str
    # Extracted PDF and plain text must not be rendered as Markdown.
    is_markdown: bool
    items: list[KnowledgePassageOut]
    total: int


class KnowledgeSearchHit(BaseModel):
    document_id: str
    title: str
    base_id: str
    base_name: str
    tags: list[str]
    passage_index: int
    page: int | None
    headings: str
    text: str
    score: float
    updated_at: datetime


class KnowledgeSearchResponse(BaseModel):
    query: str
    search_mode: Literal["hybrid", "keyword"]
    fallback_reason: str | None = None
    hits: list[KnowledgeSearchHit]
