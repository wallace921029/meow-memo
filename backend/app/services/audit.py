from __future__ import annotations

from dataclasses import dataclass, field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import AuditLog
from app.schemas.settings import AuditLogOut, AuditLogPageOut


@dataclass
class ActorContext:
    tenant_id: str
    actor_type: str = "user"  # "user" | "mcp"
    api_key_id: str | None = None
    api_key_name: str | None = None
    scopes: list[str] = field(default_factory=list)

    @property
    def source_type(self) -> str:
        return "mcp" if self.actor_type == "mcp" else "human"

    @property
    def source_label(self) -> str | None:
        if self.actor_type == "mcp":
            return self.api_key_name or "MCP Agent"
        return None

    def has_scope(self, scope: str) -> bool:
        if self.actor_type == "user":
            return True
        return scope in self.scopes


async def record_audit(
    db: AsyncSession,
    actor: ActorContext,
    action: str,
    resource_type: str,
    resource_id: str | None,
    summary: str,
) -> AuditLog:
    log = AuditLog(
        tenant_id=actor.tenant_id,
        actor_type=actor.actor_type,
        api_key_id=actor.api_key_id,
        api_key_name=actor.api_key_name,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        summary=summary[:500],
    )
    db.add(log)
    return log


def _audit_log_filters(tenant_id: str, actor_type: str | None):
    filters = [AuditLog.tenant_id == tenant_id]
    if actor_type in ("user", "mcp"):
        filters.append(AuditLog.actor_type == actor_type)
    return filters


async def list_audit_logs(
    db: AsyncSession,
    tenant_id: str,
    actor_type: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[AuditLog]:
    stmt = (
        select(AuditLog)
        .where(*_audit_log_filters(tenant_id, actor_type))
        .order_by(desc(AuditLog.created_at), desc(AuditLog.id))
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def list_audit_logs_page(
    db: AsyncSession,
    tenant_id: str,
    actor_type: str | None = None,
    limit: int = 10,
    offset: int = 0,
) -> AuditLogPageOut:
    total = await db.scalar(
        select(func.count()).select_from(AuditLog).where(*_audit_log_filters(tenant_id, actor_type))
    ) or 0
    logs = await list_audit_logs(db, tenant_id, actor_type, limit, offset)
    return AuditLogPageOut(
        items=[AuditLogOut.model_validate(log) for log in logs],
        total=total,
        limit=limit,
        offset=offset,
        has_more=offset + len(logs) < total,
    )
