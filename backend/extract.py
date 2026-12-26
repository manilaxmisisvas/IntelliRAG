"""Bounded, in-memory extraction. PDFium requires serialized calls."""

import asyncio
import base64
import csv
import io
import json
import re
import threading
from collections.abc import Iterable

from .chunking import Part
from .config import cfg
from .core import Problem, external, http, log
from .files import decode_text

pdf_lock = threading.Lock()


def table(rows: Iterable, heading: str = "", page: int = 0) -> Part:
    lines = []
    for i, row in enumerate(rows):
        if i >= 20000 or len(row) > 512:
            raise Problem("Table exceeds row or column limits.")
        cells = [
            re.sub(r"\s+", " ", str(x)).strip() if x is not None else "" for x in row
        ]
        if any(cells):
            lines.append(" | ".join(cells))
    return Part(
        "\n".join(lines[1:] or lines), heading, page, lines[0] if len(lines) > 1 else ""
    )


def sections(lines: Iterable[tuple[int, str]], page: int = 0) -> list[Part]:
    result = []
    stack = {}
    body = []

    def flush():
        if body:
            result.append(Part("\n".join(body), " / ".join(stack.values()), page))

    for level, text in lines:
        if level:
            flush()
            stack = {i: t for i, t in stack.items() if i < level}
            stack[level] = text
            body = []
        body.append(text)
    flush()
    return result


def html(text: str) -> list[Part]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(text, "html.parser")
    for e in soup.select("nav,script,footer,style,aside,noscript,form,iframe,svg"):
        e.decompose()
    for node in soup.select("tr"):
        node.replace_with(
            " | ".join(x.get_text(" ", strip=True) for x in node.select("th,td")) + "\n"
        )
    for node in soup.select("h1,h2,h3,h4,h5,h6"):
        node.replace_with(
            "\n" + "#" * int(node.name[1]) + " " + node.get_text(" ", strip=True) + "\n"
        )
    return markdown(soup.get_text("\n", strip=True))


def markdown(s: str) -> list[Part]:
    def line(x):
        m = re.match(r"^(#{1,6})\s+(.+)", x)
        return (len(m[1]), m[2]) if m else (0, x)

    return sections(line(x) for x in s.splitlines())


def office(data: bytes, kind: str) -> list[Part]:
    src = io.BytesIO(data)
    parts = []
    if kind == "docx":
        import docx
        from docx.table import Table

        heading = ""
        body = []
        for item in docx.Document(src).iter_inner_content():
            if isinstance(item, Table):
                parts.extend(
                    [
                        Part("\n".join(body), heading),
                        table(([c.text for c in r.cells] for r in item.rows), heading),
                    ]
                )
                body = []
            else:
                if item.style and item.style.name.startswith(("Heading", "Title")):
                    parts.append(Part("\n".join(body), heading))
                    body = []
                    heading = item.text
                body.append(item.text)
        parts.append(Part("\n".join(body), heading))
    elif kind == "pptx":
        from pptx import Presentation

        slides = Presentation(src).slides
        if len(slides) > cfg.max_pages:
            raise Problem("Too many slides.")
        for i, slide in enumerate(slides, 1):
            title = slide.shapes.title
            name = f"Slide {i}" + (" · " + title.text if title is not None else "")
            parts.append(
                Part(
                    "\n".join(x.text for x in slide.shapes if x.has_text_frame), name, i
                )
            )
            for x in slide.shapes:
                if x.has_table:
                    parts.append(
                        table(
                            ([c.text for c in r.cells] for r in x.table.rows), name, i
                        )
                    )
    elif kind == "xlsx":
        import openpyxl

        book = openpyxl.load_workbook(
            src, read_only=True, data_only=True, keep_links=False
        )
        try:
            if len(book.worksheets) > cfg.max_pages:
                raise Problem("Too many sheets.")
            for ws in book.worksheets:
                if (ws.max_column or 0) > 512:
                    raise Problem("Too many columns.")
                parts.append(table(ws.values, ws.title))
        finally:
            book.close()
    else:
        import xlrd

        book = xlrd.open_workbook(file_contents=data, on_demand=True)
        try:
            if book.nsheets > cfg.max_pages:
                raise Problem("Too many sheets.")
            for s in book.sheets():
                parts.append(table((s.row_values(i) for i in range(s.nrows)), s.name))
        finally:
            book.release_resources()
    return parts


