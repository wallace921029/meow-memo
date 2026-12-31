"""Searches the web: with the model's provider if that offers it, else with a service of the user."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import utcnow
from app.core.security import decrypt_secret, encrypt_secret
from app.models.models import LlmModel, WebSearchConfig
from app.schemas.settings import (
    WebSearchIn,
    WebSearchOut,
    WebSearchTestOut,
)
from app.services import llm as llm_service
from app.services.audit import ActorContext, record_audit
from app.services.llm import WEB_SEARCH_RESULTS, WebSource

logger = logging.getLogger(__name__)

_TIMEOUT_SECONDS = 30.0
_NOT_CONFIGURED = "当前大模型不带联网搜索，请先在「设置 → AI 大模型」中配置搜索服务"


@dataclass(frozen=True)
class _Service:
    name: str
    url: str
    body: dict[str, Any]
    results: Callable[[dict[str, Any]], Any]
    # The fields that may hold what a page says, best first.
    excerpts: tuple[str, ...]
    query: str = "query"
    link: str = "url"
    max_query: int | None = None


_SERVICES: dict[str, _Service] = {
    "tavily": _Service(
        name="Tavily",
        url="https://api.tavily.com/search",
        body={"max_results": WEB_SEARCH_RESULTS},
        results=lambda data: data.get("results"),
        excerpts=("content",),
    ),
    "exa": _Service(
        name="Exa",
        url="https://api.exa.ai/search",
        body={"numResults": WEB_SEARCH_RESULTS, "contents": {"highlights": True}},
        results=lambda data: data.get("results"),
        excerpts=("highlights", "summary", "text"),
    ),
    "querit": _Service(
        name="Querit",
        url="https://api.querit.ai/v1/search",
        body={"count": WEB_SEARCH_RESULTS},
        results=lambda data: (data.get("results") or {}).get("result"),
        excerpts=("snippet",),
    ),
    "firecrawl": _Service(
        name="Firecrawl",
        url="https://api.firecrawl.dev/v2/search",
        body={"limit": WEB_SEARCH_RESULTS},
        results=lambda data: (data.get("data") or {}).get("web"),
        excerpts=("description",),
    ),
    "deepseek": _Service(
        name="DeepSeek",
        url="https://api.deepseek.com/v1/tools/search",
        body={"count": WEB_SEARCH_RESULTS},
        results=lambda data: data.get("results"),
        excerpts=("summary", "snippet"),
    ),
    "zhipu": _Service(
        name="智谱",
        url="https://open.bigmodel.cn/api/paas/v4/web_search",
        body={"search_engine": "search_pro", "search_intent": False, "count": WEB_SEARCH_RESULTS},
        results=lambda data: data.get("search_result"),
        excerpts=("content",),
        query="search_query",
        link="link",
        max_query=70,
    ),
    "kimi": _Service(
        name="Kimi",
        url="https://api.moonshot.cn/v1/tools/search",
        body={"limit": WEB_SEARCH_RESULTS},
        results=lambda data: data.get("search_results"),
        excerpts=("snippet",),
        query="text_query",
    ),
}


def _problem(service: _Service, code: int, data: Any) -> str:
    if code in (401, 403):
        return f"{service.name} 的 API Key 无效或没有权限"
    if code in (402, 432, 433):
        return f"{service.name} 的余额或额度不足"
    if code == 429:
        return f"{service.name} 请求过于频繁或额度已用完，请稍后再试"
    detail: Any = data
    # Each service puts its message somewhere else: {"error": {"message"}}, {"detail": {"error"}}…
    for _ in range(3):
        if not isinstance(detail, dict):
            break
        detail = next(
            (detail[key] for key in ("error", "detail", "message", "error_msg") if detail.get(key)),
            None,
        )
    reason = f"：{detail[:200]}" if isinstance(detail, str) else ""
    return f"{service.name} 搜索失败（{code}）{reason}"


def _excerpt(item: dict[str, Any], fields: tuple[str, ...]) -> str:
    for field in fields:
        value = item.get(field)
        if isinstance(value, list):
            value = " … ".join(str(part) for part in value if part)
        if value:
            return str(value)
    return ""


async def _search(provider: str, api_key: str, query: str) -> list[WebSource]:
    service = _SERVICES[provider]
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS, follow_redirects=False) as client:
            resp = await client.post(
                service.url,
                headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
                json={service.query: query[: service.max_query], **service.body},
            )
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=502, detail=f"{service.name} 搜索超时") from exc
    except (httpx.HTTPError, UnicodeEncodeError) as exc:
        # The key is a header, which cannot hold other than ASCII characters.
        logger.warning("Web search with %s failed: %s", provider, type(exc).__name__)
        raise HTTPException(status_code=502, detail=f"无法连接 {service.name}") from exc
    try:
        data = resp.json()
    except ValueError:
        data = None
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail=_problem(service, resp.status_code, data))
    if not isinstance(data, dict):
        raise HTTPException(status_code=502, detail=f"{service.name} 返回了无法识别的内容")
    # An error can also come with status 200.
    code = data.get("error_code")
    if data.get("success") is False or code not in (None, 0, 200):
        code = code if isinstance(code, int) else 200
        raise HTTPException(status_code=502, detail=_problem(service, code, data))

    sources: dict[str, WebSource] = {}
    for item in service.results(data) or []:
        url = str(item.get(service.link) or "") if isinstance(item, dict) else ""
        if url.startswith(("http://", "https://")):
            title = " ".join(str(item.get("title") or url).split())
            sources.setdefault(url, WebSource(url, title, _excerpt(item, service.excerpts)))
    return list(sources.values())[:WEB_SEARCH_RESULTS]


async def _load(db: AsyncSession, tenant_id: str) -> WebSearchConfig | None:
    return await db.scalar(select(WebSearchConfig).where(WebSearchConfig.tenant_id == tenant_id))


def _is_built_in(model: LlmModel | None) -> bool:
    return model is not None and model.provider in llm_service.WEB_SEARCH_PROVIDERS


async def is_available(db: AsyncSession, tenant_id: str, model: LlmModel | None) -> bool:
    if model is None:
        return False
    return _is_built_in(model) or await _load(db, tenant_id) is not None


async def search_web(db: AsyncSession, tenant_id: str, query: str) -> tuple[str, list[WebSource]]:
    """What the web says about `query`, if it was summed up, and the pages this comes from.

    Nothing but the query leaves with the request.
    """
    model = await llm_service.get_active_llm_model(db, tenant_id)
    if model is not None and model.provider in llm_service.MODEL_SEARCH_PROVIDERS:
        return await llm_service.search_with_model(db, tenant_id, query)
    if _is_built_in(model):
        provider, encrypted = model.provider, model.api_key_encrypted
    elif (config := await _load(db, tenant_id)) is not None:
        provider, encrypted = config.provider, config.api_key_encrypted
    else:
        raise HTTPException(status_code=400, detail=_NOT_CONFIGURED)
    key = decrypt_secret(encrypted) if encrypted else None
    if not key:
        raise HTTPException(status_code=400, detail="搜索服务的 API Key 无法读取，请重新填写")
    # Nothing was written. Ends the transaction, so that none stays open during the request.
    await db.commit()
    return "", await _search(provider, key, query)


async def get_overview(db: AsyncSession, tenant_id: str) -> WebSearchOut:
    model = await llm_service.get_active_llm_model(db, tenant_id)
    config = await _load(db, tenant_id)
    key = decrypt_secret(config.api_key_encrypted) if config else None
    return WebSearchOut(
        built_in=_is_built_in(model),
        provider=config.provider if config else None,  # type: ignore[arg-type]
        api_key_hint=llm_service.mask_key(key),
    )


async def _key_for(db: AsyncSession, tenant_id: str, payload: WebSearchIn) -> str:
    """The key that was entered, or the saved one if the service stays the same."""
    if key := (payload.api_key or "").strip():
        return key
    config = await _load(db, tenant_id)
    if config is not None and config.provider == payload.provider:
        if saved := decrypt_secret(config.api_key_encrypted):
            return saved
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请填写 API Key")


async def save_config(db: AsyncSession, actor: ActorContext, payload: WebSearchIn) -> WebSearchOut:
    key = await _key_for(db, actor.tenant_id, payload)
    config = await _load(db, actor.tenant_id)
    if config is None:
        config = WebSearchConfig(tenant_id=actor.tenant_id)
        db.add(config)
    config.provider = payload.provider
    config.api_key_encrypted = encrypt_secret(key)
    config.updated_at = utcnow()
    await db.flush()
    name = _SERVICES[payload.provider].name
    await record_audit(
        db, actor, "update_web_search", "web_search", config.id, f"设置联网搜索服务「{name}」"
    )
    await db.commit()
    return await get_overview(db, actor.tenant_id)


async def delete_config(db: AsyncSession, actor: ActorContext) -> None:
    config = await _load(db, actor.tenant_id)
    if config is None:
        return
    name = _SERVICES[config.provider].name
    await db.delete(config)
    await record_audit(
        db, actor, "delete_web_search", "web_search", config.id, f"移除联网搜索服务「{name}」"
    )
    await db.commit()


async def test_config(db: AsyncSession, tenant_id: str, payload: WebSearchIn) -> WebSearchTestOut:
    key = await _key_for(db, tenant_id, payload)
    await db.commit()
    started = time.perf_counter()
    count, error = 0, None
    try:
        count = len(await _search(payload.provider, key, "Wikipedia"))
    except HTTPException as exc:
        error = str(exc.detail)
    return WebSearchTestOut(
        ok=error is None,
        latency_ms=int((time.perf_counter() - started) * 1000),
        results=count,
        error=error,
    )

