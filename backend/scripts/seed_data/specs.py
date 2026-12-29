"""Shared spec types for the dev seed dataset."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from textwrap import dedent

# Marker tag put on every seeded note / memory so the data is recognisable in
# the UI and can be cleaned up again (`seed_dev_data.py --reset / --clean`).
SEED_TAG = "测试数据"


def d(days: float = 0, hours: float = 0) -> timedelta:
    """Age of an item, e.g. ``d(3, 12)`` = created 3 days and 12 hours ago."""
    return timedelta(days=days, hours=hours)


def md(text: str) -> str:
    """Dedent a triple-quoted body so nested definitions stay readable."""
    return dedent(text).strip("\n")


@dataclass
class NoteSpec:
    key: str
    body: str
    title: str = ""  # "" -> derived from frontmatter / first content line
    group: str | None = None  # group path, e.g. "工作/Meow Memo/设计文档"
    note_type: str = "md"  # "md" | "txt"
    tags: list[str] = field(default_factory=list)
    pinned: bool = False
    source: str | None = None  # MCP key label -> note is marked as AI-written
    created: timedelta = timedelta(0)
    edited: timedelta | None = None
    trashed: bool = False


@dataclass
class MemorySpec:
    key: str
    content: str
    tags: list[str] = field(default_factory=list)
    summary: str | None = None
    tier: str = "short"  # "short" | "mid" | "long"
    importance: int = 3
    ttl_days: int | None = None  # None -> tier default (7d for short); 0 -> never
    expires_at: timedelta | None = None  # explicit expiry, relative to creation time
    linked: str | None = None  # NoteSpec.key
    source: str | None = None  # MCP key label -> memory is marked as AI-written
    created: timedelta = timedelta(0)
    edited: timedelta | None = None
    accesses: int = 0
    archived: bool = False
    trashed: bool = False
