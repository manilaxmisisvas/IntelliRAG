"""Validation for in-memory document extraction."""

import io
import re
import zipfile

from .config import cfg
from .core import Problem, external, http

MIMES = {
    "pdf": "application/pdf",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xls": "application/vnd.ms-excel",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "ppt": "application/vnd.ms-powerpoint",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "csv": "text/csv application/vnd.ms-excel text/plain",
    "tsv": "text/tab-separated-values text/plain",
    "txt": "text/plain",
    "md": "text/markdown text/x-markdown text/plain",
    "markdown": "text/markdown text/plain",
    "json": "application/json text/json text/plain",
    "xml": "application/xml text/xml text/plain",
    "html": "text/html",
    "rtf": "text/rtf application/rtf",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "tiff": "image/tiff",
    "tif": "image/tiff",
}
OFFICE = {
    "docx": "word/document.xml",
    "xlsx": "xl/workbook.xml",
    "pptx": "ppt/presentation.xml",
}
OLE = bytes.fromhex("d0cf11e0a1b11ae1")
SIG = {
    "pdf": (b"%PDF-",),
    "doc": (OLE,),
    "ppt": (OLE,),
    "xls": (OLE,),
    "rtf": (b"{\\rtf",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "tiff": (b"II*\0", b"MM\0*"),
    "tif": (b"II*\0", b"MM\0*"),
}


def validate(name: str, mime: str, size: int) -> str:
    kind = name.lower().rpartition(".")[2]
    if (
        not 1 <= len(name) <= 180
        or "." not in name
        or kind not in MIMES
        or re.search(r'[\\/:*?"<>|\x00-\x1f\u202a-\u202e]', name)
    ):
        raise Problem("Unsupported file extension or unsafe filename.")
    if mime not in [*MIMES[kind].split(), "application/octet-stream"]:
        raise Problem("The file type does not match its extension.")
    if not 0 < size <= cfg.upload_limit_mb * 1048576:
        raise Problem(f"Choose a nonempty file up to {cfg.upload_limit_mb} MB.")
    return kind


def decode_text(data: bytes) -> str:
    try:
        text = data.decode(
            "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        )
    except UnicodeError:
        raise Problem("Expected valid UTF-8 or UTF-16 text.") from None
    if re.search(r"[\x00-\x08\x0e-\x1f]", text):
        raise Problem("Binary data in a text file.")
    return text


def inspect(data: bytes, kind: str) -> None:
    if kind in OFFICE:
        if data.startswith(OLE):
            raise Problem("Encrypted Office documents are unsupported.")
        if not data.startswith(b"PK\x03\x04"):
            raise Problem("Invalid Office archive.")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if (
                len(z.namelist()) > 2000
                or sum(x.file_size for x in z.infolist()) > 48 * 1048576
            ):
                raise Problem("Archive exceeds safe extraction limits.")
            if any(
                x.flag_bits & 1 or "vbaproject.bin" in x.filename.lower()
                for x in z.infolist()
            ):
                raise Problem("Encrypted files or Office macros are unsupported.")
            if OFFICE[kind] not in z.namelist() or z.testzip():
                raise Problem("Invalid Office document.")
    elif kind in SIG:
        if not data.startswith(SIG[kind]) or (
            kind == "pdf" and b"%%EOF" not in data[-2048:]
        ):
            raise Problem("File signature or integrity check failed.")
    else:
        text = decode_text(data)
        if kind == "html" and not re.search(r"<[a-z]+[\s>]", text, re.IGNORECASE):
            raise Problem("Expected HTML markup.")


async def scan(data: bytes):
    if cfg.scan_url:

        async def check():
            response = await http.post(
                cfg.scan_url,
                content=data,
                headers={"Content-Type": "application/octet-stream"},
            )
            response.raise_for_status()
            if response.json().get("clean") is not True:
                raise Problem("File rejected by malware scanner.")

        await external("Scanner", check)
