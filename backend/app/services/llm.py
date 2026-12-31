"""Chat LLM model configuration and completion client."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import desc, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import utcnow
from app.core.embedding_models import BAILIAN_BASE_URLS, OPENROUTER_BASE_URL
from app.core.outbound import PrivateAddressError, pin_public_address
from app.core.security import decrypt_secret, encrypt_secret
from app.models.models import LlmModel, User
from app.schemas.wiki import (
    LlmModelIn,
    LlmModelOut,
    LlmModelTest,
    LlmOverviewOut,
    LlmProvider,
    LlmRemoteModelItem,
    LlmRemoteModelsRequest,
    LlmRemoteModelsResponse,
    LlmTestResponse,
)
from app.services import llm_limits, llm_protocols
from app.services.audit import ActorContext, record_audit
from app.services.llm_limits import Limits
from app.services.model_catalog import MAX_ENTRIES, CatalogEntry, CatalogError, fetch_catalog

logger = logging.getLogger(__name__)

MAX_LLM_MODELS = 20

PROVIDER_BASE_URLS: dict[str, str] = {
    "openrouter": OPENROUTER_BASE_URL,
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "zhipu": "https://open.bigmodel.cn/api/paas/v4",
    "kimi": "https://api.moonshot.cn/v1",
    "volcengine": "https://ark.cn-beijing.volces.com/api/v3",
}

# These search the web with the key of the model, whichever of their models it is.
WEB_SEARCH_PROVIDERS: list[LlmProvider] = [
    "openrouter",
    "openai",
    "anthropic",
    "deepseek",
    "zhipu",
    "kimi",
    "volcengine",
]

# Their models think before they answer, which counts as output, and many refuse a temperature.
# So their own defaults apply, unless the user has set something.
_OWN_DEFAULTS = frozenset({"openai", "anthropic", "zhipu", "kimi", "volcengine"})


@dataclass(frozen=True)
class LlmTarget:
    base_url: str
    api_key: str | None
    model: str
    public_only: bool
    provider: str = "custom"
    row_id: str | None = None
    # Set by the user.
    context_length: int | None = None


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ChatReply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    # What the next request has to contain so that the model knows its own calls.
    message: dict[str, Any] = field(default_factory=dict)
    # The model had to stop before it was done.
    cut: bool = False


@dataclass(frozen=True)
class WebSource:
    url: str
    title: str
    excerpt: str = ""


class LlmRequestError(HTTPException):
    """The provider refused a request. `provider_status` is the status it answered with."""

    def __init__(self, detail: str, provider_status: int, *, about_content: bool = False) -> None:
        super().__init__(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail)
        self.provider_status = provider_status
        self.about_content = about_content


class LlmContextOverflow(LlmRequestError):
    """The request holds more than the model can take. `limit` is its context, if it is known."""

    def __init__(self, detail: str, provider_status: int = 400, limit: int | None = None) -> None:
        super().__init__(detail, provider_status)
        self.limit = limit

    def next_context(self, limits: Limits) -> int:
        """What to assume for the next attempt. Raises itself if nothing useful would fit."""
        smaller = int(limits.context * 0.7)
        if self.limit is not None and self.limit < limits.context:
            smaller = self.limit
        if smaller < llm_limits.MIN_CONTEXT:
            raise self
        return smaller


class LlmOutputCut(HTTPException):
    """The model reached the longest output before it was done."""

    def __init__(self) -> None:
        super().__init__(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="大模型的输出达到长度上限，没有写完。请在「设置 → AI 配置」中调大最大输出长度",
        )


class LlmRefused(HTTPException):
    """The model does not want to work with the text."""


def is_about_content(exc: HTTPException) -> bool:
    """Whether another attempt with the same text is pointless."""
    return isinstance(exc, LlmRefused) or (isinstance(exc, LlmRequestError) and exc.about_content)


def mask_key(raw: str | None) -> str | None:
    if not raw:
        return None
    s = raw.strip()
    if len(s) <= 8:
        return "****"
    return f"{s[:4]}...{s[-4:]}"


def _resolve_base_url(provider: LlmProvider, raw_url: str | None) -> str:
    if provider in PROVIDER_BASE_URLS:
        return PROVIDER_BASE_URLS[provider]
    if provider == "bailian":
        cleaned = (raw_url or "").strip().rstrip("/")
        if cleaned in BAILIAN_BASE_URLS:
            return cleaned
        return BAILIAN_BASE_URLS[0]
    cleaned = (raw_url or "").strip().rstrip("/")
    if not cleaned or not (cleaned.startswith("http://") or cleaned.startswith("https://")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="自定义接口地址必须以 http:// 或 https:// 开头",
        )
    return cleaned


def _to_out(row: LlmModel) -> LlmModelOut:
    raw_key = decrypt_secret(row.api_key_encrypted) if row.api_key_encrypted else None
    return LlmModelOut(
        id=row.id,
        provider=row.provider,  # type: ignore[arg-type]
        base_url=row.base_url,
        has_api_key=bool(row.api_key_encrypted),
        api_key_hint=mask_key(raw_key),
        model=row.model,
        temperature=row.temperature,
        top_p=row.top_p,
        max_tokens=row.max_tokens,
        timeout_seconds=row.timeout_seconds,
        context_length=row.context_length,
        detected_context_length=row.detected_context_length,
        is_active=row.is_active,
        last_tested_at=row.last_tested_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def _is_superadmin(db: AsyncSession, tenant_id: str) -> bool:
    return bool(
        await db.scalar(select(User.is_superadmin).where(User.id == tenant_id))
    )


async def get_llm_overview(db: AsyncSession, tenant_id: str) -> LlmOverviewOut:
    rows = list(
        (
            await db.execute(
                select(LlmModel)
                .where(LlmModel.tenant_id == tenant_id, LlmModel.deleted_at.is_(None))
                .order_by(desc(LlmModel.is_active), desc(LlmModel.created_at))
            )
        )
        .scalars()
        .all()
    )
    return LlmOverviewOut(
        models=[_to_out(r) for r in rows], web_search_providers=WEB_SEARCH_PROVIDERS
    )


async def get_active_llm_model(db: AsyncSession, tenant_id: str) -> LlmModel | None:
    return (
        await db.execute(
            select(LlmModel).where(
                LlmModel.tenant_id == tenant_id,
                LlmModel.is_active.is_(True),
                LlmModel.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()


async def create_llm_model(
    db: AsyncSession, actor: ActorContext, payload: LlmModelIn
) -> LlmModelOut:
    existing = list(
        (
            await db.execute(
                select(LlmModel).where(
                    LlmModel.tenant_id == actor.tenant_id,
                    LlmModel.deleted_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    if len(existing) >= MAX_LLM_MODELS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"最多保存 {MAX_LLM_MODELS} 个大模型配置",
        )

    base_url = _resolve_base_url(payload.provider, payload.base_url)
    api_key = (payload.api_key or "").strip()
    if payload.provider != "custom" and not api_key:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请填写 API Key")

    should_activate = not any(m.is_active for m in existing)
    row = LlmModel(
        tenant_id=actor.tenant_id,
        provider=payload.provider,
        base_url=base_url,
        api_key_encrypted=encrypt_secret(api_key) if api_key else None,
        model=payload.model.strip(),
        temperature=payload.temperature,
        top_p=payload.top_p,
        max_tokens=payload.max_tokens,
        timeout_seconds=payload.timeout_seconds,
        context_length=payload.context_length,
        is_active=should_activate,
    )
    db.add(row)
    await db.flush()
    await record_audit(
        db, actor, "create_llm_model", "llm_model", row.id, f"添加大模型「{row.model}」"
    )
    await db.commit()
    await db.refresh(row)
    return _to_out(row)


async def update_llm_model(
    db: AsyncSession, actor: ActorContext, model_id: str, payload: LlmModelIn
) -> LlmModelOut:
    row = (
        await db.execute(
            select(LlmModel).where(
                LlmModel.id == model_id,
                LlmModel.tenant_id == actor.tenant_id,
                LlmModel.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="大模型配置不存在")

    base_url = _resolve_base_url(payload.provider, payload.base_url)
    same_endpoint = row.provider == payload.provider and row.base_url == base_url

    if not same_endpoint or row.model != payload.model.strip():
        row.detected_context_length = None
    row.provider = payload.provider
    row.base_url = base_url
    row.model = payload.model.strip()
    row.temperature = payload.temperature
    row.top_p = payload.top_p
    row.max_tokens = payload.max_tokens
    row.timeout_seconds = payload.timeout_seconds
    row.context_length = payload.context_length

    new_key = (payload.api_key or "").strip()
    if new_key:
        row.api_key_encrypted = encrypt_secret(new_key)
    elif not same_endpoint:
        if payload.provider != "custom":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="切换服务商或地址后请重新填写 API Key"
            )
        row.api_key_encrypted = None

    row.updated_at = utcnow()
    await record_audit(
        db, actor, "update_llm_model", "llm_model", row.id, f"更新大模型「{row.model}」"
    )
    await db.commit()
    await db.refresh(row)
    return _to_out(row)


async def delete_llm_model(db: AsyncSession, actor: ActorContext, model_id: str) -> None:
    row = (
        await db.execute(
            select(LlmModel).where(
                LlmModel.id == model_id,
                LlmModel.tenant_id == actor.tenant_id,
                LlmModel.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="大模型配置不存在")

    row.is_active = False
    row.deleted_at = utcnow()
    await record_audit(
        db, actor, "delete_llm_model", "llm_model", row.id, f"删除大模型「{row.model}」"
    )
    await db.commit()


async def use_llm_model(db: AsyncSession, actor: ActorContext, model_id: str | None) -> None:
    await db.execute(
        update(LlmModel)
        .where(LlmModel.tenant_id == actor.tenant_id, LlmModel.is_active.is_(True))
        .values(is_active=False)
    )
    if model_id is not None:
        row = (
            await db.execute(
                select(LlmModel).where(
                    LlmModel.id == model_id,
                    LlmModel.tenant_id == actor.tenant_id,
                    LlmModel.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="大模型配置不存在")
        row.is_active = True
        await record_audit(
            db, actor, "activate_llm_model", "llm_model", row.id, f"启用大模型「{row.model}」"
        )
    else:
        await record_audit(db, actor, "disable_llm_model", "llm_model", None, "关闭内置大模型")
    await db.commit()


async def _request_completion(
    target: LlmTarget,
    messages: list[dict[str, Any]],
    *,
    json_mode: bool = False,
    temperature: float | None = 0.2,
    top_p: float | None = None,
    max_tokens: int | None = 4096,
    timeout_seconds: float = 120.0,
    tools: list[dict[str, Any]] | None = None,
    tool_choice: str | None = None,
    extra: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The message the model answered with, and the whole response."""
    path = llm_protocols.PATHS.get(target.provider, "/chat/completions")
    endpoint = f"{target.base_url.rstrip('/')}{path}"
    headers = {
        "Content-Type": "application/json",
        **llm_protocols.auth_headers(target.provider, target.api_key),
    }
    body = llm_protocols.request_body(
        target.provider,
        target.model,
        messages,
        json_mode=json_mode,
        temperature=temperature,
        top_p=top_p,
        max_tokens=max_tokens,
        tools=tools,
        tool_choice=tool_choice,
    ) | (extra or {})

    req_url = endpoint
    extra_kwargs: dict[str, Any] = {}
    if target.public_only:
        try:
            pinned_url, pin_kwargs = await pin_public_address(endpoint)
        except PrivateAddressError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        req_url = pinned_url
        if "headers" in pin_kwargs:
            headers.update(pin_kwargs.pop("headers"))
        extra_kwargs = pin_kwargs

    output_key = next((key for key in _OUTPUT_KEYS if key in body), None)
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as client:
            while True:
                resp = await client.post(req_url, headers=headers, json=body, **extra_kwargs)
                if resp.status_code != 400:
                    break
                _, problem = _read_error(resp)
                if llm_limits.is_too_long(400, problem):
                    break
                # Both can only happen a few times: the output gets smaller, the mode is gone.
                sent = body[output_key] if output_key else None
                if allowed := llm_limits.read_allowed_output(problem, sent):
                    body = body | {output_key: allowed}
                elif json_mode:
                    # Some models reject the JSON mode; retry without it
                    body, json_mode = llm_protocols.without_json_mode(body), False
                else:
                    break
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="大模型响应超时，请稍后重试，或在「设置 → AI 配置」中调大超时时间",
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"无法连接到大模型接口：{exc}",
        ) from exc

    if resp.status_code >= 400:
        raise _refusal(resp.status_code, *_read_error(resp))

    try:
        data = resp.json()
        if error := _error_in_answer(data):
            code = error.get("code") if isinstance(error, dict) else None
            raise _refusal(code if isinstance(code, int) else 502, *_describe_error(error, resp.text))
        return llm_protocols.read_message(target.provider, data), data
    except HTTPException:
        raise
    except llm_protocols.RefusedError as exc:
        raise LlmRefused(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=f"大模型没有完成回答：{exc}"
        ) from exc
    except llm_protocols.ProtocolError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=f"大模型没有完成回答：{exc}"
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"大模型返回格式无法解析：{exc}",
        ) from exc


