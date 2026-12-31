"""The models that a provider offers, from its GET /models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from app.core.outbound import PrivateAddressError, pin_public_address

MAX_ENTRIES = 600

# What the longest input is called: OpenRouter and Kimi, vLLM, Anthropic, and others.
_CONTEXT_KEYS = (
    "context_length", "max_model_len", "max_input_tokens", "context_window", "max_context_length"
)


class CatalogError(Exception):
    """Says what went wrong in words for the user."""


@dataclass(frozen=True)
class CatalogEntry:
    id: str
    name: str | None = None
    owned_by: str | None = None
    created: int = 0
    # The longest input in tokens.
    context_length: int | None = None


async def fetch_catalog(
    url: str, headers: dict[str, str], *, public_only: bool
) -> list[CatalogEntry]:
    """Newest first if the provider tells the age of its models, otherwise by id."""
    headers = {"Accept": "application/json", **headers}
    extra_kwargs: dict[str, Any] = {}
    if public_only:
        try:
            url, extra_kwargs = await pin_public_address(url)
        except PrivateAddressError as exc:
            raise CatalogError(str(exc)) from exc
        headers.update(extra_kwargs.pop("headers", {}))

    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as client:
            resp = await client.get(url, headers=headers, **extra_kwargs)
    except httpx.TimeoutException as exc:
        raise CatalogError("拉取模型列表超时，请稍后重试或手动输入模型 ID") from exc
    except httpx.HTTPError as exc:
        raise CatalogError(f"无法连接到接口：{exc}") from exc

    if resp.status_code >= 400:
        raise CatalogError(f"接口返回错误 ({resp.status_code})：{_error_message(resp)}")
    try:
        body = resp.json()
    except ValueError as exc:
        raise CatalogError(f"无法解析模型列表 JSON：{exc}") from exc

    if isinstance(body, dict):
        body = next((body[key] for key in ("data", "models") if isinstance(body.get(key), list)), None)
    if not isinstance(body, list):
        raise CatalogError("接口未返回标准的模型列表结构")

    entries: dict[str, CatalogEntry] = {}
    for item in body:
        entry = _parse(item)
        if entry is not None:
            entries.setdefault(entry.id, entry)
    return sorted(entries.values(), key=lambda entry: (-entry.created, entry.id.lower()))


def _parse(item: Any) -> CatalogEntry | None:
    if isinstance(item, str):
        return CatalogEntry(item.strip()) if item.strip() else None
    if not isinstance(item, dict):
        return None
    model_id = str(item.get("id") or item.get("name") or "").strip()
    if not model_id:
        return None
    label = str(item.get("name") or item.get("display_name") or "").strip()
    created = item.get("created")
    context = next((item[key] for key in _CONTEXT_KEYS if item.get(key)), None)
    return CatalogEntry(
        id=model_id,
        name=label if label and label != model_id else None,
        owned_by=str(item["owned_by"]).strip() if item.get("owned_by") else None,
        created=int(created) if isinstance(created, (int, float)) else 0,
        context_length=int(context) if isinstance(context, (int, float)) and context > 0 else None,
    )


def _error_message(resp: httpx.Response) -> str:
    try:
        error = resp.json().get("error")
    except (ValueError, AttributeError):
        error = None
    if isinstance(error, dict):
        error = error.get("message")
    return (error if isinstance(error, str) and error else resp.text)[:240]