def parse(data: bytes, kind: str) -> list[Part]:
    if kind in ("docx", "pptx", "xlsx", "xls"):
        return office(data, kind)
    if kind == "rtf":
        from striprtf.striprtf import rtf_to_text

        return [Part(rtf_to_text(data.decode("latin1")))]
    s = decode_text(data)
    if kind in ("csv", "tsv"):
        return [
            table(
                csv.reader(
                    io.StringIO(s),
                    delimiter="," if kind == "csv" else "\t",
                    strict=True,
                )
            )
        ]
    if kind in ("md", "markdown"):
        return markdown(s)
    if kind == "html":
        return html(s)
    if kind == "json":
        return [Part(json.dumps(json.loads(s), ensure_ascii=False, indent=2))]
    if kind == "xml":
        from defusedxml.ElementTree import fromstring

        return [
            Part(
                "\n".join(
                    f"{e.tag} {e.attrib or ''} {(e.text or '').strip()}"
                    for e in fromstring(s).iter()
                )
            )
        ]
    from langchain_community.document_loaders.parsers.txt import TextParser
    from langchain_core.document_loaders import Blob

    return [
        Part(doc.page_content) for doc in TextParser().lazy_parse(Blob.from_data(s))
    ]


def jpeg(image) -> bytes:
    image.thumbnail((1800, 1800))
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=86)
    return out.getvalue()


def pages(data: bytes, kind: str) -> tuple[list[Part], list[tuple[int, bytes]]]:
    parts = []
    scans = []
    if kind == "pdf":
        import pypdfium2 as pdf

        with pdf_lock:
            try:
                book = pdf.PdfDocument(data)
            except pdf.PdfiumError:
                raise Problem(
                    "Cannot open PDF. Remove encryption or repair the file."
                ) from None
            try:
                if len(book) > cfg.max_pages:
                    raise Problem("PDF exceeds the page limit.")
                for i in range(len(book)):
                    page = book[i]
                    t = page.get_textpage()
                    content = t.get_text_bounded().strip()
                    t.close()
                    if content:
                        parts.extend(
                            sections(
                                (
                                    (
                                        1
                                        if len(x) < 90 and x.isupper() and len(x) > 3
                                        else 0,
                                        x,
                                    )
                                    for x in content.splitlines()
                                ),
                                i + 1,
                            )
                        )
                    else:
                        bitmap = page.render(
                            scale=min(2.5, 1800 / max(page.get_size()))
                        )
                        scans.append((i + 1, jpeg(bitmap.to_pil())))
                        bitmap.close()
                    page.close()
                    if len(scans) > 8:
                        raise Problem(
                            "Split scanned documents into sets of at most 8 scanned pages."
                        )
            finally:
                book.close()
    else:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as im:
            if getattr(im, "n_frames", 1) > 8:
                raise Problem("At most 8 image frames are supported.")
            for i in range(getattr(im, "n_frames", 1)):
                im.seek(i)
                if im.width * im.height > 16000000:
                    raise Problem("Image exceeds 16 megapixels.")
                scans.append((i + 1, jpeg(im)))
    return parts, scans


async def extract(data: bytes, kind: str) -> list[Part]:
    try:
        if kind in ("doc", "ppt"):
            if not cfg.tika_url:
                raise Problem(
                    "Set TIKA_URL for legacy Office files or export to DOCX/PPTX."
                )

            async def tika():
                from .files import MIMES

                r = await http.put(
                    cfg.tika_url.rstrip("/") + "/tika",
                    headers={
                        "Accept": "application/xhtml+xml",
                        "Content-Type": MIMES[kind],
                    },
                    content=data,
                )
                r.raise_for_status()
                return r.text

            markup = await external("Office conversion", tika)
            if kind == "ppt":
                from bs4 import BeautifulSoup

                slides = BeautifulSoup(markup, "html.parser").select("div.slide")
                if slides:
                    return [
                        Part(s.get_text("\n", strip=True), f"Slide {i}", i)
                        for i, s in enumerate(slides, 1)
                    ]
            return html(markup)
        if kind not in ("pdf", "jpeg", "jpg", "png", "tif", "tiff"):
            return await asyncio.to_thread(parse, data, kind)
        parts, scans = await asyncio.to_thread(pages, data, kind)
        if scans:
            from .gemini import ocr

            for i in range(0, len(scans), 2):
                group = scans[i : i + 2]
                results = await asyncio.gather(
                    *(ocr(base64.b64encode(b).decode()) for _, b in group)
                )
                parts.extend(
                    Part(text, "OCR", n)
                    for text, (n, _) in zip(results, group, strict=True)
                )
        return sorted(parts, key=lambda x: x.page)
    except Problem:
        raise
    except Exception as exc:
        log.warning("parse_error=%s", type(exc).__name__)
        raise Problem(
            "Cannot read file. Check its format, integrity and encryption."
        ) from None
