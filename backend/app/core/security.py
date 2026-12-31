from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings
from app.core.database import utcnow

JWT_ALGORITHM = "HS256"

VALID_MCP_SCOPES = (
    "notes:read",
    "notes:write",
    "wiki:read",
    "wiki:write",
    "todos:read",
    "todos:write",
    "tasks:read",
    "tasks:write",
    "knowledge:read",
    "knowledge:write",
    "memories:read",
    "memories:write",
    "friends:read",
    "friends:write",
    "account:read",
    "account:write",
)


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_token(user_id: str, token_type: str, expires_delta: timedelta) -> str:
    settings = get_settings()
    now = utcnow()
    payload = {
        "sub": user_id,
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
    }
    return jwt.encode(payload, settings.app_secret_key, algorithm=JWT_ALGORITHM)


def create_access_token(user_id: str) -> str:
    settings = get_settings()
    return create_token(
        user_id,
        token_type="access",
        expires_delta=timedelta(minutes=settings.jwt_access_token_expire_minutes),
    )


def create_refresh_token(user_id: str) -> str:
    settings = get_settings()
    return create_token(
        user_id,
        token_type="refresh",
        expires_delta=timedelta(days=settings.jwt_refresh_token_expire_days),
    )


def decode_token(token: str, expected_type: str = "access") -> str | None:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.app_secret_key, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None
    if payload.get("type") != expected_type:
        return None
    sub = payload.get("sub")
    return str(sub) if sub else None


def create_upload_ticket(key_id: str, resource_type: str, resource_id: str, ttl: timedelta) -> str:
    """Lets the holder upload to one record on behalf of an MCP key, without exposing the key."""
    payload = {
        "type": "file_upload",
        "key_id": key_id,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "exp": int((datetime.now(timezone.utc) + ttl).timestamp()),
    }
    return jwt.encode(payload, get_settings().app_secret_key, algorithm=JWT_ALGORITHM)


def decode_upload_ticket(ticket: str) -> dict[str, str] | None:
    try:
        payload = jwt.decode(ticket, get_settings().app_secret_key, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None
    return payload if payload.get("type") == "file_upload" else None


def _get_fernet() -> Fernet:
    settings = get_settings()
    digest = hashlib.sha256(settings.app_secret_key.encode("utf-8")).digest()
    fernet_key = base64.urlsafe_b64encode(digest)
    return Fernet(fernet_key)


def encrypt_secret(plaintext: str) -> str:
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str | None:
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return None


def generate_mcp_api_key() -> tuple[str, str, str]:
    raw_key = f"mm_live_{secrets.token_urlsafe(32)}"
    key_prefix = raw_key[:16]
    key_hash = hash_mcp_api_key(raw_key)
    return raw_key, key_prefix, key_hash


def hash_mcp_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
