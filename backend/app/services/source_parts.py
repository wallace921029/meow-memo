"""Cuts a long text into parts that fit into a request, and finds the parts of one that matter."""

from __future__ import annotations

import math
import re

from app.services.chunking import split_markdown
from app.services.llm_limits import count_tokens

_FENCE = re.compile(r"^[ \t]*(?:```|~~~)", re.MULTILINE)
_HEADING = re.compile(r"^(#{1,6})[ \t]+(\S.*)$", re.MULTILINE)
# Where to cut, the best places first.
_BREAKS = (
    re.compile(r"(?=^#{1,3}[ \t]+\S)", re.MULTILINE),
    re.compile(r"(?=^#{4,6}[ \t]+\S)", re.MULTILINE),
    re.compile(r"\n[ \t]*\n"),
    re.compile(r"\n"),
    re.compile(r"[。！？；!?]|\.(?=\s)"),
    re.compile(r"[\s，、,]"),
)


def count_parts(text: str, max_tokens: int) -> int:
    return math.ceil(count_tokens(text) / max_tokens) if text.strip() else 0


def _fitting(text: str, start: int, max_tokens: int) -> int:
    """How far a part that begins at `start` can go."""
    low, high = start + 1, min(len(text), start + max_tokens * 8)
    if count_tokens(text[start:high]) <= max_tokens:
        return high
    while low < high:
        middle = (low + high + 1) // 2
        if count_tokens(text[start:middle]) <= max_tokens:
            low = middle
        else:
            high = middle - 1
    return low


def cut_part(text: str, start: int, max_tokens: int) -> int:
    """The end of the part of `text` that begins at `start`, at the best place to cut.

    The rest is divided evenly, so that no tiny part is left at the end.
    """
    rest = count_tokens(text[start:])
    if rest <= max_tokens:
        return len(text)
    furthest = _fitting(text, start, max_tokens)
    wished = min(furthest, _fitting(text, start, math.ceil(rest / math.ceil(rest / max_tokens))))
    earliest = start + (wished - start) * 7 // 10
    for pattern in _BREAKS:
        places = [m.end() for m in pattern.finditer(text, earliest, furthest) if m.end() > start]
        if places:
            return min(places, key=lambda place: abs(place - wished))
    return wished


def heading_path(text: str, position: int) -> list[str]:
    """The headings of the section that `position` is in."""
    path: list[tuple[int, str]] = []
    fences = [m.start() for m in _FENCE.finditer(text, 0, position)]
    inside = 0
    for found in _HEADING.finditer(text, 0, position):
        while inside < len(fences) and fences[inside] < found.start():
            inside += 1
        if inside % 2:
            continue  # A comment within a block of code.
        level = len(found[1])
        path = [item for item in path if item[0] < level] + [(level, found[2].strip(" #")[:80])]
    return [title for _, title in path]


def _pairs(text: str) -> set[str]:
    text = "".join(text.lower().split())
    return {text[i : i + 2] for i in range(len(text) - 1)}


def relevant_excerpt(content: str, subject: str, max_tokens: int) -> str:
    """The beginning of a long text and those of its passages that are about `subject`, in order."""
    if count_tokens(content) <= max_tokens:
        return content
    wanted = _pairs(subject)
    chunks = split_markdown(content, len(content))

    def score(index: int) -> float:
        pairs = _pairs(content[chunks[index].start : chunks[index].end])
        return len(pairs & wanted) / math.sqrt(len(pairs) or 1)

    order = [0, *sorted(range(1, len(chunks)), key=score, reverse=True)] if chunks else []
    chosen: list[int] = []
    left = max_tokens
    for index in order:
        # What tells about a gap needs some room as well.
        size = count_tokens(content[chunks[index].start : chunks[index].end]) + 20
        if size <= left:
            chosen.append(index)
            left -= size
    shown: list[str] = []
    position = 0
    for index in sorted(chosen):
        chunk = chunks[index]
        if gap := len(content[position : chunk.start].strip()):
            shown.append(f"…（此处有 {gap} 字未显示，会原样保留）…\n")
        shown.append(content[chunk.start : chunk.end])
        position = chunk.end
    if gap := len(content[position:].strip()):
        shown.append(f"\n…（此处有 {gap} 字未显示，会原样保留）…")
    return "".join(shown)
