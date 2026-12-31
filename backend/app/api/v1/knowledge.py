from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_actor
from app.core.database import get_db
from app.core.security import decode_upload_ticket
from app.schemas.knowledge import (
    KnowledgeBaseCreate,
    KnowledgeBaseOut,
    KnowledgeBaseUpdate,
    KnowledgeDocumentContentOut,
    KnowledgeDocumentOut,
    KnowledgeDocumentPage,
    KnowledgeDocumentUpdate,
    KnowledgePassagePage,
    KnowledgeSearchResponse,
    KnowledgeTextCreate,
    KnowledgeUrlCreate,
)
from app.schemas.wiki import KnowledgeCitationOut
from app.services import knowledge as knowledge_service
from app.services import mcp_keys as mcp_keys_service
from app.services import wiki_links as wiki_links_service
from app.services.audit import ActorContext

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

CurrentActor = Annotated[ActorContext, Depends(get_current_actor)]
Database = Annotated[AsyncSession, Depends(get_db)]


@router.get("/bases", response_model=list[KnowledgeBaseOut])
async def list_bases(actor: CurrentActor, db: Database) -> list[KnowledgeBaseOut]:
    return await knowledge_service.list_bases(db, actor.tenant_id)


@router.post("/bases", response_model=KnowledgeBaseOut, status_code=status.HTTP_201_CREATED)
async def create_base(
    data: KnowledgeBaseCreate, actor: CurrentActor, db: Database
) -> KnowledgeBaseOut:
    return await knowledge_service.create_base(db, actor, data)


@router.patch("/bases/{base_id}", response_model=KnowledgeBaseOut)
async def update_base(
    base_id: str, data: KnowledgeBaseUpdate, actor: CurrentActor, db: Database
) -> KnowledgeBaseOut:
    return await knowledge_service.update_base(db, actor, base_id, data)


@router.delete("/bases/{base_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_base(base_id: str, actor: CurrentActor, db: Database) -> None:
    await knowledge_service.delete_base(db, actor, base_id)


@router.get("/search", response_model=KnowledgeSearchResponse)
async def search(
    actor: CurrentActor,
    db: Database,
    q: Annotated[str, Query(min_length=1, max_length=500)],
    base_id: str | None = None,
    document_id: str | None = None,
    tag: str | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> KnowledgeSearchResponse:
    return await knowledge_service.search_knowledge(
        db, actor.tenant_id, q, base_id=base_id, document_id=document_id, tag=tag, limit=limit
    )


@router.get("/documents", response_model=KnowledgeDocumentPage)
async def list_documents(
    actor: CurrentActor,
    db: Database,
    base_id: str | None = None,
    q: str | None = None,
    tag: str | None = None,
    status_filter: Annotated[
        Literal["failed", "unindexed"] | None,
        Query(alias="status"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> KnowledgeDocumentPage:
    return await knowledge_service.list_documents(
        db,
        actor.tenant_id,
        base_id=base_id,
        q=q,
        tag=tag,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/documents/text", response_model=KnowledgeDocumentOut, status_code=status.HTTP_201_CREATED
)
async def create_text_document(
    data: KnowledgeTextCreate, actor: CurrentActor, db: Database
) -> KnowledgeDocumentOut:
    return await knowledge_service.create_text_document(db, actor, data)


@router.post(
    "/documents/url", response_model=KnowledgeDocumentOut, status_code=status.HTTP_201_CREATED
)
async def import_web_page(
    data: KnowledgeUrlCreate, actor: CurrentActor, db: Database
) -> KnowledgeDocumentOut:
    return await knowledge_service.import_web_page(db, actor, data)


@router.post(
    "/documents/upload", response_model=KnowledgeDocumentOut, status_code=status.HTTP_201_CREATED
)
async def upload_document(
    actor: CurrentActor, db: Database, file: UploadFile, base_id: Annotated[str, Form()]
) -> KnowledgeDocumentOut:
    return await knowledge_service.upload_document(db, actor, base_id, file)


@router.post(
    "/documents/upload-by-ticket",
    response_model=KnowledgeDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document_by_ticket(
    ticket: str, db: Database, file: UploadFile
) -> KnowledgeDocumentOut:
    """Upload link issued over MCP, for files too large to pass through a tool call."""
    claims = decode_upload_ticket(ticket)
    # Resolving the key again makes a deleted or expired key invalidate its links at once.
    actor = await mcp_keys_service.get_key_actor(db, claims["key_id"]) if claims else None
    if (
        claims is None
        or claims["resource_type"] != "knowledge_base"
        or actor is None
        or not actor.has_scope("knowledge:write")
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="上传链接无效或已过期")
    return await knowledge_service.upload_document(db, actor, claims["resource_id"], file)


@router.get("/documents/{document_id}", response_model=KnowledgeDocumentOut)
async def get_document(document_id: str, actor: CurrentActor, db: Database) -> KnowledgeDocumentOut:
    return await knowledge_service.get_document(db, actor.tenant_id, document_id)


@router.get("/documents/{document_id}/text", response_model=KnowledgeDocumentContentOut)
async def get_document_text(
    document_id: str, actor: CurrentActor, db: Database
) -> KnowledgeDocumentContentOut:
    return await knowledge_service.get_text_content(db, actor.tenant_id, document_id)


@router.get("/documents/{document_id}/citations", response_model=list[KnowledgeCitationOut])
async def get_document_citations(
    document_id: str, actor: CurrentActor, db: Database
) -> list[KnowledgeCitationOut]:
    return await wiki_links_service.get_knowledge_doc_citations(db, actor, document_id)


@router.get("/documents/{document_id}/passages", response_model=KnowledgePassagePage)
async def read_passages(
    document_id: str,
    actor: CurrentActor,
    db: Database,
    start: Annotated[int, Query(ge=0)] = 0,
    page: Annotated[int | None, Query(ge=1, description="Start at this page instead.")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> KnowledgePassagePage:
    return await knowledge_service.read_passages(
        db, actor.tenant_id, document_id, start=start, page=page, limit=limit
    )


@router.patch("/documents/{document_id}", response_model=KnowledgeDocumentOut)
async def update_document(
    document_id: str, data: KnowledgeDocumentUpdate, actor: CurrentActor, db: Database
) -> KnowledgeDocumentOut:
    return await knowledge_service.update_document(db, actor, document_id, data)


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: str, actor: CurrentActor, db: Database) -> None:
    await knowledge_service.delete_document(db, actor, document_id)


@router.post("/documents/{document_id}/retry", response_model=KnowledgeDocumentOut)
async def retry_document(
    document_id: str, actor: CurrentActor, db: Database
) -> KnowledgeDocumentOut:
    return await knowledge_service.retry_document(db, actor, document_id)
