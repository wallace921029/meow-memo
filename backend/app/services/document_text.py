"""Reads an uploaded document and cuts its text into passages.

Runs as a program of its own (`python -m app.services.document_text`): documents come from
strangers, so a broken or hostile one must not block, bloat or crash the server. It therefore
imports nothing that needs the app's settings or secrets.
"""

from __future__ import annotations

import json
import os
import re
import sys
from bisect import bisect_right
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from app.services.chunking import split_markdown

DOCUMENT_EXTENSIONS = (".pdf", ".docx", ".md", ".markdown", ".txt")
MAX_CHARS = 3_000_000
TIME_LIMIT_SECONDS = 120
# For small servers. Ordinary documents need less than 100 MB.
MEMORY_LIMIT_BYTES = 512 * 1024**2

# Tab and newline are the only control characters worth keeping. PostgreSQL rejects NUL, and
# damaged PDFs yield halves of surrogate pairs that cannot be encoded.
_UNWANTED = re.compile("[\x00-\x08\x0b-\x1f\x7f\ufeff\ufffe\uffff\ud800-\udfff]")
_WIDE = re.compile(r"[\u2e80-\uffef]")
_ENDS_SENTENCE = re.compile(r"[。！？；.!?;:：][”’」』）)\"']*$")
_STARTS_ITEM = re.compile(r"\s*(?:[-*+•·▪◦●■]|\d{1,3}(?:\.\d{1,3})*[.)、．]|[（(]\d{1,3}[)）])\s*\S")


class DocumentError(Exception):
    """Why a document cannot be used, in words for its owner."""


@dataclass
class Passage:
    text: str
    start: int
    end: int
    # First page the passage is on, for documents with pages.
    page: int | None
    headings: str
    lead: str


@dataclass
class DocumentText:
    passages: list[Passage]
    char_count: int
    page_count: int | None = None
    # Where each page begins in the text, for documents with pages.
    page_starts: list[int] | None = None
    # Only web pages say what they are called.
    title: str | None = None


def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2028", "\n").replace("\x0c", "\n")
    return _UNWANTED.sub("", text)


def cut_text(text: str, page_starts: list[int] | None = None) -> DocumentText:
    """Cut the text of a whole document. `page_starts` holds where each page begins."""
    text = clean_text(text)
    if len(text) > MAX_CHARS:
        raise DocumentError(f"文字过多（超过 {MAX_CHARS // 10_000} 万字），请拆分后再添加")
    passages = []
    for chunk in split_markdown(text, MAX_CHARS):
        # Blank lines before a page break belong to the page before, so look at the first word.
        first = chunk.start + len(text[chunk.start : chunk.end]) - len(text[chunk.start : chunk.end].lstrip())
        passages.append(
            Passage(
                text=text[chunk.start : chunk.end],
                start=chunk.start,
                end=chunk.end,
                page=bisect_right(page_starts, first) if page_starts else None,
                headings=" > ".join(chunk.headings),
                lead=chunk.lead,
            )
        )
    if not passages:
        raise DocumentError("没有可提取的文字")
    return DocumentText(
        passages, len(text), len(page_starts) if page_starts else None, page_starts or None
    )


# --- Plain text and Markdown -------------------------------------------------


