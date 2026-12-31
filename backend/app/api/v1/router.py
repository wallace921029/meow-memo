from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    admin,
    auth,
    files,
    friends,
    knowledge,
    memories,
    note_groups,
    note_shares,
    notes,
    search,
    settings,
    tasks,
    todos,
    trash,
    wiki,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(files.router)
api_router.include_router(friends.router)
api_router.include_router(note_groups.router)
api_router.include_router(note_shares.router)
api_router.include_router(notes.router)
api_router.include_router(todos.router)
api_router.include_router(tasks.router)
api_router.include_router(knowledge.router)
api_router.include_router(memories.router)
api_router.include_router(search.router)
api_router.include_router(trash.router)
api_router.include_router(settings.router)
api_router.include_router(wiki.router)
