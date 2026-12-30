from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import tempfile
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

from app.core.config import Settings, get_settings

CHUNK_SIZE = 64 * 1024  # 64 KiB


class StorageObjectNotFoundError(FileNotFoundError):
    """Raised when an object does not exist in the underlying file storage."""


class StorageBackend(ABC):
    name: str

    @abstractmethod
    async def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None: ...

    @abstractmethod
    async def put_file(
        self, key: str, source_path: Path, content_type: str = "application/octet-stream"
    ) -> None: ...

    @abstractmethod
    async def open_stream(self, key: str) -> AsyncIterator[bytes]: ...

    @abstractmethod
    async def get_bytes(self, key: str) -> bytes: ...

    @abstractmethod
    async def delete(self, key: str) -> None: ...


class LocalStorageBackend(StorageBackend):
    name = "local"

    def __init__(self, root_dir: Path | str) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_path(self, key: str) -> Path:
        clean_key = key.lstrip("/").replace("\\", "/")
        if not clean_key or ".." in clean_key.split("/"):
            raise ValueError("Invalid storage key")
        target = (self.root_dir / clean_key).resolve()
        try:
            target.relative_to(self.root_dir)
        except ValueError as exc:
            raise ValueError("Storage path traversal blocked") from exc
        return target

    async def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        target = self._resolve_path(key)

        def _write() -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(prefix=".upload-", dir=str(target.parent))
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                os.replace(tmp_name, target)
            except Exception:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
                raise

        await asyncio.to_thread(_write)

    async def put_file(
        self, key: str, source_path: Path, content_type: str = "application/octet-stream"
    ) -> None:
        target = self._resolve_path(key)

        def _move_or_copy() -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.replace(source_path, target)
            except OSError:
                # Cross-filesystem fallback
                fd, tmp_name = tempfile.mkstemp(prefix=".upload-", dir=str(target.parent))
                try:
                    with open(source_path, "rb") as src, os.fdopen(fd, "wb") as dst:
                        while True:
                            chunk = src.read(CHUNK_SIZE)
                            if not chunk:
                                break
                            dst.write(chunk)
                    os.replace(tmp_name, target)
                except Exception:
                    if os.path.exists(tmp_name):
                        os.unlink(tmp_name)
                    raise
                finally:
                    if source_path.exists():
                        source_path.unlink(missing_ok=True)

        await asyncio.to_thread(_move_or_copy)

    async def open_stream(self, key: str) -> AsyncIterator[bytes]:
        target = self._resolve_path(key)
        if not target.is_file():
            raise StorageObjectNotFoundError(key)

        async def _iterator() -> AsyncIterator[bytes]:
            with await asyncio.to_thread(target.open, "rb") as f:
                while True:
                    chunk = await asyncio.to_thread(f.read, CHUNK_SIZE)
                    if not chunk:
                        break
                    yield chunk

        return _iterator()

    async def get_bytes(self, key: str) -> bytes:
        target = self._resolve_path(key)
        if not target.is_file():
            raise StorageObjectNotFoundError(key)
        return await asyncio.to_thread(target.read_bytes)

    async def delete(self, key: str) -> None:
        target = self._resolve_path(key)

        def _unlink() -> None:
            target.unlink(missing_ok=True)

        await asyncio.to_thread(_unlink)


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _sigv4_signing_key(secret_key: str, date_stamp: str, region: str, service: str = "s3") -> bytes:
    k_date = _hmac_sha256(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, service)
    return _hmac_sha256(k_service, "aws4_request")


