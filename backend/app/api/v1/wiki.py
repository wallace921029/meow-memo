from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_actor
from app.core.database import get_db
from app.schemas.notes import NoteOut
from app.schemas.wiki import (
    AutomationStatusOut,
    WikiCompileRequest,
    WikiCompileResultOut,
    WikiConfigOut,
    WikiConfigUpdate,
    WikiLintOut,
    WikiLintRequest,
    WikiQueryOut,
    WikiQueryRequest,
    WikiSaveAnswerRequest,
    WikiTopicAssignRequest,
    WikiTopicRenameRequest,
    WikiTopicsChangedOut,
    WikiTopicSuggestOut,
)
from app.services import wiki_engine as wiki_service
from app.services import wiki_topics
from app.services.audit import ActorContext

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
    return await wiki_service.compile_sources_to_wiki(db, actor, payload)


@router.post("/query", response_model=WikiQueryOut)
async def query_wiki(
    payload: WikiQueryRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> WikiQueryOut:
    return await wiki_service.query_wiki(db, actor, payload)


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
