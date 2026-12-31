"""How much text fits into one request, and what a provider says when it was too much."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

# Used until the size of the context is known. A provider that takes less says so, and the request
# is then made smaller.
DEFAULT_CONTEXT = 32_000
_PROVIDER_CONTEXTS = {
    "openai": 128_000,
    "anthropic": 200_000,
    "deepseek": 64_000,
    "zhipu": 128_000,
    "kimi": 128_000,
}
# With less, the instructions alone would fill the request.
MIN_CONTEXT = 2_000
# The estimate can be too low, and every message costs a few tokens of its own.
_SAFETY = 0.92

_WIDE = re.compile("[\u2e80-\U0010ffff]+")
_LETTERS = re.compile("[A-Za-z]+")
_DIGITS = re.compile("[0-9]+")
_SIGNS = re.compile("[!-/:-@\\[-`{-~]+")
_OTHER = re.compile("[^\\s\x00-\x7f\u2e80-\U0010ffff]+")


def _count(pattern: re.Pattern[str], text: str) -> int:
    return sum(map(len, pattern.findall(text)))


def count_tokens(text: str) -> int:
    """An estimate that is rather too high than too low."""
    return int(
        _count(_WIDE, text)
        + _count(_LETTERS, text) / 4
        + _count(_DIGITS, text) / 2
        + _count(_SIGNS, text) * 0.8
        + _count(_OTHER, text) / 2
        + text.count("\n") / 2
        + 1
    )


def total_tokens(texts: Iterable[str]) -> int:
    return sum(count_tokens(text) for text in texts)


def default_context(provider: str) -> int:
    return _PROVIDER_CONTEXTS.get(provider, DEFAULT_CONTEXT)


@dataclass(frozen=True)
class Limits:
    """In tokens. What the model writes counts against the context as well."""

    context: int
    output: int

    @property
    def input(self) -> int:
        return max(0, int((self.context - self.output) * _SAFETY))


# --- What providers answer -----------------------------------------------------

_TOO_LONG = re.compile(
    r"context[ _-]?(?:length|window|size|limit)"
    r"|exceed\w*.{0,60}(?:token|length|context)"
    r"|(?:token|length|context|input|prompt).{0,60}exceed"
    r"|(?:prompt|input|request|messages?)\b.{0,40}too (?:long|large)"
    r"|too many (?:input |prompt )?tokens"
    r"|range of input length|reduce the length|token limit"
    r"|上下文|(?:输入|内容|文本|消息|prompt|tokens?).{0,20}(?:过长|超长|超出|超过|太长)",
    re.IGNORECASE | re.DOTALL,
)
_ABOUT_OUTPUT = re.compile(
    r"max_(?:completion_|output_|new_)?tokens|(?:completion|output) tokens", re.IGNORECASE
)
_ABOUT_INPUT = re.compile(r"context|input|prompt|messages|上下文|输入", re.IGNORECASE)
_NUMBER = r"(\d{4,8})(?!\d)"
_LIMITS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        rf"context[ _-]?(?:length|window|size|limit)\D{{0,40}}{_NUMBER}",
        rf"token limit\D{{0,20}}{_NUMBER}",
        rf"(?:maximum|max)[a-z ]*(?:length|tokens?)\D{{0,20}}{_NUMBER}",
        rf"\[\s*\d+\s*,\s*{_NUMBER}\s*\]",
        rf">\s*{_NUMBER}",
        rf"上下文\D{{0,20}}{_NUMBER}",
    )
]
_REFUSED = re.compile(
    r"content[ _-]?(?:filter|policy|management|moderation)|data_?inspection|inappropriate"
    r"|moderation|flagged|unsafe|敏感|违规|不安全",
    re.IGNORECASE,
)


def is_too_long(status: int, message: str) -> bool:
    if status == 413:
        return True
    if status not in (400, 422) or not _TOO_LONG.search(message):
        return False
    return not _ABOUT_OUTPUT.search(message) or bool(_ABOUT_INPUT.search(message))


def read_context(message: str) -> int | None:
    """The size of the context, if the provider tells it together with its refusal."""
    message = re.sub(r"(?<=\d),(?=\d{3})", "", message)
    for pattern in _LIMITS:
        if found := pattern.search(message):
            return int(found[1])
    return None


def read_allowed_output(message: str, sent: int | None) -> int | None:
    """The most a model can write, if the provider refused to let it write `sent` tokens."""
    if not sent or not _ABOUT_OUTPUT.search(message):
        return None
    message = re.sub(r"(?<=\d),(?=\d{3})", "", message)
    allowed = [n for n in map(int, re.findall(r"\d+", message)) if 256 <= n < sent]
    return max(allowed, default=None)


def is_about_content(status: int, message: str) -> bool:
    """Whether the provider does not want to work with this text, however often it is asked."""
    return status in (400, 403, 451) and bool(_REFUSED.search(message))
