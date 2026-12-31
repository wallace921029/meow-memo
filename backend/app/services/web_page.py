"""Downloads the page behind a link that a user wants to keep."""

from __future__ import annotations

import asyncio
import codecs
from email.message import Message
from pathlib import Path, PurePosixPath

import httpx

from app.core.outbound import FakeAddressError, PrivateAddressError, pin_public_address
from app.services.document_text import DOCUMENT_EXTENSIONS, DocumentError

MAX_URL_LENGTH = 2048
MAX_BYTES = 30 * 1024 * 1024
MAX_REDIRECTS = 5
# One slow site must not hold up the documents behind it for long.
TIME_LIMIT_SECONDS = 40
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; DocumentImporter/1.0)",
    "Accept": "text/html,application/xhtml+xml,application/pdf;q=0.9,text/plain;q=0.8,*/*;q=0.5",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
}
_EXTENSIONS = {
    "text/html": ".html",
    "application/xhtml+xml": ".html",
    "application/pdf": ".pdf",
    "text/markdown": ".md",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
}
PASTE_INSTEAD = "可以复制正文，用「新建文档」保存"


def normalize_url(value: str) -> str:
    """The address without its fragment. Raises ValueError if it is not a web address."""
    value = value.strip()
    if "://" not in value:
        value = f"https://{value}"
    try:
        url = httpx.URL(value).copy_with(fragment=None)
        # Also raises for hosts that cannot be encoded.
        host = url.raw_host.decode("ascii")
    except (httpx.InvalidURL, UnicodeError, ValueError) as exc:
        raise ValueError("网址格式不正确") from exc
    if url.scheme not in ("http", "https") or "." not in host.strip(".") or url.userinfo:
        raise ValueError("请填写完整的网址，例如 https://example.com/article")
    if len(str(url)) > MAX_URL_LENGTH:
        raise ValueError("网址过长")
    return str(url)


def _extension(url: httpx.URL, content_type: str) -> str:
    kind = content_type.partition(";")[0].strip().lower()
    if known := _EXTENSIONS.get(kind):
        return known
    # Servers often send files as text/plain or application/octet-stream.
    suffix = PurePosixPath(url.path).suffix.lower()
    if suffix in DOCUMENT_EXTENSIONS:
        return suffix
    if kind == "text/plain":
        return ".txt"
    if not kind:
        return ".html"
    raise DocumentError(f"这个网址不是网页或文档（{kind[:60]}），无法导入")


def _charset(content_type: str) -> str | None:
    header = Message()
    header["content-type"] = content_type
    try:
        return codecs.lookup(header.get_content_charset() or "").name
    except LookupError:
        return None


def _explain_status(code: int) -> str:
    if code in (401, 403, 451):
        return f"网站拒绝访问（{code}），可能需要登录或禁止自动访问。{PASTE_INSTEAD}"
    if code in (404, 410):
        return f"网页不存在（{code}），请检查网址"
    if code == 429:
        return "网站提示访问过于频繁（429），请稍后重试"
    return f"网站返回错误（{code}），请稍后重试"


async def _download(url: str, target: Path, *, max_bytes: int | None = None) -> str:
    limit = max_bytes if max_bytes is not None else MAX_BYTES
    current = httpx.URL(url)
    # Connect directly: a proxy from the environment would get the checked IP, not the name.
    async with httpx.AsyncClient(timeout=15, trust_env=False, headers=HEADERS) as client:
        for _ in range(MAX_REDIRECTS + 1):
            if current.scheme not in ("http", "https") or not current.host:
                raise DocumentError("网页跳转到了无法打开的地址")
            # Every hop is checked, or a public page could redirect into the internal network.
            pinned, request = await pin_public_address(str(current))
            async with client.stream("GET", pinned, **request) as response:
                if response.has_redirect_location:
                    current = current.join(response.headers["location"])
                    continue
                if response.status_code != 200:
                    raise DocumentError(_explain_status(response.status_code))
                content_type = response.headers.get("content-type", "")
                extension = _extension(current, content_type)
                size = 0
                with target.open("wb") as out:
                    async for part in response.aiter_bytes():
                        size += len(part)
                        if size > limit:
                            limit_mb = max(1, limit // 1024 // 1024)
                            limit_label = (
                                f"{limit_mb // 1024} GB"
                                if limit_mb >= 1024 and limit_mb % 1024 == 0
                                else (f"{limit_mb / 1024:.1f} GB" if limit_mb >= 1024 else f"{limit_mb} MB")
                            )
                            raise DocumentError(f"内容过大（超过当前等级单文件上限 {limit_label}）")
                        out.write(part)
            charset = _charset(content_type)
            if extension not in (".pdf", ".docx") and charset not in (None, "utf-8"):
                # Only the header knows this encoding. The mark tells the parser it is settled.
                text = target.read_bytes().decode(charset, errors="replace")
                target.write_text(text, encoding="utf-8-sig")
            return extension
    raise DocumentError("网页跳转次数过多，无法打开")


async def download_page(url: str, target: Path, *, max_bytes: int | None = None) -> str:
    """Save what is at `url` and return the extension that says how to read it."""
    try:
        async with asyncio.timeout(TIME_LIMIT_SECONDS):
            return await _download(url, target, max_bytes=max_bytes)
    except FakeAddressError as exc:
        raise DocumentError(
            "服务器的 DNS 返回了代理软件的虚拟地址（198.18.x.x）。"
            "如果是你自己的开发机，可设置 TRUST_FAKE_IP_DNS=true 后重启"
        ) from exc
    except PrivateAddressError as exc:
        raise DocumentError("不能导入服务器内网的地址") from exc
    except (TimeoutError, httpx.TimeoutException) as exc:
        raise DocumentError("网站响应超时，请稍后重试") from exc
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as exc:
        raise DocumentError("服务器无法连接这个网站，请检查网址或稍后重试") from exc
