"""The pages of a Wiki that are maintained by the system: its table of contents and change log."""

from __future__ import annotations

from collections.abc import Sequence

WIKI_INDEX_TAG = "wiki-index"
WIKI_LOG_TAG = "wiki-log"

WIKI_SYSTEM_TITLES = frozenset({"index", "index.md", "log", "log.md"})
_SYSTEM_TAGS = frozenset({WIKI_INDEX_TAG, WIKI_LOG_TAG})


def is_wiki_system_title(title: str) -> bool:
    """Only meaningful for notes known to be in the Wiki."""
    return title.strip().lower() in WIKI_SYSTEM_TITLES


def is_wiki_system_page(title: str, tags: Sequence[str] | None) -> bool:
    """For any note. The tag tells the page from an ordinary note that is called "index"."""
    return is_wiki_system_title(title) and not _SYSTEM_TAGS.isdisjoint(tags or ())
