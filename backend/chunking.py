import os
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .config import cfg
from .core import Problem


@lru_cache
def encoding():
    import tiktoken

    os.environ["TIKTOKEN_CACHE_DIR"] = str(Path(__file__).with_name("encoding"))
    return tiktoken.get_encoding("cl100k_base")


def tokens(s: str) -> int:
    return len(encoding().encode_ordinary(s))


@dataclass
class Part:
    text: str
    heading: str = ""
    page: int = 0
    header: str = ""


def clean(s: str) -> str:
    return re.sub(
        r"\n{3,}",
        "\n\n",
        unicodedata.normalize(
            "NFC", s.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "")
        ),
    ).strip()


def split(parts: Iterable[Part], doc: dict) -> list[dict]:
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    out = []
    for part in parts:
        text = clean(part.text)
        if not text:
            continue
        prefix = clean(part.header) + "\n" if part.header else ""
        limit = cfg.chunk_size - tokens(prefix) - 2
        if limit < 16:
            raise Problem("Table headers exceed the chunk size.")
        if prefix:
            blocks = []
            group = []
            for row in text.splitlines():
                if tokens(row) > limit:
                    raise Problem("A table row exceeds the configured chunk size.")
                if group and tokens("\n".join([*group, row])) > limit:
                    blocks.append("\n".join(group))
                    group = []
                group.append(row)
            if group:
                blocks.append("\n".join(group))
        else:
            blocks = RecursiveCharacterTextSplitter(
                chunk_size=limit,
                chunk_overlap=min(cfg.chunk_overlap, limit - 1),
                length_function=tokens,
                separators=["\n\n", "\n", ". ", " ", ""],
            ).split_text(text)
        for block in blocks:
            i = len(out)
            if i >= cfg.max_chunks:
                raise Problem(
                    f"Split the file into smaller documents. Limit: {cfg.max_chunks} chunks."
                )
            if tokens(prefix + block) > cfg.chunk_size:
                raise Problem("Chunk exceeds token limit.")
            out.append(
                dict(
                    document_id=doc["id"],
                    chunk_id=f"{doc['id']}:{i}",
                    filename=doc["filename"],
                    file_type=doc["file_type"],
                    page_number=part.page,
                    section_heading=clean(part.heading)[:180],
                    chunk_index=i,
                    content_hash=doc["content_hash"],
                    upload_timestamp=doc["created_at"],
                    text=prefix + block,
                )
            )
    if not out:
        raise Problem("No readable text was extracted.")
    return out
