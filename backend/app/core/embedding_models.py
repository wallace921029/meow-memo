from __future__ import annotations

import uuid

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
# Bailian API keys belong to one region.
BAILIAN_BASE_URLS = (
    "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
)


def provider_of(base_url: str) -> str:
    if base_url == OPENROUTER_BASE_URL:
        return "openrouter"
    return "bailian" if base_url in BAILIAN_BASE_URLS else "custom"


def move_embedding_configs(conn: Connection) -> None:
    """Turn the former single config per account into an entry of `embedding_models`.

    Shared by Alembic and the startup migration for existing local databases. Configs without
    a key could not be used and are left behind. Existing vectors stay valid.
    """
    if "tenant_embedding_configs" not in inspect(conn).get_table_names():
        return
    rows = conn.execute(
        text(
            "SELECT tenant_id, base_url, api_key_encrypted, model, dimensions, is_enabled,"
            " last_indexed_at, updated_at FROM tenant_embedding_configs"
            " WHERE api_key_encrypted IS NOT NULL"
        )
    ).mappings()
    for row in rows.all():
        base_url = row["base_url"].rstrip("/")
        conn.execute(
            text(
                "INSERT INTO embedding_models (id, tenant_id, provider, base_url, api_key_encrypted,"
                " model, dimensions, is_active, last_indexed_at, created_at, updated_at)"
                " VALUES (:id, :tenant_id, :provider, :base_url, :api_key_encrypted,"
                " :model, :dimensions, :is_enabled, :last_indexed_at, :updated_at, :updated_at)"
            ),
            {**row, "id": str(uuid.uuid4()), "base_url": base_url, "provider": provider_of(base_url)},
        )
    conn.execute(text("DROP TABLE tenant_embedding_configs"))