def decode_text(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("gb18030", errors="replace")


# --- PDF ---------------------------------------------------------------------


def _width(line: str) -> int:
    return len(line) + len(_WIDE.findall(line))


def _join(line: str, following: str) -> str:
    """Undo a line break that only exists because the page was full."""
    if line.endswith("-") and line[-2:-1].isalpha() and following[:1].islower():
        return line[:-1] + following
    if _WIDE.match(line[-1:]) or _WIDE.match(following[:1]):
        return line + following
    return f"{line} {following}"


def unwrap_lines(lines: list[str], headings: dict[str, int]) -> str:
    """Rebuild paragraphs from the lines of a page.

    A line continues in the next one when it fills the page and does not end a sentence.
    Without this, every line end would look like a good place to cut.
    """
    lines = [" ".join(line.split()) for line in lines]
    widths = sorted(_width(line) for line in lines if line)
    full = widths[int(len(widths) * 0.8)] * 0.8 if widths else 0
    paragraphs: list[str] = []
    open_line = False
    for line in lines:
        if not line:
            open_line = False
            continue
        if level := headings.get(line):
            paragraphs.append(f"{'#' * min(level, 6)} {line}")
            open_line = False
            continue
        if open_line and not _STARTS_ITEM.match(line):
            paragraphs[-1] = _join(paragraphs[-1], line)
        else:
            paragraphs.append(line)
        open_line = _width(line) >= full and not (
            _ENDS_SENTENCE.search(line) and _width(line) < full * 1.1
        )
    return "\n\n".join(paragraphs)


def _drop_running_lines(pages: list[list[str]]) -> None:
    """Remove headers, footers and page numbers: first or last lines repeated on most pages."""
    if len(pages) < 4:
        return

    def key(line: str) -> str:
        return re.sub(r"\d+", "#", "".join(line.split()))

    for edge in (0, -1):
        for _ in range(2):
            counts = Counter(key(page[edge]) for page in pages if page)
            repeated = {k for k, n in counts.items() if n >= len(pages) * 0.6}
            if not repeated:
                break
            for page in pages:
                if page and key(page[edge]) in repeated:
                    del page[edge]


def read_pdf(path: Path) -> DocumentText:
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    try:
        pdf = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as exc:
        if exc.err_code == raw.FPDF_ERR_PASSWORD:
            raise DocumentError("PDF 有密码保护，请去掉密码后再上传") from exc
        raise DocumentError("无法打开这个 PDF，文件可能已损坏") from exc

    outline: dict[int, list[tuple[str, int]]] = {}
    for mark in pdf.get_toc():
        dest = mark.get_dest()
        title = " ".join(clean_text(mark.get_title()).split())
        if dest is not None and title and dest.get_index() is not None:
            outline.setdefault(dest.get_index(), []).append((title, mark.level + 1))

    pages: list[list[str]] = []
    total = 0
    for index in range(len(pdf)):
        page = pdf.get_page(index)
        text_page = page.get_textpage()
        text = clean_text(text_page.get_text_bounded())
        text_page.close()
        page.close()
        total += len(text)
        if total > MAX_CHARS:
            raise DocumentError(f"文字过多（超过 {MAX_CHARS // 10_000} 万字），请拆分后再添加")
        lines = text.split("\n")
        while lines and not lines[0].strip():
            del lines[0]
        while lines and not lines[-1].strip():
            del lines[-1]
        pages.append(lines)
    _drop_running_lines(pages)

    text = ""
    starts = []
    for index, lines in enumerate(pages):
        body = unwrap_lines(lines, dict(outline.get(index, [])))
        # A sentence often runs on to the next page.
        runs_on = bool(text and body) and not (
            _ENDS_SENTENCE.search(text) or body.startswith("#") or _STARTS_ITEM.match(body)
        ) and not text.rpartition("\n")[2].startswith("#")
        if runs_on:
            joined = _join(text[-1:], body[:1])
            # Keep every earlier page start valid: only a hyphen may be taken back.
            text = text[:-1] + joined[:-1]
        elif text and body:
            text += "\n\n"
        starts.append(len(text))
        text += body
    if len("".join(text.split())) < 20:
        raise DocumentError("没有可提取的文字，可能是扫描件。请先用文字识别（OCR）软件转换")
    return cut_text(text, starts)


# --- Word --------------------------------------------------------------------


def read_docx(path: Path) -> DocumentText:
    import docx
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        document = docx.Document(str(path))
    except Exception as exc:
        raise DocumentError("无法打开这个 Word 文件，文件可能已损坏或有密码保护") from exc

    def heading_level(paragraph: Paragraph) -> int | None:
        properties = [paragraph._p.pPr]
        style = paragraph.style
        for _ in range(10):
            if style is None:
                break
            if style.name == "Title":
                return 1
            properties.append(style.element.pPr)
            style = style.base_style
        for item in properties:
            level = item.find(qn("w:outlineLvl")) if item is not None else None
            if level is not None:
                value = int(level.get(qn("w:val")))
                return value + 1 if value < 6 else None
        return None

    def item_depth(paragraph: Paragraph) -> int | None:
        properties = paragraph._p.pPr
        numbering = properties.numPr if properties is not None else None
        if numbering is not None:
            return numbering.ilvl.val if numbering.ilvl is not None else 0
        return 0 if paragraph.style is not None and paragraph.style.name.startswith("List") else None

    def table_lines(table: Table) -> list[str]:
        lines = []
        for row in table.rows:
            cells, last = [], None
            for cell in row.cells:
                # A merged cell is returned once per column it spans.
                if cell._tc is not last:
                    cells.append(" ".join(cell.text.split()).replace("|", "\\|"))
                last = cell._tc
            lines.append(f"| {' | '.join(cells)} |")
            if len(lines) == 1:
                lines.append("|" + " --- |" * len(cells))
        return lines

    blocks: list[str] = []
    in_list = False
    for block in document.iter_inner_content():
        if isinstance(block, Table):
            blocks.append("\n".join(table_lines(block)))
            in_list = False
            continue
        text = block.text.strip()
        if not text:
            continue
        depth = item_depth(block)
        if level := heading_level(block):
            blocks.append(f"{'#' * level} {' '.join(text.split())}")
        elif depth is not None:
            line = f"{'  ' * depth}- {' '.join(text.split())}"
            if in_list:
                blocks[-1] += f"\n{line}"
            else:
                blocks.append(line)
        else:
            blocks.append(text)
        in_list = depth is not None and not heading_level(block)
    return cut_text("\n\n".join(blocks))


# --- Web pages ---------------------------------------------------------------

# Less than this is a menu, a login form or a page that needs scripts.
MIN_PAGE_CHARS = 80
_META_CHARSET = re.compile(rb"<meta[^>]+charset=[\"']?\s*([\w-]+)", re.IGNORECASE)
_XML_DECLARATION = re.compile(r"^\s*<\?xml[^>]*>")
_BODY = re.compile(r"<body\b[^>]*>", re.IGNORECASE)
_DOCUMENT_TAG = re.compile(r"<!doctype[^>]*>|</?(?:html|head|body)\b[^>]*>", re.IGNORECASE)


def _decode_page(raw: bytes) -> str:
    if not raw.startswith(b"\xef\xbb\xbf") and (found := _META_CHARSET.search(raw[:4096])):
        name = found[1].decode("ascii").lower()
        try:
            # GB18030 contains the older encodings, which pages often go beyond.
            return raw.decode("gb18030" if name in ("gb2312", "gbk") else name)
        except (LookupError, UnicodeDecodeError):
            pass
    return decode_text(raw)


def read_web_page(path: Path) -> DocumentText:
    import trafilatura
    from lxml import html

    page = _XML_DECLARATION.sub("", _decode_page(path.read_bytes()))
    # Browsers ignore a stray </html>. The parser would drop everything after it.
    if body := _BODY.search(page):
        page = page[: body.end()] + _DOCUMENT_TAG.sub("", page[body.end() :])
    nothing = DocumentError(
        "网页没有可提取的正文，可能需要登录，或内容由脚本加载。可以复制正文，用「粘贴文本」添加"
    )
    if not page.strip():
        raise nothing
    try:
        tree = html.fromstring(page)
    except (ValueError, html.etree.ParserError) as exc:
        raise nothing from exc
    # A table that holds paragraphs is there for the layout. As a table, the article would
    # become a single cell.
    for table in list(tree.iter("table")):
        if table.xpath("(.//td|.//th)[count(.//p) > 1 or .//table or .//h1 or .//h2 or .//h3]"):
            parts = table.iter("thead", "tbody", "tfoot", "tr", "td", "th")
            own = [part for part in parts if next(part.iterancestors("table")) is table]
            for part in (table, *own):
                part.tag = "div"
    title = trafilatura.extract_metadata(tree, extensive=False).title
    text = trafilatura.extract(
        tree,
        output_format="markdown",
        include_formatting=True,
        include_tables=True,
        include_comments=False,
    ) or ""
    if len("".join(text.split())) < MIN_PAGE_CHARS:
        raise nothing
    content = cut_text(text)
    content.title = " ".join(clean_text(title or "").split())[:255] or None
    return content


def read_document(path: Path, extension: str) -> DocumentText:
    if extension == ".pdf":
        return read_pdf(path)
    if extension == ".docx":
        return read_docx(path)
    if extension == ".html":
        return read_web_page(path)
    return cut_text(decode_text(path.read_bytes()))


def main() -> None:
    source, extension, target = sys.argv[1:]
    if hasattr(os, "nice"):
        os.nice(10)  # Nobody waits for this: let everything else on the server go first.
    try:
        import resource
    except ImportError:  # Windows
        pass
    else:
        if sys.platform != "darwin":  # macOS refuses any limit on memory.
            resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT_BYTES, MEMORY_LIMIT_BYTES))
        resource.setrlimit(resource.RLIMIT_CPU, (TIME_LIMIT_SECONDS, TIME_LIMIT_SECONDS))
    try:
        result = asdict(read_document(Path(source), extension))
    except DocumentError as exc:
        result = {"error": str(exc)}
    except MemoryError:
        result = {"error": "文件过于复杂，内存不足，请拆分后再上传"}
    Path(target).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
