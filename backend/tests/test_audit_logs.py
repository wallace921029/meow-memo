from sqlalchemy import delete

from app.core import database
from app.models.models import AuditLog
from tests.conftest import new_invite_code, register_and_headers


async def test_audit_log_pagination_and_actor_filter(client):
    headers, owner = await register_and_headers(client, "owner", "owner@example.com")
    invite = await new_invite_code(client, headers)
    _, other = await register_and_headers(
        client, "other", "other@example.com", invite_code=invite
    )

    # Start from an empty log: creating the invite code above was recorded too.
    async with database.AsyncSessionLocal() as db:
        await db.execute(delete(AuditLog))
        await db.commit()

    # Equal timestamps exercise the tie-breaker across the page boundary.
    timestamp = database.utcnow()
    async with database.AsyncSessionLocal() as db:
        for i in range(14):
            db.add(AuditLog(
                id=f"log-{i:02}",
                tenant_id=(other if i == 13 else owner)["user"]["id"],
                actor_type="user" if i in (2, 7) else "mcp",
                created_at=timestamp,
                action="create_note",
                resource_type="note",
                summary=f"Note {i}",
            ))
        await db.commit()

    async def fetch_page(**params):
        response = await client.get("/api/v1/audit-logs/page", params=params, headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    first = await fetch_page()
    assert first["total"] == 13
    assert first["limit"] == 10 and first["offset"] == 0 and first["has_more"]
    assert [item["id"] for item in first["items"]] == [f"log-{i:02}" for i in range(12, 2, -1)]

    last = await fetch_page(offset=10)
    assert last["total"] == 13 and last["offset"] == 10 and not last["has_more"]
    assert [item["id"] for item in last["items"]] == ["log-02", "log-01", "log-00"]

    ai = await fetch_page(actor_type="mcp", offset=10)
    assert ai["total"] == 11 and not ai["has_more"]
    assert [item["id"] for item in ai["items"]] == ["log-00"]

    human = await fetch_page(actor_type="user", limit=1)
    assert human["total"] == 2 and human["has_more"]
    assert [item["id"] for item in human["items"]] == ["log-07"]

    empty = await fetch_page(actor_type="user", offset=2)
    assert empty["total"] == 2 and empty["items"] == [] and not empty["has_more"]
