from __future__ import annotations

from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.core.config import Settings, get_settings
from app.services import storage as storage_svc
from app.services.file_storage import (
    S3StorageBackend,
    StorageObjectNotFoundError,
    get_storage_backend,
)

PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


async def _register_with_invite(
    client,
    email: str,
    password: str = "secret123",
    invite_code: str | None = None,
) -> dict:
    payload: dict = {"email": email, "password": password}
    if invite_code is not None:
        payload["invite_code"] = invite_code
    res = await client.post("/api/v1/auth/register", json=payload)
    assert res.status_code == 201, res.text
    return res.json()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_files_upload_stream_filter_delete_and_trash_cleanup(client, tmp_path, monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path / "uploads"))
    get_settings.cache_clear()

    try:
        admin = await _register_with_invite(client, "fileadmin@example.com")
        headers = _auth(admin["access_token"])

        # Create a note, a todo, and a task
        note_res = await client.post(
            "/api/v1/notes", json={"title": "Travel Plan", "content": "# Kyoto"}, headers=headers
        )
        assert note_res.status_code == 201
        note_id = note_res.json()["id"]

        todo_res = await client.post(
            "/api/v1/todos", json={"title": "Book JR Pass"}, headers=headers
        )
        assert todo_res.status_code == 201
        todo_id = todo_res.json()["id"]

        proj_res = await client.post(
            "/api/v1/task-projects", json={"name": "Trip Board", "key": "TRIP"}, headers=headers
        )
        assert proj_res.status_code == 201
        proj = proj_res.json()
        task_res = await client.post(
            "/api/v1/tasks",
            json={
                "project_id": proj["id"],
                "column_id": proj["columns"][0]["id"],
                "title": "Pack Camera",
            },
            headers=headers,
        )
        assert task_res.status_code == 201
        task_id = task_res.json()["id"]

        # 1. Upload PNG to Note
        up_note = await client.post(
            "/api/v1/files/upload",
            data={"resource_type": "note", "resource_id": note_id},
            files={"file": ("kyoto.png", PNG_1X1, "image/png")},
            headers=headers,
        )
        assert up_note.status_code == 201, up_note.text
        img_file = up_note.json()
        assert img_file["category"] == "image"
        assert img_file["is_image"] is True
        assert img_file["size_bytes"] == len(PNG_1X1)
        assert img_file["resource_title"] == "Travel Plan"

        # 2. Upload PDF to Todo
        pdf_bytes = b"%PDF-1.4\n%MeowMemoTest\n" + b"0" * 512
        up_todo = await client.post(
            "/api/v1/files/upload",
            data={"resource_type": "todo", "resource_id": todo_id},
            files={"file": ("ticket.pdf", pdf_bytes, "application/pdf")},
            headers=headers,
        )
        assert up_todo.status_code == 201, up_todo.text
        pdf_file = up_todo.json()
        assert pdf_file["category"] == "document"

        # 3. Upload ZIP to Task
        zip_bytes = b"PK\x03\x04" + b"x" * 256
        up_task = await client.post(
            "/api/v1/files/upload",
            data={"resource_type": "task", "resource_id": task_id},
            files={"file": ("assets.zip", zip_bytes, "application/zip")},
            headers=headers,
        )
        assert up_task.status_code == 201, up_task.text
        zip_file = up_task.json()
        assert zip_file["category"] == "archive"

        # 4. Blocked dangerous extensions & empty file
        blocked = await client.post(
            "/api/v1/files/upload",
            data={"resource_type": "note", "resource_id": note_id},
            files={"file": ("malware.exe", b"MZ1234", "application/octet-stream")},
            headers=headers,
        )
        assert blocked.status_code == 400

        blocked_html = await client.post(
            "/api/v1/files/upload",
            data={"resource_type": "note", "resource_id": note_id},
            files={"file": ("xss.html", b"<script>alert(1)</script>", "text/html")},
            headers=headers,
        )
        assert blocked_html.status_code == 400

        empty = await client.post(
            "/api/v1/files/upload",
            data={"resource_type": "note", "resource_id": note_id},
            files={"file": ("empty.txt", b"", "text/plain")},
            headers=headers,
        )
        assert empty.status_code == 400

        # 5. Stream content: inline for PNG, attachment for ZIP, anonymous blocked
        anon = await client.get(img_file["content_url"])
        assert anon.status_code == 403

        img_resp = await client.get(img_file["signed_url"])
        assert img_resp.status_code == 200
        assert img_resp.content == PNG_1X1
        assert img_resp.headers["content-disposition"].startswith("inline;")
        assert img_resp.headers["x-content-type-options"] == "nosniff"

        zip_resp = await client.get(zip_file["signed_url"])
        assert zip_resp.status_code == 200
        assert zip_resp.content == zip_bytes
        assert zip_resp.headers["content-disposition"].startswith("attachment;")

        # 6. Storage breakdown reflects files_bytes
        storage_res = await client.get("/api/v1/auth/storage", headers=headers)
        assert storage_res.status_code == 200
        bd = storage_res.json()["breakdown"]
        expected_files_bytes = len(PNG_1X1) + len(pdf_bytes) + len(zip_bytes)
        assert bd["files_bytes"] == expected_files_bytes

        # 7. File Manager listing, filter, search, pagination
        page1 = await client.get("/api/v1/files?limit=2&offset=0", headers=headers)
        assert page1.status_code == 200
        p1 = page1.json()
        assert p1["total"] == 3
        assert len(p1["items"]) == 2
        assert p1["has_more"] is True
        assert p1["summary"]["total_files"] == 3
        assert p1["summary"]["total_bytes"] == expected_files_bytes

        only_images = await client.get("/api/v1/files?category=image", headers=headers)
        assert only_images.json()["total"] == 1
        assert only_images.json()["items"][0]["id"] == img_file["id"]

        by_query = await client.get("/api/v1/files?q=ticket", headers=headers)
        assert by_query.json()["total"] == 1
        assert by_query.json()["items"][0]["id"] == pdf_file["id"]

        # 8. Delete one file -> links stop working at once, purging it frees the storage
        del_res = await client.delete(f"/api/v1/files/{zip_file['id']}", headers=headers)
        assert del_res.status_code == 204
        gone = await client.get(zip_file["signed_url"])
        assert gone.status_code == 404
        purged = await client.delete(f"/api/v1/trash/file/{zip_file['id']}", headers=headers)
        assert purged.status_code == 204

        # 9. Trash + permanent purge of note automatically deletes attached files
        soft_del = await client.delete(f"/api/v1/notes/{note_id}", headers=headers)
        assert soft_del.status_code == 204
        purge = await client.delete(f"/api/v1/trash/note/{note_id}", headers=headers)
        assert purge.status_code == 204
        img_gone = await client.get(img_file["signed_url"])
        assert img_gone.status_code == 404

        after_storage = await client.get("/api/v1/auth/storage", headers=headers)
        assert after_storage.json()["breakdown"]["files_bytes"] == len(pdf_bytes)
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_per_tier_single_file_limit_and_collaboration_and_public_share(
    client, tmp_path, monkeypatch
):
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("STORAGE_LOCAL_DIR", str(tmp_path / "uploads"))
    get_settings.cache_clear()

    # Temporarily shrink Lv.1 max_file_bytes to 1024 B and Lv.2 to 4096 B for fast deterministic test
    orig_lv1 = storage_svc.USER_LEVEL_SPECS[1]
    orig_lv2 = storage_svc.USER_LEVEL_SPECS[2]
    monkeypatch.setitem(
        storage_svc.USER_LEVEL_SPECS,
        1,
        storage_svc.UserLevelSpec(
            level=1,
            code=orig_lv1.code,
            name_zh=orig_lv1.name_zh,
            name_en=orig_lv1.name_en,
            quota_gb=1,
            quota_bytes=1 * storage_svc.GIB,
            max_file_mb=1,
            max_file_bytes=1024,
        ),
    )
    monkeypatch.setitem(
        storage_svc.USER_LEVEL_SPECS,
        2,
        storage_svc.UserLevelSpec(
            level=2,
            code=orig_lv2.code,
            name_zh=orig_lv2.name_zh,
            name_en=orig_lv2.name_en,
            quota_gb=5,
            quota_bytes=5 * storage_svc.GIB,
            max_file_mb=4,
            max_file_bytes=4096,
        ),
    )

    try:
        admin = await _register_with_invite(client, "owner@example.com")
        admin_h = _auth(admin["access_token"])
        invite_code = (await client.get("/api/v1/admin/invite-code", headers=admin_h)).json()[
            "invite_code"
        ]

        alice = await _register_with_invite(client, "alice@example.com", invite_code=invite_code)
        bob = await _register_with_invite(client, "bob@example.com", invite_code=invite_code)
        alice_h = _auth(alice["access_token"])
        bob_h = _auth(bob["access_token"])

        # Alice is Lv.1 (1024 B limit): 2048 B file rejected with 413
        note_res = await client.post(
            "/api/v1/notes", json={"title": "Shared Guide", "content": "Hello"}, headers=alice_h
        )
        note_id = note_res.json()["id"]

        too_big = await client.post(
            "/api/v1/files/upload",
            data={"resource_type": "note", "resource_id": note_id},
            files={"file": ("big.txt", b"a" * 2048, "text/plain")},
            headers=alice_h,
        )
        assert too_big.status_code == 413

        # Admin upgrades Alice to Lv.2 (4096 B limit) -> same 2048 B file succeeds
        up_lv = await client.patch(
            f"/api/v1/admin/users/{alice['user']['id']}/level",
            json={"level": 2},
            headers=admin_h,
        )
        assert up_lv.status_code == 200
        ok_upload = await client.post(
            "/api/v1/files/upload",
            data={"resource_type": "note", "resource_id": note_id},
            files={"file": ("big.txt", b"a" * 2048, "text/plain")},
            headers=alice_h,
        )
        assert ok_upload.status_code == 201
        alice_file = ok_upload.json()

        # Make Alice & Bob friends and add Bob as VIEWER on the note
        req_res = await client.post(
            "/api/v1/friends/requests",
            json={"target_user_id": bob["user"]["id"]},
            headers=alice_h,
        )
        assert req_res.status_code == 201
        acc_res = await client.post(
            f"/api/v1/friends/requests/{req_res.json()['id']}/accept",
            headers=bob_h,
        )
        assert acc_res.status_code == 200

        add_viewer = await client.post(
            f"/api/v1/collaborations/note/{note_id}",
            json={"user_id": bob["user"]["id"], "role": "viewer"},
            headers=alice_h,
        )
        assert add_viewer.status_code == 200

        # Bob (viewer) can list & read file, but CANNOT upload or delete
        bob_list = await client.get(
            f"/api/v1/files?resource_type=note&resource_id={note_id}", headers=bob_h
        )
        assert bob_list.status_code == 200
        assert bob_list.json()["total"] == 1
        assert bob_list.json()["summary"]["max_file_bytes"] == 4096
        assert (
            await client.delete(f"/api/v1/files/{alice_file['id']}", headers=bob_h)
        ).status_code == 403
        assert bob_list.json()["items"][0]["can_delete"] is False

        bob_read = await client.get(alice_file["content_url"], headers=bob_h)
        assert bob_read.status_code == 200

        bob_up = await client.post(
            "/api/v1/files/upload",
            data={"resource_type": "note", "resource_id": note_id},
            files={"file": ("try.png", PNG_1X1, "image/png")},
            headers=bob_h,
        )
        assert bob_up.status_code == 403

        # Promote Bob to EDITOR -> Bob can upload, and size counts against Alice's storage!
        await client.post(
            f"/api/v1/collaborations/note/{note_id}",
            json={"user_id": bob["user"]["id"], "role": "editor"},
            headers=alice_h,
        )
        bob_up2 = await client.post(
            "/api/v1/files/upload",
            data={"resource_type": "note", "resource_id": note_id},
            files={"file": ("collab.png", PNG_1X1, "image/png")},
            headers=bob_h,
        )
        assert bob_up2.status_code == 201
        collab_img = bob_up2.json()
        assert collab_img["tenant_id"] == alice["user"]["id"]
        assert collab_img["uploaded_by_user_id"] == bob["user"]["id"]

        # Public share with password -> anonymous blocked without share_access, allowed after verify
        share_res = await client.put(
            f"/api/v1/notes/{note_id}/share",
            json={"is_enabled": True, "password": "meow"},
            headers=alice_h,
        )
        assert share_res.status_code == 200
        share_token = share_res.json()["share_token"]

        blocked_pub = await client.get(f"{collab_img['content_url']}?share_token={share_token}")
        assert blocked_pub.status_code == 403

        verify_res = await client.post(
            f"/api/v1/public/shares/{share_token}/verify",
            json={"password": "meow"},
        )
        assert verify_res.status_code == 200
        verified = verify_res.json()
        assert len(verified["attachments"]) == 2
        pub_img_url = next(a["url"] for a in verified["attachments"] if a["id"] == collab_img["id"])
        ok_pub = await client.get(pub_img_url)
        assert ok_pub.status_code == 200
        assert ok_pub.content == PNG_1X1
        grant = parse_qs(urlsplit(pub_img_url).query)["share_access"][0]
        locked = await client.get(
            f"/api/v1/public/shares/{share_token}", headers={"X-Share-Token": grant}
        )
        assert locked.json()["requires_password"] and not locked.json()["attachments"]
        sibling = await client.get(
            alice_file["content_url"], params={"share_token": share_token, "share_access": grant}
        )
        assert sibling.status_code == 403

        # A Markdown link alone must never publish an unrelated asset.
        private = await client.post(
            "/api/v1/files/upload", files={"file": ("private.txt", b"secret")}, headers=alice_h
        )
        private_url = private.json()["content_url"]
        patched = await client.patch(
            f"/api/v1/notes/{note_id}", json={"content": f"[other]({private_url})"}, headers=alice_h
        )
        assert patched.status_code == 200
        unrelated = await client.get(
            private_url,
            params={"share_token": share_token},
            headers={"X-Share-Token": verified["access_token"]},
        )
        assert unrelated.status_code == 403
        await client.put(
            f"/api/v1/notes/{note_id}/share", json={"is_enabled": False}, headers=alice_h
        )
        assert (await client.get(pub_img_url)).status_code == 403
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_s3_storage_backend_sigv4_put_get_delete(tmp_path):
    store: dict[str, bytes] = {}
    seen_requests: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        assert request.headers.get("Authorization", "").startswith("AWS4-HMAC-SHA256 ")
        assert "x-amz-date" in request.headers
        assert "x-amz-content-sha256" in request.headers
        path = request.url.path
        if request.method == "PUT":
            store[path] = await request.aread()
            return httpx.Response(200)
        if request.method == "GET":
            if path not in store:
                return httpx.Response(404)
            return httpx.Response(200, content=store[path])
        if request.method == "DELETE":
            store.pop(path, None)
            return httpx.Response(204)
        return httpx.Response(405)

    backend = S3StorageBackend(
        bucket="meow-bucket",
        access_key_id="AKIA_TEST",
        secret_access_key="SECRET_TEST",
        region="ap-southeast-1",
        endpoint_url="https://minio.local:9000",
        prefix="uploads",
        force_path_style=True,
        transport=httpx.MockTransport(handler),
    )

    await backend.put_bytes("tenant1/2026/12/test.png", PNG_1X1, "image/png")
    assert "/meow-bucket/uploads/tenant1/2026/12/test.png" in store
    fetched = await backend.get_bytes("tenant1/2026/12/test.png")
    assert fetched == PNG_1X1

    source = tmp_path / "upload.bin"
    payload = b"a" * 150_000
    source.write_bytes(payload)
    await backend.put_file("large", source)
    assert int(seen_requests[-1].headers["Content-Length"]) == len(payload)
    assert await backend.get_bytes("large") == payload
    await backend.delete("large")

    await backend.delete("tenant1/2026/12/test.png")
    with pytest.raises(StorageObjectNotFoundError):
        await backend.get_bytes("tenant1/2026/12/test.png")