_OUTPUT_KEYS = ("max_tokens", "max_completion_tokens", "max_output_tokens")


def _read_error(resp: httpx.Response) -> tuple[str, str]:
    """The message for the user, and all that was said. OpenRouter hides what the provider answered
    in the details."""
    try:
        error = resp.json().get("error")
    except (ValueError, AttributeError):
        error = None
    return _describe_error(error, resp.text)


def _describe_error(error: Any, text: str) -> tuple[str, str]:
    message = error.get("message") if isinstance(error, dict) else error
    whole = json.dumps(error, ensure_ascii=False) if error else text
    if not isinstance(message, str) or not message:
        message = text
    return message[:300], whole[:4000].replace("\\", "")


def _error_in_answer(data: Any) -> Any:
    """OpenRouter also reports problems with status 200, for the whole answer or for its only
    choice."""
    if not isinstance(data, dict):
        return None
    if data.get("error") and data.get("status") != "failed":
        return data["error"]
    choices = data.get("choices")
    choice = choices[0] if isinstance(choices, list) and choices else None
    if isinstance(choice, dict) and choice.get("finish_reason") == "error":
        return choice.get("error") or "模型中断了回答"
    return None


def _refusal(provider_status: int, message: str, whole: str) -> LlmRequestError:
    detail = f"大模型接口返回错误 ({provider_status})：{message}"
    if llm_limits.is_too_long(provider_status, whole):
        return LlmContextOverflow(detail, provider_status, llm_limits.read_context(whole))
    about_content = llm_limits.is_about_content(provider_status, whole)
    return LlmRequestError(detail, provider_status, about_content=about_content)


