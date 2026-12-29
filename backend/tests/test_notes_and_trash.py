from __future__ import annotations

import io
import zipfile

import pytest

from tests.conftest import register_and_headers


@pytest.mark.asyncio
async def test_notes_groups_import_export_and_trash(client):
    headers, _ = await register_and_headers(client, "noter", "noter@example.com")

    # Nested groups + cycle check
    root = (await client.post("/api/v1/note-groups", json={"name": "Work"}, headers=headers)).json()
    child = (
        await client.post(
            "/api/v1/note-groups",
            json={"name": "Projects", "parent_id": root["id"]},
            headers=headers,
        )
    ).json()
    cycle_resp = await client.patch(
        f"/api/v1/note-groups/{root['id']}",
        json={"parent_id": child["id"]},
        headers=headers,
    )
    assert cycle_resp.status_code == 400

    tree = (await client.get("/api/v1/note-groups", headers=headers)).json()
    assert len(tree) == 1
    assert tree[0]["children"][0]["name"] == "Projects"

    # Create .md and .txt notes
    md_note = (
        await client.post(
            "/api/v1/notes",
            json={
                "title": "Architecture",
                "note_type": "md",
                "content": "# Meow Memo\n\n- SQLite\n- PostgreSQL",
                "group_id": child["id"],
                "tags": ["design", "v1"],
                "is_pinned": True,
            },
            headers=headers,
        )
    ).json()
    txt_note = (
        await client.post(
            "/api/v1/notes",
            json={
                "title": "Scratchpad",
                "note_type": "txt",
                "content": "plain text note",
                "tags": ["scratch"],
            },
            headers=headers,
        )
    ).json()

    assert md_note["note_type"] == "md"
    assert txt_note["note_type"] == "txt"

    directory = (await client.get("/api/v1/notes/tree", headers=headers)).json()
    assert directory["groups"][0]["children"][0]["id"] == child["id"]
    assert directory["notes"] == [
        {"id": md_note["id"], "group_id": child["id"], "title": md_note["title"]},
        {"id": txt_note["id"], "group_id": None, "title": txt_note["title"]},
    ]

    # Untitled note automatically derives title from first non-empty line
    auto_titled = (
        await client.post(
            "/api/v1/notes",
            json={"title": "", "content": "\n# 自动提取的标题\n正文内容"},
            headers=headers,
        )
    ).json()
    assert auto_titled["title"] == "自动提取的标题"

    # Empty note updated with content also adopts first line as title
    blank_note = (
        await client.post("/api/v1/notes", json={"title": "", "content": ""}, headers=headers)
    ).json()
    assert blank_note["title"] == "未命名笔记"
    updated_blank = (
        await client.patch(
            f"/api/v1/notes/{blank_note['id']}",
            json={"content": "- [ ] 第一条待办事项\n更多说明"},
            headers=headers,
        )
    ).json()
    assert updated_blank["title"] == "第一条待办事项"

    # YAML frontmatter extracts title & tags and skips frontmatter in excerpt
    fm_note = (
        await client.post(
            "/api/v1/notes",
            json={
                "title": "",
                "content": "---\ntitle: YAML 元信息标题\ntags: [frontmatter, obsidian]\nauthor: youzhi\n---\n\n正文第一段内容。",
            },
            headers=headers,
        )
    ).json()
    assert fm_note["title"] == "YAML 元信息标题"
    assert set(fm_note["tags"]) == {"frontmatter", "obsidian"}

    listed_notes = (await client.get("/api/v1/notes", headers=headers)).json()
    fm_summary = next(item for item in listed_notes if item["id"] == fm_note["id"])
    assert "正文第一段内容" in fm_summary["excerpt"]
    assert "author:" not in fm_summary["excerpt"]

    # Import .md and .txt files
    import_resp = await client.post(
        "/api/v1/notes/import",
        files=[
            ("files", ("meeting.md", b"# Standup\nDone!", "text/markdown")),
            ("files", ("todo.txt", b"buy cat food", "text/plain")),
        ],
        data={"group_id": root["id"]},
        headers=headers,
    )
    assert import_resp.status_code == 201
    imported = import_resp.json()
    assert len(imported) == 2
    assert {n["note_type"] for n in imported} == {"md", "txt"}

    # Export single & zip
    single_exp = await client.get(f"/api/v1/notes/{md_note['id']}/export", headers=headers)
    assert single_exp.status_code == 200
    assert "# Meow Memo" in single_exp.text

    zip_exp = await client.get("/api/v1/notes/export-all", headers=headers)
    assert zip_exp.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(zip_exp.content))
    names = zf.namelist()
    assert "Work/Projects/Architecture.md" in names
    assert "Scratchpad.txt" in names

    # Soft delete -> trash -> restore -> delete -> empty trash
    del_resp = await client.delete(f"/api/v1/notes/{txt_note['id']}", headers=headers)
    assert del_resp.status_code == 204
    directory = (await client.get("/api/v1/notes/tree", headers=headers)).json()
    assert all(note["id"] != txt_note["id"] for note in directory["notes"])
    trash = (await client.get("/api/v1/trash", headers=headers)).json()
    assert any(item["id"] == txt_note["id"] and item["resource_type"] == "note" for item in trash)

    restore = await client.post(f"/api/v1/trash/note/{txt_note['id']}/restore", headers=headers)
    assert restore.status_code == 204
    assert (await client.get(f"/api/v1/notes/{txt_note['id']}", headers=headers)).status_code == 200

    await client.delete(f"/api/v1/notes/{txt_note['id']}", headers=headers)
    empty = (await client.delete("/api/v1/trash/empty", headers=headers)).json()
    assert empty["purged"] >= 1
    assert (await client.get("/api/v1/trash", headers=headers)).json() == []