@pytest.mark.parametrize(
    "provider,endpoint,region,expected_url",
    [
        (
            "oss",
            "https://s3.oss-cn-hangzhou.aliyuncs.com",
            "cn-hangzhou",
            "https://demo.s3.oss-cn-hangzhou.aliyuncs.com/prefix/file",
        ),
        (
            "r2",
            "https://account.r2.cloudflarestorage.com",
            "auto",
            "https://account.r2.cloudflarestorage.com/demo/prefix/file",
        ),
    ],
)
def test_cloud_storage_configuration(provider, endpoint, region, expected_url):
    settings = Settings(
        storage_backend=provider,
        s3_endpoint_url=endpoint,
        s3_bucket="demo",
        s3_region="cn-hangzhou",
        s3_prefix="prefix",
        s3_force_path_style=True,
        s3_access_key_id="test",
        s3_secret_access_key="test",
    )
    backend = get_storage_backend(settings_override=settings)
    assert isinstance(backend, S3StorageBackend)
    assert backend.region == region
    assert backend._build_url("file")[0] == expected_url


async def test_quota_and_project_attachment_cleanup(client, tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "storage_local_dir", str(tmp_path))
    owner = await _register_with_invite(client, "project-owner@example.com")
    headers = _auth(owner["access_token"])
    project = (
        await client.post(
            "/api/v1/task-projects", json={"name": "Board", "key": "BOARD"}, headers=headers
        )
    ).json()
    task = (
        await client.post(
            "/api/v1/tasks", json={"project_id": project["id"], "title": "Plan"}, headers=headers
        )
    ).json()
    usage = (await client.get("/api/v1/auth/storage", headers=headers)).json()["used_bytes"]
    level = owner["user"]["level"]
    monkeypatch.setitem(
        storage_svc.USER_LEVEL_SPECS,
        level,
        replace(storage_svc.USER_LEVEL_SPECS[level], quota_bytes=usage + 4, quota_gb=1),
    )

    async def upload():
        return await client.post(
            "/api/v1/files/upload",
            data={"resource_type": "task", "resource_id": task["id"]},
            files={"file": ("test.txt", b"test")},
            headers=headers,
        )

    first = await upload()
    assert first.status_code == 201, first.text
    assert (await upload()).status_code == 413
    assert len([f for f in tmp_path.rglob("*") if f.is_file()]) == 1
    assert (
        await client.delete(f"/api/v1/task-projects/{project['id']}", headers=headers)
    ).status_code == 204
    assert (await client.get(first.json()["signed_url"])).status_code == 200
    assert (
        await client.delete(f"/api/v1/trash/task_project/{project['id']}", headers=headers)
    ).status_code == 204
    assert (await client.get(first.json()["signed_url"])).status_code == 404
    assert not any(f.is_file() for f in tmp_path.rglob("*"))