def _message_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(part.get("text") or "" for part in content if isinstance(part, dict))
    return str(content or "").strip()


async def _call_chat_completions(
    target: LlmTarget, messages: list[dict[str, str]], **options: Any
) -> str:
    message, _ = await _request_completion(target, messages, **options)
    return _message_text(message)


async def test_llm_model(
    db: AsyncSession, tenant_id: str, payload: LlmModelTest
) -> LlmTestResponse:
    base_url = _resolve_base_url(payload.provider, payload.base_url)
    api_key = (payload.api_key or "").strip() or None
    saved_row: LlmModel | None = None

    if payload.model_id:
        saved_row = (
            await db.execute(
                select(LlmModel).where(
                    LlmModel.id == payload.model_id,
                    LlmModel.tenant_id == tenant_id,
                    LlmModel.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if (
            not api_key
            and saved_row
            and saved_row.api_key_encrypted
            and saved_row.provider == payload.provider
            and saved_row.base_url == base_url
        ):
            api_key = decrypt_secret(saved_row.api_key_encrypted)

    public_only = payload.provider == "custom" and not await _is_superadmin(db, tenant_id)
    target = LlmTarget(
        base_url=base_url,
        api_key=api_key,
        model=payload.model.strip(),
        public_only=public_only,
        provider=payload.provider,
    )
    t0 = time.perf_counter()
    try:
        reply = await _call_chat_completions(
            target,
            [{"role": "user", "content": "请回复 OK 表示连通正常。"}],
            temperature=None if payload.provider in _OWN_DEFAULTS else 0.0,
            max_tokens=32,
            timeout_seconds=30.0,
        )
        latency_ms = int((time.perf_counter() - t0) * 1000)
        if saved_row is not None:
            saved_row.last_tested_at = utcnow()
            await db.commit()
        return LlmTestResponse(ok=True, latency_ms=latency_ms, reply_preview=reply[:120])
    except HTTPException as exc:
        latency_ms = int((time.perf_counter() - t0) * 1000)
        return LlmTestResponse(ok=False, latency_ms=latency_ms, error=str(exc.detail))


_NON_CHAT_MODEL_HINTS = (
    "embedding",
    "embed-",
    "rerank",
    "whisper",
    "tts-",
    "dall-e",
    "moderation",
    "sora",
    "wanx",
    "paraformer",
    "cosyvoice",
    "sambert",
    "bge-",
    "gpt-image",
    "gpt-audio",
    "-realtime",
    "-transcribe",
    "babbage-",
    "davinci-",
    "cogview",
    "cogvideo",
    "seedream",
    "seedance",
    "seededit",
)


async def _list_models(
    db: AsyncSession, tenant_id: str, provider: str, base_url: str, api_key: str | None
) -> list[CatalogEntry]:
    endpoint = f"{base_url.rstrip('/')}/models"
    if provider == "anthropic":
        endpoint += "?limit=1000"
    return await fetch_catalog(
        endpoint,
        llm_protocols.auth_headers(provider, api_key),
        public_only=provider == "custom" and not await _is_superadmin(db, tenant_id),
    )


async def fetch_remote_llm_models(
    db: AsyncSession, tenant_id: str, payload: LlmRemoteModelsRequest
) -> LlmRemoteModelsResponse:
    """Fetch available chat models dynamically from the provider's GET /models."""
    base_url = _resolve_base_url(payload.provider, payload.base_url)
    api_key = (payload.api_key or "").strip() or None

    if payload.model_id and not api_key:
        saved_row = (
            await db.execute(
                select(LlmModel).where(
                    LlmModel.id == payload.model_id,
                    LlmModel.tenant_id == tenant_id,
                    LlmModel.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if (
            saved_row
            and saved_row.api_key_encrypted
            and saved_row.provider == payload.provider
            and saved_row.base_url == base_url
        ):
            api_key = decrypt_secret(saved_row.api_key_encrypted)

    try:
        entries = await _list_models(db, tenant_id, payload.provider, base_url, api_key)
    except CatalogError as exc:
        return LlmRemoteModelsResponse(ok=False, error=str(exc))
    models = [
        LlmRemoteModelItem(
            id=entry.id,
            name=entry.name,
            owned_by=entry.owned_by,
            context_length=entry.context_length,
        )
        for entry in entries
        if not any(hint in entry.id.lower() for hint in _NON_CHAT_MODEL_HINTS)
    ]
    return LlmRemoteModelsResponse(ok=True, models=models[:MAX_ENTRIES])


# --- How much fits into a request ----------------------------------------------

# When the provider was last asked for the size of a model that it did not tell.
_ASKED_AT: dict[str, float] = {}
_ASK_AGAIN_SECONDS = 3600.0
_ASK_TIMEOUT_SECONDS = 8.0


async def _ask_context_length(db: AsyncSession, row: LlmModel) -> int | None:
    """What the provider says about the model in its list. Not every provider tells it."""
    key = f"{row.id}:{row.model}"
    if (asked_at := _ASKED_AT.get(key)) and time.monotonic() - asked_at < _ASK_AGAIN_SECONDS:
        return None
    _ASKED_AT[key] = time.monotonic()
    api_key = decrypt_secret(row.api_key_encrypted) if row.api_key_encrypted else None
    try:
        async with asyncio.timeout(_ASK_TIMEOUT_SECONDS):
            entries = await _list_models(db, row.tenant_id, row.provider, row.base_url, api_key)
    except (CatalogError, TimeoutError):
        return None
    return next((e.context_length for e in entries if e.id == row.model), None)


async def get_limits(
    db: AsyncSession, tenant_id: str, *, output: int, context: int | None = None
) -> Limits:
    """What the model in use can take if it is to write up to `output` tokens.

    `context` is what an earlier attempt has shown to be the most. Commits, so that no transaction
    stays open while the provider is asked.
    """
    row = await get_active_llm_model(db, tenant_id)
    if row is None:
        total, wanted, share = llm_limits.DEFAULT_CONTEXT, output, 4
    else:
        known = row.context_length or row.detected_context_length
        if known is None:
            await db.commit()
            known = await _ask_context_length(db, row)
            if known is not None:
                row.detected_context_length = known
                await db.commit()
        total = known or llm_limits.default_context(row.provider)
        if row.max_tokens is not None:
            wanted, share = row.max_tokens, 2
        else:
            # Their thoughts are part of the output.
            wanted, share = max(output, 16_000) if row.provider in _OWN_DEFAULTS else output, 4
    total = min(total, context or total)
    return Limits(total, min(wanted, total // share))


async def _keep_learned_limit(
    db: AsyncSession, target: LlmTarget, exc: LlmContextOverflow
) -> None:
    """Remember what the provider said, so that the next request fits at once."""
    if exc.limit is None or exc.limit < llm_limits.MIN_CONTEXT or target.row_id is None:
        return
    row = await db.get(LlmModel, target.row_id)
    if row is not None and row.model == target.model:
        if exc.limit < (row.detected_context_length or llm_limits.default_context(row.provider)):
            row.detected_context_length = exc.limit
            await db.commit()


def _check_all_was_read(
    target: LlmTarget, messages: list[dict[str, Any]], response: dict[str, Any]
) -> None:
    """Local servers such as Ollama drop what does not fit without a word. The number of tokens
    they have read gives it away."""
    if target.provider != "custom" or target.context_length is not None:
        return
    usage = response.get("usage") if isinstance(response, dict) else None
    read = usage.get("prompt_tokens") if isinstance(usage, dict) else None
    sent = sum(llm_limits.count_tokens(str(m.get("content") or "")) for m in messages)
    if not isinstance(read, int) or read <= 0 or sent <= 2500:
        return
    # A cut goes exactly to the size of the context, which is a round number.
    if read < sent * 0.4 or (read % 1024 == 0 and read < sent * 0.9):
        raise LlmContextOverflow(
            f"大模型只读取了约 {read} tokens，其余内容被服务端丢弃。请调大它的 context"
            "（例如 Ollama 的 num_ctx），或在「设置 → AI 配置」中填写实际的上下文长度",
            limit=read,
        )


async def _active_target(
    db: AsyncSession,
    tenant_id: str,
    *,
    temperature: float,
    max_tokens: int,
    limits: Limits | None = None,
) -> tuple[LlmTarget, dict[str, Any]]:
    """The model in use, where to reach it, and its settings for a request."""
    row = await get_active_llm_model(db, tenant_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="尚未启用内置 AI 大模型，请先前往「设置 → AI 配置」添加并启用一个模型",
        )
    target = LlmTarget(
        base_url=row.base_url,
        api_key=decrypt_secret(row.api_key_encrypted) if row.api_key_encrypted else None,
        model=row.model,
        public_only=row.provider == "custom" and not await _is_superadmin(db, tenant_id),
        provider=row.provider,
        row_id=row.id,
        context_length=row.context_length,
    )
    own_defaults = row.provider in _OWN_DEFAULTS
    output = row.max_tokens if row.max_tokens is not None or own_defaults else max_tokens
    if limits is not None and output is not None:
        output = min(output, limits.output)
    options = {
        "temperature": row.temperature
        if row.temperature is not None or own_defaults
        else temperature,
        "top_p": row.top_p,
        "max_tokens": output,
        "timeout_seconds": float(row.timeout_seconds) if row.timeout_seconds is not None else 120.0,
    }
    return target, options


async def _complete(
    db: AsyncSession, target: LlmTarget, messages: list[dict[str, Any]], **options: Any
) -> dict[str, Any]:
    # Nothing was written. Ends the transaction, so that none stays open during the request.
    await db.commit()
    try:
        message, response = await _request_completion(target, messages, **options)
        _check_all_was_read(target, messages, response)
    except LlmContextOverflow as exc:
        await _keep_learned_limit(db, target, exc)
        raise
    return message


async def chat_completion(
    db: AsyncSession,
    tenant_id: str,
    messages: list[dict[str, str]],
    *,
    json_mode: bool = False,
    temperature: float = 0.2,
    max_tokens: int = 4096,
    limits: Limits | None = None,
) -> str:
    """The whole answer. One that was cut off is an error, see `LlmOutputCut`."""
    target, options = await _active_target(
        db,
        tenant_id,
        temperature=temperature,
        max_tokens=limits.output if limits else max_tokens,
        limits=limits,
    )
    message = await _complete(db, target, messages, json_mode=json_mode, **options)
    if message.get("cut"):
        raise LlmOutputCut()
    return _message_text(message)


# Models that reason expect to get their thoughts back together with their calls.
_REPLY_FIELDS = ("content", "reasoning", "reasoning_content", "reasoning_details", "native")


def _read_tool_calls(message: dict[str, Any]) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for index, raw in enumerate(message.get("tool_calls") or []):
        function = raw.get("function") if isinstance(raw, dict) else None
        if not isinstance(function, dict) or not function.get("name"):
            continue
        arguments = function.get("arguments")
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                arguments = None
        calls.append(
            ToolCall(
                id=str(raw.get("id") or f"call_{index}"),
                name=str(function["name"]),
                # The tool then says which argument is missing, and the model can try again.
                arguments=arguments if isinstance(arguments, dict) else {},
            )
        )
    return calls


async def chat_with_tools(
    db: AsyncSession,
    tenant_id: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    *,
    tool_choice: str = "auto",
    temperature: float = 0.2,
    max_tokens: int = 4096,
    limits: Limits | None = None,
) -> ChatReply:
    """One turn of the model, which either answers or asks for tools."""
    target, options = await _active_target(
        db,
        tenant_id,
        temperature=temperature,
        max_tokens=limits.output if limits else max_tokens,
        limits=limits,
    )
    if tools:
        options |= {"tools": tools, "tool_choice": tool_choice}
    message = await _complete(db, target, messages, **options)
    calls = _read_tool_calls(message)
    sent_back: dict[str, Any] = {"role": "assistant", "content": message.get("content") or ""}
    sent_back |= {key: message[key] for key in _REPLY_FIELDS if message.get(key)}
    if calls:
        sent_back["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": json.dumps(call.arguments, ensure_ascii=False),
                },
            }
            for call in calls
        ]
    return ChatReply(
        text=_message_text(message),
        tool_calls=calls,
        message=sent_back,
        cut=bool(message.get("cut")),
    )


# --- Web search --------------------------------------------------------------

WEB_SEARCH_RESULTS = 5
_LINK = re.compile(r"\[([^\[\]\n]{1,200})\]\((https?://[^\s()]+)\)")


def _read_web_sources(message: dict[str, Any], response: dict[str, Any]) -> list[WebSource]:
    sources: dict[str, WebSource] = {}
    for note in message.get("annotations") or []:
        kind = note.get("type") if isinstance(note, dict) else None
        found = note.get(kind) if kind in ("url_citation", "web_search_citation") else None
        if isinstance(found, dict) and str(found.get("url") or "").startswith("http"):
            url = str(found["url"])
            excerpt = str(found.get("content") or found.get("cited_text") or "")
            sources.setdefault(url, WebSource(url, str(found.get("title") or url), excerpt))
    usage = response.get("usage") or {}
    details = usage.get("server_tool_use_details") or usage.get("server_tool_use") or {}
    if not sources and details.get("web_search_requests"):
        # The links are only trusted if there was a search. Otherwise they may be made up.
        for title, url in _LINK.findall(_message_text(message)):
            sources.setdefault(url, WebSource(url, title))
    return list(sources.values())


# What makes a model search, for the providers that search only within a chat request.
_MODEL_SEARCH: dict[str, dict[str, Any]] = {
    "openrouter": {
        "tools": [
            {
                "type": "openrouter:web_search",
                "parameters": {
                    "max_results": WEB_SEARCH_RESULTS,
                    "max_uses": 2,
                    "max_total_results": WEB_SEARCH_RESULTS * 2,
                },
            }
        ]
    },
    "openai": {"tools": [{"type": "web_search"}], "tool_choice": "required"},
    # The version that every model supports.
    "anthropic": {"tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 2}]},
    "volcengine": {"extra": {"web_search_options": {}}},
}
MODEL_SEARCH_PROVIDERS = frozenset(_MODEL_SEARCH)
_MAX_PAUSES = 3


async def search_with_model(
    db: AsyncSession, tenant_id: str, query: str
) -> tuple[str, list[WebSource]]:
    """What the web says about `query`, and the pages this comes from.

    A request of its own, which holds nothing but the query: no notes leave with it.
    """
    target, options = await _active_target(db, tenant_id, temperature=0.2, max_tokens=2048)
    await db.commit()
    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "你是联网搜索助手。先调用一次搜索工具，再用要点列出与查询直接相关的事实，"
                "每一点后面用 `[网页标题](网址)` 注明来源。没有搜到就说明没有搜到，不要凭记忆回答。"
            ),
        },
        {"role": "user", "content": query},
    ]
    for _ in range(_MAX_PAUSES):
        message, response = await _request_completion(
            target, messages, **_MODEL_SEARCH[target.provider], **options
        )
        # Anthropic may pause a long search. It goes on when it gets its message back.
        if response.get("stop_reason") != "pause_turn":
            break
        messages.append(message)
    return _message_text(message), _read_web_sources(message, response)
