"""Cut a Markdown text into chunks that each hold one coherent piece of meaning.

Neither paragraphs nor a fixed length decide where to cut:

1. The text is read as units that must stay whole: a sentence, a list item, a small table or
   code block. A heading belongs to what follows it. Tiny neighbours are joined right away.
2. Every gap between two units has a price for cutting there. It is low where the author
   already separated topics (headings, rules), higher between paragraphs, high inside one.
3. Every chunk has a price for being far from TARGET, and for running across a heading.
4. The cheapest way to cut the whole note wins (dynamic programming). So a one-word paragraph
   joins its neighbours, and a long paragraph is cut between sentences near its middle instead
   of leaving a stump at the end.

Sizes are estimated tokens. MAX is only exceeded by the repeated context a chunk starts with.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

TARGET = 400
MAX = 640
# Units smaller than this are joined with their neighbour before choosing the cuts.
TINY = 16
# Context repeated from before the chunk (previous sentence, table header, parent list item).
MAX_LEAD = 60
# Bounds the work for unusual notes with a huge number of tiny sections.
MAX_UNITS = 64
# As much as a document may have. The rest of an even longer note is found by keyword only.
MAX_CHARS = 3_000_000

# Price of cutting before a unit.
CUT_HEADING = 0.0
CUT_RULE = 0.03
CUT_PARAGRAPH = 0.1
CUT_ITEM = 0.25
CUT_LINE = 0.35
CUT_NESTED_ITEM = 0.45
CUT_SENTENCE = 0.6
CUT_CLAUSE = 1.5
CUT_ANYWHERE = 3.0
# Price of a heading in the middle of a chunk, by level.
CROSS_HEADING = {1: 0.3, 2: 0.2, 3: 0.1}
CROSS_MINOR_HEADING = 0.05

_HEADING = re.compile(r"\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
# A line that is bold as a whole is commonly used as a heading.
_BOLD_LINE = re.compile(r"\s*(\*\*|__)([^*_]{1,60})\1[:：]?\s*$")
_FENCE = re.compile(r"\s*(`{3,}|~{3,})")
_RULE = re.compile(r"\s{0,3}([-*_])(\s*\1){2,}\s*$")
_ITEM = re.compile(r"(\s*)(?:[-*+]|\d{1,3}[.)、])\s+\S")
_TABLE_ROW = re.compile(r"\s*\|")
_CLOSERS = "”’」』）》】)\\]\"'*_"
_SENTENCE_END = re.compile(
    rf"[。！？；…]+[{_CLOSERS}]*|[!?]+[{_CLOSERS}]*(?=\s|$)|\.[{_CLOSERS}]*(?=\s)"
)
_ABBREVIATION = re.compile(r"(?:\b[A-Za-z]|\b(?:Mr|Mrs|Ms|Dr|Prof|St|vs|etc|No|Fig|cf|al))$")
_CLAUSE_END = re.compile(r"[，、：,:;]+(?=\s|[^\x00-\x7f])|[，、：]+")


@dataclass(frozen=True)
class Chunk:
    """`text[start:end]` plus the context needed to understand it alone."""

    start: int
    end: int
    headings: tuple[str, ...] = ()
    lead: str = ""


@dataclass
class _Unit:
    start: int
    end: int
    tokens: int
    cut: float
    headings: tuple[str, ...] = ()
    # Level of the heading this unit starts with.
    level: int | None = None
    lead: str = ""


def estimate_tokens(text: str) -> int:
    """About one token per CJK character and one per four other characters."""
    wide = other = 0
    for char in text:
        if char >= "\u2e80":
            wide += 1
        elif not char.isspace():
            other += 1
    return wide + (other + 3) // 4


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if estimate_tokens(text) <= MAX_LEAD else ""


def _spans(text: str, start: int, end: int, stops: Iterator[int]) -> list[tuple[int, int]]:
    spans, last = [], start
    for stop in stops:
        if last < stop < end and text[last:stop].strip():
            spans.append((last, stop))
            last = stop
    if text[last:end].strip():
        spans.append((last, end))
    return spans


def _sentences(text: str, start: int, end: int) -> list[tuple[int, int]]:
    def stops() -> Iterator[int]:
        for match in _SENTENCE_END.finditer(text, start, end):
            if match[0][0] == "." and _ABBREVIATION.search(text, max(start, match.start() - 5), match.start()):
                continue
            yield match.end()

    return _spans(text, start, end, stops())


def _pieces(text: str, start: int, end: int) -> Iterator[tuple[int, int, float]]:
    """Split a span that is too long for one chunk: between clauses, or anywhere as a last resort."""
    clauses = _spans(text, start, end, (m.end() for m in _CLAUSE_END.finditer(text, start, end)))
    for clause_start, clause_end in clauses:
        cut = CUT_CLAUSE
        remaining = estimate_tokens(text[clause_start:clause_end])
        while remaining > MAX:
            # No token estimate exceeds one per character, so this many always fit.
            stop = clause_start + TARGET
            space = text.rfind(" ", clause_start + TARGET // 2, stop)
            stop = space + 1 if space > 0 else stop
            yield clause_start, stop, cut
            remaining -= estimate_tokens(text[clause_start:stop])
            clause_start, cut = stop, CUT_ANYWHERE
        yield clause_start, clause_end, cut


class _Reader:
    """Turns Markdown into units."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.units: list[_Unit] = []
        self.path: list[tuple[int, str]] = []
        self.cut = CUT_PARAGRAPH
        # A heading waiting for the content it belongs to: start, level, headings above it.
        self.heading: tuple[int, int, tuple[str, ...], float] | None = None

    def add(self, start: int, end: int, cut: float, lead: str = "") -> None:
        """Add a unit. `self.cut` is what lies before it, such as a blank line or a heading."""
        if not self.text[start:end].strip():
            return
        cut, self.cut = min(cut, self.cut), CUT_ANYWHERE
        headings = tuple(title for _, title in self.path)
        level = None
        if self.heading is not None:
            start, level, headings, cut = self.heading
            lead, self.heading = "", None
        tokens = estimate_tokens(self.text[start:end])
        if tokens > MAX:
            for piece_start, piece_end, piece_cut in _pieces(self.text, start, end):
                piece_tokens = estimate_tokens(self.text[piece_start:piece_end])
                first = piece_start == start
                self._push(
                    _Unit(
                        piece_start, piece_end, piece_tokens, cut if first else piece_cut,
                        headings, level if first else None, lead if first else "",
                    )
                )
            return
        self._push(_Unit(start, end, tokens, cut, headings, level, lead))

    def _push(self, unit: _Unit) -> None:
        previous = self.units[-1] if self.units else None
        if (
            previous is not None
            and unit.level is None
            and min(previous.tokens, unit.tokens) < TINY
            and previous.tokens + unit.tokens <= TARGET
            and unit.cut >= CUT_PARAGRAPH
        ):
            previous.end = unit.end
            previous.tokens += unit.tokens
            return
        self.units.append(unit)

    def add_heading(self, start: int, level: int, title: str) -> None:
        self.path = [(lv, name) for lv, name in self.path if lv < level]
        if self.heading is None:
            above = tuple(name for _, name in self.path)
            self.heading = (start, level, above, CUT_HEADING if level < 7 else CUT_RULE)
        self.path.append((level, title))

    def add_prose(self, start: int, end: int, cut: float) -> None:
        previous = ""
        for i, (s, e) in enumerate(_sentences(self.text, start, end)):
            self.add(s, e, cut if i == 0 else CUT_SENTENCE, previous)
            previous = _short(self.text[s:e])

    def add_block(self, lines: list[tuple[int, int]], lead_lines: int) -> None:
        """A table or code block: whole if it fits, otherwise by line with its head repeated."""
        start, end = lines[0][0], lines[-1][1]
        if estimate_tokens(self.text[start:end]) <= MAX:
            self.add(start, end, CUT_PARAGRAPH)
            return
        head_end = lines[min(lead_lines, len(lines)) - 1][1]
        head = self.text[start:head_end].strip()
        head = head if estimate_tokens(head) <= MAX_LEAD else ""
        self.add(start, head_end, CUT_PARAGRAPH)
        for s, e in lines[lead_lines:]:
            if not self.text[s:e].strip():
                self.cut = CUT_ITEM
            self.add(s, e, CUT_LINE, head)

    def read(self) -> list[_Unit]:
        text = self.text
        lines: list[tuple[int, int]] = []
        position = 0
        for line in text.splitlines(keepends=True):
            lines.append((position, position + len(line)))
            position += len(line)

        i = 0
        parent_item = ""
        in_paragraph = False
        while i < len(lines):
            start, end = lines[i]
            line = text[start:end]
            if not line.strip():
                self.cut = min(self.cut, CUT_PARAGRAPH)
                in_paragraph = False
                i += 1
                continue
            if fence := _FENCE.match(line):
                stop = i + 1
                while stop < len(lines) and not text[slice(*lines[stop])].strip().startswith(fence[1]):
                    stop += 1
                stop = min(stop + 1, len(lines))
                self.add_block(lines[i:stop], 1)
                i, in_paragraph = stop, False
                continue
            if _TABLE_ROW.match(line):
                stop = i
                while stop < len(lines) and _TABLE_ROW.match(text[slice(*lines[stop])]):
                    stop += 1
                self.add_block(lines[i:stop], 2)
                i, in_paragraph = stop, False
                continue
            i += 1
            if heading := _HEADING.match(line):
                self.add_heading(start, len(heading[1]), heading[2])
                parent_item, in_paragraph = "", False
            elif bold := _BOLD_LINE.match(line):
                self.add_heading(start, 7, bold[2].strip())
                parent_item, in_paragraph = "", False
            elif _RULE.match(line):
                self.cut = CUT_RULE
                in_paragraph = False
            elif item := _ITEM.match(line):
                # A long item is still cut between its sentences.
                if item[1]:
                    self.add(start, end, CUT_NESTED_ITEM, parent_item)
                else:
                    self.add_prose(start, end, CUT_ITEM)
                    parent_item = _short(line)
                in_paragraph = True
            else:
                self.add_prose(start, end, CUT_LINE if in_paragraph else CUT_PARAGRAPH)
                in_paragraph = True
        if self.heading is not None:
            # The note ends with a heading.
            self.add(self.heading[0], len(text), CUT_HEADING)
        return self.units


def split_markdown(text: str, max_chars: int = MAX_CHARS) -> list[Chunk]:
    text = text[:max_chars]
    units = _Reader(text).read()
    if not units:
        return []

    # best[i]: the lowest price for the first i units; cut_at[i]: where their last chunk starts.
    best = [0.0] + [float("inf")] * len(units)
    cut_at = [0] * (len(units) + 1)
    for i in range(1, len(units) + 1):
        tokens = 0
        crossed = 0.0
        for j in range(i - 1, max(-1, i - 1 - MAX_UNITS), -1):
            unit = units[j]
            tokens += unit.tokens
            if tokens > MAX and j < i - 1:
                break
            size = ((tokens - TARGET) / TARGET) ** 2
            price = best[j] + size + crossed + (unit.cut if j else 0.0)
            if price < best[i]:
                best[i], cut_at[i] = price, j
            if unit.level is not None:
                crossed += CROSS_HEADING.get(unit.level, CROSS_MINOR_HEADING)

    chunks: list[Chunk] = []
    i = len(units)
    while i:
        j = cut_at[i]
        first = units[j]
        chunks.append(Chunk(first.start, units[i - 1].end, first.headings, first.lead if j else ""))
        i = j
    return chunks[::-1]