def test_inline_images_only_include_rendered_markdown():
    from app.core.note_images import inline_image_ids

    content = """---
cover: "![meta](/api/v1/files/meta/content)"
---
![pic][photo]

[photo]: /api/v1/files/body/content "Title"

[download](/api/v1/files/attachment/content)
`![sample](/api/v1/files/code/content)`
```md
![sample](/api/v1/files/fenced/content)
```
"""
    assert inline_image_ids(content) == {"body"}


@pytest.mark.asyncio
async def test_note_images_are_separate_from_attachments(client, tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "storage_local_dir", str(tmp_path))
    owner = await _register_with_invite(client, "inline@example.com")
    headers = _auth(owner["access_token"])
    note = await client.post("/api/v1/notes", json={"title": "Pictures"}, headers=headers)
    note_id = note.json()["id"]
    path = f"/api/v1/notes/{note_id}"
    share = await client.put(f"{path}/share", json={"is_enabled": True}, headers=headers)
    token = share.json()["share_token"]
    public = f"/api/v1/public/shares/{token}"
    params = {"resource_type": "note", "resource_id": note_id}

    async def upload(name: str, editor: bool):
        res = await client.post(
            "/api/v1/files/upload",
            data={**params, "from_editor": str(editor)},
            files={"file": (name, PNG_1X1, "image/png")},
            headers=headers,
        )
        assert res.status_code == 201, res.text
        return res.json()

    picture = await upload("inline.png", True)
    attached = await upload("attached.png", False)
    assert picture["placement"] == "unlinked"
    assert attached["placement"] == "attachment"
    before = (await client.get(public)).json()
    assert before["inline_images"] == []
    assert [item["id"] for item in before["attachments"]] == [attached["id"]]
    preview = f"{picture['content_url']}?share_token={token}"
    assert (await client.get(preview)).status_code == 403

    markdown = f"![inline]({picture['content_url']})"
    saved = await client.patch(path, json={"content": markdown}, headers=headers)
    assert saved.status_code == 200, saved.text
    files = (await client.get("/api/v1/files", params=params, headers=headers)).json()
    assert files["total"] == files["summary"]["total_files"] == 1
    assert [item["id"] for item in files["items"]] == [attached["id"]]
    assert [item["placement"] for item in files["inline_images"]] == ["inline"]
    visible = (await client.get(public)).json()
    assert [item["id"] for item in visible["attachments"]] == [attached["id"]]
    assert [item["id"] for item in visible["inline_images"]] == [picture["id"]]
    assert (await client.get(visible["inline_images"][0]["url"])).content == PNG_1X1

    # Replace the image by inserting the attached image. Neither is an attachment now.
    replacement = f"![second]({attached['content_url']})"
    saved = await client.patch(path, json={"content": replacement}, headers=headers)
    assert saved.status_code == 200
    after = (await client.get(public)).json()
    assert after["attachments"] == []
    assert [item["id"] for item in after["inline_images"]] == [attached["id"]]
    assert (await client.get(preview)).status_code == 403
    files = (await client.get("/api/v1/files", params=params, headers=headers)).json()
    assert files["total"] == 0
    manager = (await client.get("/api/v1/files", headers=headers)).json()
    assert {item["id"]: item["placement"] for item in manager["items"]} == {
        picture["id"]: "unlinked",
        attached["id"]: "inline",
    }
    usage = (await client.get("/api/v1/auth/storage", headers=headers)).json()
    assert usage["breakdown"]["files_bytes"] == len(PNG_1X1) * 2
