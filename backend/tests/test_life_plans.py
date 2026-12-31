import pytest
from app.core.plans import PLAN_COLUMNS, ensure_plan_columns
from app.services import llm
from sqlalchemy import create_engine, inspect, text
from tests.test_mcp_alignment import _err, _key, _ok, _two_users


def test_legacy_plan_upgrade_twice():
    with create_engine("sqlite://").begin() as conn:
        conn.execute(text("CREATE TABLE task_projects (id TEXT, key TEXT)"))
        conn.execute(text("INSERT INTO task_projects VALUES ('old','TRIP')"))
        conn.execute(text("CREATE TABLE task_columns (project_id TEXT, name TEXT)"))
        conn.execute(text("INSERT INTO task_columns VALUES ('old','原有阶段')"))
        for _ in range(2):
            ensure_plan_columns(conn)
        assert set(PLAN_COLUMNS) <= {c["name"] for c in inspect(conn).get_columns("task_projects")}
        assert conn.execute(text("SELECT key, archived_at FROM task_projects")).one() == ("TRIP", None)
        assert conn.scalar(text("SELECT name FROM task_columns")) == "原有阶段"


async def test_plan_templates_and_today(client):
    owner, _, other, _ = await _two_users(client)
    key = await _key(client, owner)
    read_only = await _key(client, owner, ["tasks:read"])
    other_key = await _key(client, other)
    group = "manage_task_project"
    templates = (await _ok(client, read_only, "query_tasks", mode="templates"))["templates"]
    assert templates == (await client.get("/api/v1/task-projects/templates", headers=owner)).json()
    assert len(templates) == 8
    basic = await _ok(client, key, group, action="create", name="日常")
    assert [c["name"] for c in basic["columns"]] == ["待开始", "进行中", "已完成"]
    for template in templates:
        plan = await _ok(
            client, key, group, action="create", name=template["name"], template=template["id"]
        )
        assert plan["icon"] == template["icon"]
        assert [c["name"] for c in plan["columns"]] == [c["name"] for c in template["columns"]]
        assert plan["columns"][-1]["category"] == "done"

    note = await _ok(client, key, "manage_note", action="create", title="书单")
    link = {"linked_note_id": note["id"]}
    assert "关联笔记" in await _err(client, other_key, group, action="create", name="X", **link)
    plan = await _ok(
        client,
        key,
        group,
        action="create",
        name="阅读",
        locale="en",
        template="reading",
        icon="📕",
        cover="sky",
        **link,
    )
    assert [c["name"] for c in plan["columns"]] == ["To read", "Reading", "Finished"]
    assert plan["icon"] == "📕" and plan["cover"] == "sky"
    pid = plan["id"]
    ref = {"project_id": pid}
    for title, due, stage in [
        ("overdue", "2026-01-01", 0),
        ("today", "2026-01-02", 1),
        ("done", "2026-01-02", 2),
        ("later", "2026-01-03", 0),
        ("undated", None, 0),
    ]:
        await _ok(
            client,
            key,
            "manage_task",
            action="create",
            title=title,
            due_date=due,
            column_id=plan["columns"][stage]["id"],
            **ref,
            **link,
        )
    today = {"mode": "today", "today": "2026-01-02"}
    page = await _ok(client, read_only, "query_tasks", **today)
    assert [t["title"] for t in page["items"]] == ["overdue", "today"]
    rest = await client.get("/api/v1/tasks?today_only=true&today=2026-01-02", headers=owner)
    assert [t["id"] for t in page["items"]] == [t["id"] for t in rest.json()["items"]]
    assert not (await _ok(client, other_key, "query_tasks", **today))["items"]
    assert (await _ok(client, key, "query_tasks", **link))["total"] == 5
    assert (await _ok(client, key, "query_tasks", mode="projects", **link))["projects"][0]["id"] == pid
    board = await _ok(client, key, "query_tasks", mode="board", q="today", **ref)
    assert board["total_tasks"] == 1
    assert (board["project"]["open_count"], board["project"]["total_count"]) == (4, 5)
    await _ok(client, key, "manage_todo", action="create", title="other")
    await _ok(client, key, "manage_todo", action="create", title="linked", **link)
    assert (await _ok(client, key, "list_todos", **link))["total"] == 1
    assert "tasks:write" in await _err(client, read_only, group, action="update", archived=True, **ref)
    archived = await _ok(client, key, group, action="update", archived=True, cover="", **ref)
    assert archived["archived_at"] and not archived["cover"]
    assert not (await _ok(client, key, "query_tasks", **today))["items"]
    assert (await _ok(client, key, "query_tasks", archived=True))["total"] == 5
    assert not (await _ok(client, key, "list_trash", resource_type="task_project"))["items"]
    assert (
        await client.patch(f"/api/v1/task-projects/{pid}", headers=other, json={"archived": False})
    ).status_code == 404
    restored = await client.patch(
        f"/api/v1/task-projects/{pid}", headers=owner, json={"archived": False}
    )
    assert restored.json()["archived_at"] is None
    assert (await _ok(client, key, "query_tasks", **today))["total"] == 2


@pytest.mark.parametrize("valid", [True, False])
async def test_plan_ai_preview_never_writes(client, monkeypatch, valid):
    owner, user, _, _ = await _two_users(client)

    async def completion(db, tenant_id, messages, **options):
        assert tenant_id == user["id"] and messages[1]["content"] == "trip"
        assert options["json_mode"]
        if valid:
            return '{"summary":"下一步", "tasks":["订票", "订票", "打包"]}'
        return '{"summary":"bad", "tasks":[""]}'

    monkeypatch.setattr(llm, "chat_completion", completion)
    response = await client.post(
        "/api/v1/task-projects/suggestions", headers=owner, json={"source": "trip"}
    )
    assert response.status_code == (200 if valid else 502)
    if valid:
        assert response.json()["tasks"] == ["订票", "打包"]
    assert not (await client.get("/api/v1/task-projects", headers=owner)).json()


async def test_shared_plan_does_not_grant_note_access(client):
    owner, _, other, bob = await _two_users(client)
    key, guest = await _key(client, owner), await _key(client, other)
    limited = await _key(client, owner, ["tasks:read", "tasks:write"])
    await _ok(client, key, "manage_friend", action="request", user=bob["id"])
    pending = (await _ok(client, guest, "list_people"))["pending_requests"]
    await _ok(client, guest, "manage_friend", action="accept", request_id=pending[0]["id"])
    note = await _ok(client, key, "manage_note", action="create", title="private")
    link = {"linked_note_id": note["id"]}
    plan = await _ok(client, key, "manage_task_project", action="create", name="shared", **link)
    await _ok(
        client,
        key,
        "manage_collaborator",
        action="set",
        resource_type="task_project",
        resource_id=plan["id"],
        user=bob["id"],
        role="editor",
    )
    await _ok(client, key, "manage_task", action="create", title="trip", project_id=plan["id"], **link)
    for reader in (limited, guest):
        board = await _ok(client, reader, "query_tasks", mode="board", project_id=plan["id"])
        assert board["project"]["linked_note_id"] is None
        assert board["lanes"][0]["tasks"][0]["linked_note_id"] is None
        assert "关联笔记" in await _err(client, reader, "query_tasks", **link)
    assert "所有者" in await _err(
        client, guest, "manage_task_project", action="update", project_id=plan["id"], archived=True
    )
