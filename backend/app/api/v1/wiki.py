from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_actor
from app.core import database
from app.core.database import get_db
from app.schemas.notes import NoteOut
from app.schemas.wiki import (
    AutomationStatusOut,
    WikiCompileRequest,
    WikiCompileResultOut,
    WikiConfigOut,
    WikiConfigUpdate,
    WikiHeldRequest,
    WikiLintOut,
    WikiLintRequest,
    WikiQueryOut,
    WikiQueryRequest,
    WikiQueryStepOut,
    WikiSaveAnswerRequest,
    WikiTopicAssignRequest,
    WikiTopicRenameRequest,
    WikiTopicsChangedOut,
    WikiTopicSuggestOut,
)
from app.services import wiki_ask, wiki_compile, wiki_topics, wiki_worker
from app.services import wiki_engine as wiki_service
from app.services.audit import ActorContext

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/wiki", tags=["wiki"])


@router.get("/config", response_model=WikiConfigOut)
async def get_wiki_config(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> WikiConfigOut:
    return await wiki_service.get_wiki_config(db, actor.tenant_id)


@router.get("/automation", response_model=AutomationStatusOut)
async def get_automation_status(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> AutomationStatusOut:
    return await wiki_service.get_automation_status(db, actor.tenant_id)


@router.put("/config", response_model=WikiConfigOut)
async def update_wiki_config(
    payload: WikiConfigUpdate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> WikiConfigOut:
    return await wiki_service.update_wiki_config(db, actor, payload)


@router.get("/lint", response_model=WikiLintOut)
async def get_wiki_lint(
    group_id: str | None = Query(default=None),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> WikiLintOut:
    return await wiki_service.run_wiki_lint(
        db, actor, WikiLintRequest(group_id=group_id, use_llm=False)
    )


@router.post("/lint", response_model=WikiLintOut)
async def run_wiki_lint(
    payload: WikiLintRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> WikiLintOut:
    return await wiki_service.run_wiki_lint(db, actor, payload)


@router.post("/compile", response_model=WikiCompileResultOut)
async def compile_to_wiki(
    payload: WikiCompileRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> WikiCompileResultOut:
    """One step. As long as `complete` is false in the answer, send the pending ids again."""
    return await wiki_compile.compile_sources_to_wiki(db, actor, payload)


@router.post("/build", response_model=AutomationStatusOut)
async def build_wiki_once(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> AutomationStatusOut:
    """Goes on in the background until everything there is now has been handled."""
    await wiki_service.build_wiki_once(db, actor)
    return await wiki_service.get_automation_status(db, actor.tenant_id)


@router.delete("/build", response_model=AutomationStatusOut)
async def stop_building_wiki(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> AutomationStatusOut:
    await wiki_service.stop_building_wiki(db, actor)
    return await wiki_service.get_automation_status(db, actor.tenant_id)


@router.post("/compile/held", response_model=AutomationStatusOut)
async def decide_held_sources(
    payload: WikiHeldRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> AutomationStatusOut:
    """Start or skip sources that automatic compilation did not begin with, as they are very long."""
    await wiki_worker.decide_held(db, actor.tenant_id, payload.ids, start=payload.action == "start")
    return await wiki_service.get_automation_status(db, actor.tenant_id)


@router.post("/query", response_model=WikiQueryOut)
async def query_wiki(
    payload: WikiQueryRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> WikiQueryOut:
    return await wiki_ask.query_wiki(db, actor, payload)


async def _answer_events(actor: ActorContext, payload: WikiQueryRequest) -> AsyncIterator[str]:
    """One JSON object per line: every step as it begins and ends, then the answer or a problem."""
    events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

    async def report(step: WikiQueryStepOut) -> None:
        events.put_nowait({"type": "step", "step": step.model_dump(mode="json")})

    async def answer() -> None:
        try:
            # Not the session of the request, which may end before the response does.
            async with database.AsyncSessionLocal() as db:
                result = await wiki_ask.query_wiki(db, actor, payload, on_step=report)
            events.put_nowait({"type": "result", "result": result.model_dump(mode="json")})
        except HTTPException as exc:
            events.put_nowait({"type": "error", "detail": str(exc.detail)})
        except Exception:
            logger.exception("Answering a question failed")
            events.put_nowait({"type": "error", "detail": "回答时出错，请稍后重试"})

    task = asyncio.create_task(answer())
    try:
        while True:
            event = await events.get()
            yield json.dumps(event, ensure_ascii=False) + "\n"
            if event["type"] != "step":
                return
    finally:
        # Whoever closes the page or stops the question must not pay for the rest of it.
        task.cancel()


@router.post(
    "/query/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/x-ndjson": {}}}},
)
async def stream_wiki_query(
    payload: WikiQueryRequest,
    actor: ActorContext = Depends(get_current_actor),
) -> StreamingResponse:
    """Like `/query`, but also tells what is being looked up meanwhile."""
    return StreamingResponse(
        _answer_events(actor, payload),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.post("/save-answer", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
async def save_answer_to_wiki(
    payload: WikiSaveAnswerRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> NoteOut:
    return await wiki_service.save_answer_to_wiki(db, actor, payload)


@router.post("/topics/suggest", response_model=WikiTopicSuggestOut)
async def suggest_topics(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> WikiTopicSuggestOut:
    return await wiki_topics.suggest_topics(db, actor)


@router.post("/topics/assign", response_model=WikiTopicsChangedOut)
async def assign_topics(
    payload: WikiTopicAssignRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> WikiTopicsChangedOut:
    return await wiki_topics.assign_topics(
        db, actor, payload.assignments, reviewed=payload.reviewed
    )


@router.patch("/topics/{group_id}", response_model=WikiTopicsChangedOut)
async def rename_topic(
    group_id: str,
    payload: WikiTopicRenameRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> WikiTopicsChangedOut:
    return await wiki_topics.rename_topic(db, actor, group_id, payload.name)


@router.delete("/topics/{group_id}", response_model=WikiTopicsChangedOut)
async def delete_topic(
    group_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> WikiTopicsChangedOut:
    return await wiki_topics.delete_topic(db, actor, group_id)
