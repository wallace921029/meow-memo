from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_actor
from app.core.database import get_db
from app.schemas.search import SearchRequest, SearchResponse
from app.services import search as search_service
from app.services.audit import ActorContext

router = APIRouter(prefix="/search", tags=["search"])


@router.post("", response_model=SearchResponse)
async def search(
    payload: SearchRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> SearchResponse:
    return await search_service.unified_search(db, actor.tenant_id, payload)