class S3StorageBackend(StorageBackend):
    """Async S3-compatible object storage backend (AWS S3 / MinIO / Aliyun OSS / Cloudflare R2)."""

    name = "s3"

    def __init__(
        self,
        *,
        bucket: str,
        access_key_id: str,
        secret_access_key: str,
        region: str = "us-east-1",
        endpoint_url: str | None = None,
        prefix: str = "meow-memo",
        force_path_style: bool = True,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not bucket.strip() or not access_key_id.strip() or not secret_access_key.strip():
            raise ValueError(
                "S3 storage requires S3_BUCKET, S3_ACCESS_KEY_ID, and S3_SECRET_ACCESS_KEY"
            )
        self.bucket = bucket.strip()
        self.access_key_id = access_key_id.strip()
        self.secret_access_key = secret_access_key.strip()
        self.region = (region or "us-east-1").strip()
        self.endpoint_url = (
            endpoint_url.strip().rstrip("/")
            if endpoint_url and endpoint_url.strip()
            else f"https://s3.{self.region}.amazonaws.com"
        )
        endpoint = urlsplit(self.endpoint_url)
        if (
            endpoint.scheme not in {"http", "https"}
            or not endpoint.hostname
            or endpoint.username
            or endpoint.password
            or endpoint.query
            or endpoint.fragment
        ):
            raise ValueError(
                "S3_ENDPOINT_URL must be an HTTP(S) endpoint without credentials or query"
            )
        self.prefix = (prefix or "").strip().strip("/")
        self.force_path_style = force_path_style
        self._transport = transport

    def _full_key(self, key: str) -> str:
        clean = key.lstrip("/").replace("\\", "/")
        if not clean or ".." in clean.split("/"):
            raise ValueError("Invalid storage key")
        return f"{self.prefix}/{clean}" if self.prefix else clean

    def _build_url(self, key: str) -> tuple[str, str, str]:
        object_key = self._full_key(key)
        encoded_key = quote(object_key, safe="/-_.~")
        parsed = urlsplit(self.endpoint_url)
        scheme = parsed.scheme or "https"
        netloc = parsed.netloc
        base_path = parsed.path.rstrip("/")

        if self.force_path_style:
            canonical_uri = f"{base_path}/{quote(self.bucket, safe='-_.~')}/{encoded_key}"
            host = netloc
        else:
            canonical_uri = f"{base_path}/{encoded_key}"
            host = f"{self.bucket}.{netloc}"

        url = f"{scheme}://{host}{canonical_uri}"
        return url, host, canonical_uri

    def _sign_headers(
        self,
        method: str,
        host: str,
        canonical_uri: str,
        payload_hash: str,
        content_type: str | None = None,
    ) -> dict[str, str]:
        now = datetime.now(UTC)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")

        headers: dict[str, str] = {
            "host": host,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        if content_type:
            headers["content-type"] = content_type

        sorted_keys = sorted(headers.keys())
        canonical_headers = "".join(f"{k}:{headers[k]}\n" for k in sorted_keys)
        signed_headers = ";".join(sorted_keys)
        canonical_request = (
            f"{method.upper()}\n{canonical_uri}\n\n{canonical_headers}\n{signed_headers}\n{payload_hash}"
        )

        credential_scope = f"{date_stamp}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )
        signing_key = _sigv4_signing_key(self.secret_access_key, date_stamp, self.region)
        signature = hmac.new(
            signing_key, string_to_sign.encode("utf-8"), hashlib.sha256
        ).hexdigest()

        out_headers = {
            "x-amz-date": amz_date,
            "x-amz-content-sha256": payload_hash,
            "Authorization": (
                f"AWS4-HMAC-SHA256 Credential={self.access_key_id}/{credential_scope}, "
                f"SignedHeaders={signed_headers}, Signature={signature}"
            ),
        }
        if content_type:
            out_headers["Content-Type"] = content_type
        return out_headers

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=120.0, transport=self._transport)

    async def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        url, host, canonical_uri = self._build_url(key)
        payload_hash = hashlib.sha256(data).hexdigest()
        headers = self._sign_headers("PUT", host, canonical_uri, payload_hash, content_type)
        async with self._client() as client:
            resp = await client.put(url, content=data, headers=headers)
            resp.raise_for_status()

    async def put_file(
        self, key: str, source_path: Path, content_type: str = "application/octet-stream"
    ) -> None:
        # Compute SHA-256 on disk without loading huge files twice, then stream upload
        def _sha256_file() -> tuple[str, int]:
            h = hashlib.sha256()
            size = 0
            with open(source_path, "rb") as f:
                while True:
                    chunk = f.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    h.update(chunk)
                    size += len(chunk)
            return h.hexdigest(), size

        payload_hash, file_size = await asyncio.to_thread(_sha256_file)
        url, host, canonical_uri = self._build_url(key)
        headers = self._sign_headers("PUT", host, canonical_uri, payload_hash, content_type)
        headers["Content-Length"] = str(file_size)

        async def _body_iter() -> AsyncIterator[bytes]:
            with await asyncio.to_thread(source_path.open, "rb") as f:
                while True:
                    chunk = await asyncio.to_thread(f.read, CHUNK_SIZE)
                    if not chunk:
                        break
                    yield chunk

        try:
            async with self._client() as client:
                resp = await client.put(url, content=_body_iter(), headers=headers)
                resp.raise_for_status()
        finally:
            source_path.unlink(missing_ok=True)

    async def open_stream(self, key: str) -> AsyncIterator[bytes]:
        url, host, canonical_uri = self._build_url(key)
        empty_hash = hashlib.sha256(b"").hexdigest()
        headers = self._sign_headers("GET", host, canonical_uri, empty_hash)

        client = self._client()
        req = client.build_request("GET", url, headers=headers)
        try:
            resp = await client.send(req, stream=True)
        except BaseException:
            await client.aclose()
            raise
        if resp.status_code == 404:
            await resp.aclose()
            await client.aclose()
            raise StorageObjectNotFoundError(key)
        try:
            resp.raise_for_status()
        except Exception:
            await resp.aclose()
            await client.aclose()
            raise

        async def _iterator() -> AsyncIterator[bytes]:
            try:
                async for chunk in resp.aiter_bytes(CHUNK_SIZE):
                    yield chunk
            finally:
                await resp.aclose()
                await client.aclose()

        return _iterator()

    async def get_bytes(self, key: str) -> bytes:
        stream = await self.open_stream(key)
        chunks: list[bytes] = []
        async for chunk in stream:
            chunks.append(chunk)
        return b"".join(chunks)

    async def delete(self, key: str) -> None:
        url, host, canonical_uri = self._build_url(key)
        empty_hash = hashlib.sha256(b"").hexdigest()
        headers = self._sign_headers("DELETE", host, canonical_uri, empty_hash)
        async with self._client() as client:
            resp = await client.delete(url, headers=headers)
            if resp.status_code not in (200, 204, 404):
                resp.raise_for_status()


def get_storage_backend(
    backend_override: str | None = None,
    settings_override: Settings | None = None,
) -> StorageBackend:
    settings = settings_override or get_settings()
    kind = (backend_override or settings.normalized_storage_backend).strip().lower()
    if kind == "s3":
        provider = settings.storage_backend
        if provider in {"oss", "r2"} and not (settings.s3_endpoint_url or "").strip():
            raise ValueError("S3_ENDPOINT_URL is required for OSS and R2")
        return S3StorageBackend(
            bucket=settings.s3_bucket or "",
            access_key_id=settings.s3_access_key_id or "",
            secret_access_key=settings.s3_secret_access_key or "",
            region="auto" if provider == "r2" else settings.s3_region,
            endpoint_url=settings.s3_endpoint_url,
            prefix=settings.s3_prefix,
            force_path_style=provider != "oss" and settings.s3_force_path_style,
        )
    if kind != "local":
        raise ValueError(f"Unknown file storage backend: {kind}")
    return LocalStorageBackend(settings.ensure_upload_dir())
