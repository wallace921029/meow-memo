from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_actor
from app.core.database import get_db
from app.core.security import decode_token, decode_upload_ticket
from app.schemas.files import (
    FileAssetOut,
    FileCategory,
    FileListPageOut,
    FileResourceType,
)
from app.services import files as file_service
from app.services import mcp_keys as mcp_keys_service
from app.services import note_ranges
from app.services.audit import ActorContext

router = APIRouter(prefix="/files", tags=["files"])

CurrentActor = Annotated[ActorContext, Depends(get_current_actor)]
Database = Annotated[AsyncSession, Depends(get_db)]


def _try_extract_bearer_user_id(authorization: str | None) -> str | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization[7:].strip()
    if not token:
        return None
    return decode_token(token, expected_type="access")


@router.post("/upload", response_model=FileAssetOut, status_code=status.HTTP_201_CREATED)
async def upload_file(
    actor: CurrentActor,
    db: Database,
    file: UploadFile,
    from_editor: Annotated[bool, Form()] = False,
    resource_type: Annotated[FileResourceType | None, Form()] = None,
    resource_id: Annotated[str | None, Form()] = None,
) -> FileAssetOut:
    return await file_service.upload_file_asset(
        db,
        actor,
        file,
        from_editor=from_editor,
        resource_type=resource_type,
        resource_id=resource_id,
    )


@router.post(
    "/upload-by-ticket", response_model=FileAssetOut, status_code=status.HTTP_201_CREATED
)
async def upload_file_by_ticket(ticket: str, db: Database, file: UploadFile) -> FileAssetOut:
    """Upload link issued over MCP, for files too large to pass through a tool call."""
    claims = decode_upload_ticket(ticket)
    # Resolving the key again makes a deleted or expired key invalidate its links at once.
    actor = await mcp_keys_service.get_key_actor(db, claims["key_id"]) if claims else None
    invalid = HTTPException(status.HTTP_401_UNAUTHORIZED, detail="上传链接无效或已过期")
    if claims is None or actor is None:
        raise invalid
    if claims["resource_type"] == "note":
        # The note may have been moved into or out of the Wiki since.
        await note_ranges.check_note(db, actor, claims["resource_id"], "write")
    elif not actor.has_scope(f"{claims['resource_type']}s:write"):
        raise invalid
    return await file_service.upload_file_asset(
        db,
        actor,
        file,
        resource_type=claims["resource_type"],  # type: ignore[arg-type]
        resource_id=claims["resource_id"],
    )


@router.get("", response_model=FileListPageOut)
async def list_files(
    actor: CurrentActor,
    db: Database,
    resource_type: FileResourceType | None = None,
    resource_id: str | None = None,
    category: FileCategory | None = None,
    q: str | None = None,
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> FileListPageOut:
    return await file_service.list_file_assets(
        db,
        actor,
        resource_type=resource_type,
        resource_id=resource_id,
        category=category,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.get("/{file_id}/content")
async def get_file_content(
    db: Database,
    file_id: str,
    download: bool = False,
    exp: int | None = None,
    sig: str | None = None,
    share_token: str | None = None,
    share_access: str | None = None,
    authorization: str | None = Header(default=None),
    x_share_token: str | None = Header(default=None, alias="X-Share-Token"),
) -> StreamingResponse:
    user_id = _try_extract_bearer_user_id(authorization)
    asset, stream = await file_service.authorize_and_open_file(
        db,
        file_id,
        current_user_id=user_id,
        exp=exp,
        sig=sig,
        share_token=share_token,
        share_access=share_access or x_share_token,
    )
    can_inline = (not download) and (asset.mime_type in file_service.SAFE_INLINE_MIMES)
    # Browsers' built-in PDF viewers are blocked by `CSP: sandbox`; restrict PDFs safely while allowing inline viewing.
    csp = (
        "default-src 'none'; object-src 'self'; frame-ancestors 'self'"
        if (can_inline and asset.mime_type == "application/pdf")
        else "sandbox"
    )
    headers = {
        "Content-Disposition": file_service.content_disposition_header(
            asset.original_filename, inline=can_inline
        ),
        "Content-Length": str(asset.size_bytes),
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": csp,
        "Cache-Control": "private, no-store",
        "Referrer-Policy": "no-referrer",
    }
    return StreamingResponse(
        stream,
        media_type=asset.mime_type if can_inline else "application/octet-stream",
        headers=headers,
    )


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_file(
    actor: CurrentActor,
    db: Database,
    file_id: str,
) -> None:
    await file_service.soft_delete_file_asset(db, actor, file_id)
