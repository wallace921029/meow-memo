from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_actor
from app.core.database import get_db
from app.schemas.notes import NoteCreate, NoteOut, NoteSummaryOut, NoteTreeOut, NoteUpdate
from app.services import notes as notes_service
from app.services.audit import ActorContext

router = APIRouter(prefix="/notes", tags=["notes"])


@router.get("", response_model=list[NoteSummaryOut])
async def list_notes(
    group_id: str | None = Query(default=None),
    ungrouped_only: bool = Query(default=False),
    note_type: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[NoteSummaryOut]:
    return await notes_service.list_notes(
        db,
        tenant_id=actor.tenant_id,
        group_id=group_id,
        ungrouped_only=ungrouped_only,
        note_type=note_type,
        tag=tag,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
async def create_note(
    payload: NoteCreate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> NoteOut:
    return await notes_service.create_note(db, actor, payload)


@router.post("/import", response_model=list[NoteOut], status_code=status.HTTP_201_CREATED)
async def import_notes(
    files: list[UploadFile] = File(...),
    group_id: str | None = Form(default=None),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[NoteOut]:
    created: list[NoteOut] = []
    for upload in files:
        filename = upload.filename or "untitled.md"
        ext = Path(filename).suffix.lower()
        if ext not in (".md", ".markdown", ".txt"):
            raise HTTPException(
                status_code=400, detail=f"仅支持导入 .md 或 .txt 文件（不支持 {filename}）"
            )
        raw = await upload.read()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("gb18030", errors="replace")
        title = Path(filename).stem.strip() or "未命名笔记"
        note_type = "txt" if ext == ".txt" else "md"
        note = await notes_service.create_note(
            db,
            actor,
            NoteCreate(
                title=title[:255],
                note_type=note_type,
                content=text,
                group_id=group_id or None,
                tags=[],
            ),
        )
        created.append(note)
    return created


@router.get("/export-all")
async def export_all_notes(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> Response:
    zip_bytes = await notes_service.export_all_notes_zip(db, actor.tenant_id)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="meow-memo-notes.zip"'},
    )


@router.get("/tree", response_model=NoteTreeOut)
async def get_note_tree(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> NoteTreeOut:
    return await notes_service.get_note_tree(db, actor.tenant_id)


@router.get("/{note_id}", response_model=NoteOut)
async def get_note(
    note_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> NoteOut:
    return await notes_service.get_note(db, actor.tenant_id, note_id)


@router.patch("/{note_id}", response_model=NoteOut)
async def update_note(
    note_id: str,
    payload: NoteUpdate,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> NoteOut:
    return await notes_service.update_note(db, actor, note_id, payload)


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(
    note_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    await notes_service.soft_delete_note(db, actor, note_id)


@router.get("/{note_id}/export")
async def export_note(
    note_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> Response:
    note = await notes_service.get_note(db, actor.tenant_id, note_id)
    ext = "txt" if note.note_type == "txt" else "md"
    media_type = "text/plain; charset=utf-8" if ext == "txt" else "text/markdown; charset=utf-8"
    filename = f"{note.title}.{ext}"
    encoded = quote(filename)
    return Response(
        content=note.content.encode("utf-8"),
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
    )
