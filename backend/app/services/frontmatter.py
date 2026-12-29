from __future__ import annotations

import re
from typing import Any

import yaml

FRONTMATTER_RE = re.compile(r"^\ufeff?---[ \t]*\r?\n([\s\S]*?)\r?\n---[ \t]*(?:\r?\n|$)")


def parse_frontmatter(content: str) -> tuple[dict[str, Any], str]:
    """Parse leading YAML frontmatter block if present.

    Returns (metadata_dict, body_without_frontmatter).
    Never raises on malformed YAML so partial edits remain safe.
    """
    if not content:
        return {}, ""
    match = FRONTMATTER_RE.match(content)
    if not match:
        return {}, content

    raw_yaml = match.group(1)
    body = content[match.end() :]
    try:
        loaded = yaml.safe_load(raw_yaml)
    except yaml.YAMLError:
        return {}, body

    if not isinstance(loaded, dict):
        return {}, body

    return {str(k): v for k, v in loaded.items()}, body


def extract_frontmatter_tags(meta: dict[str, Any]) -> list[str]:
    raw = meta.get("tags") or meta.get("tag")
    if isinstance(raw, list):
        return [str(item).strip().lstrip("#") for item in raw if str(item).strip()]
    if isinstance(raw, str):
        parts = re.split(r"[,，\s]+", raw.strip())
        return [p.strip().lstrip("#") for p in parts if p.strip()]
    return []
