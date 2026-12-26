"""Durable queue embedded in documents. One leased, bounded unit per call."""

import asyncio
import hashlib
import json

from . import db, files, vectors
from .chunking import split
from .core import Problem, log, now, uid
from .extract import extract


async def update(d: dict, **changes):
    changes["updated_at"] = now()
    sql = ",".join(k + "=?" for k in changes)
    await db.one(
        f"UPDATE documents SET {sql} WHERE id=? AND lease=? RETURNING id",
        *changes.values(),
        d["id"],
        d["lease"],
    )
    d.update(changes)


async def finish(
    d: dict, status: str, operation: str, error: str | None = None, delay: int = 0
):
    await update(
        d,
        status=status,
        operation=operation,
        lease=None,
        lease_until=now() + delay,
        error_message=error,
    )


async def ingest(
    session: str, filename: str, mime: str, kind: str, data: bytes
) -> dict:
    """Process the only copy in this request. Only completed chunks can enter the queue."""
    digest = hashlib.sha256(data).hexdigest()
    t = now()
    doc_id = uid()
    # The original schema requires a unique storage_key. Reuse the document ID
    # as a logical identifier so existing Turso databases need no data rewrite.
    _, created = await db.batch(
        (
            "DELETE FROM documents WHERE session_id=? AND operation='extract' AND lease_until<=?",
            (session, t),
        ),
        (
            """INSERT OR IGNORE INTO documents
        (id,session_id,filename,file_type,file_size,mime,storage_key,content_hash,status,created_at,updated_at,operation,lease,lease_until)
        SELECT ?,?,?,?,?,?,?,?,'validating',?,?,'extract',?,?
        WHERE (SELECT count(*) FROM documents WHERE session_id=?) < 50 RETURNING *""",
            (
                doc_id,
                session,
                filename,
                kind,
                len(data),
                mime,
                doc_id,
                digest,
                t,
                t,
                uid(),
                t + 330000,
                session,
            ),
        ),
    )
    if not created:
        existing = await db.rows(
            "SELECT id FROM documents WHERE session_id=? AND content_hash=?",
            session,
            digest,
        )
        if existing:
            raise Problem(
                "Duplicate file. Select the existing document in your library.", 409
            )
        raise Problem("Library full. Remove a document before uploading more.", 409)
    d = created[0]
    try:
        async with asyncio.timeout(235):
            await files.scan(data)
            try:
                await asyncio.to_thread(files.inspect, data, kind)
            except Problem:
                raise
            except Exception:
                raise Problem("File integrity check failed.") from None
            await update(d, status="extracting")
            parts = await extract(data, kind)
            del data
            await update(d, status="chunking")
            chunks = await asyncio.to_thread(split, parts, d)
            for offset in range(0, len(chunks), 16):
                await db.batch(
                    *[
                        (
                            "INSERT INTO chunks VALUES(?,?,?)",
                            (
                                doc_id,
                                c["chunk_index"],
                                json.dumps(c, ensure_ascii=False),
                            ),
                        )
                        for c in chunks[offset : offset + 16]
                    ]
                )
            await update(
                d,
                target_count=len(chunks),
                status="embedding",
                operation="index",
                lease=None,
                lease_until=0,
            )
            return d
    except (Exception, asyncio.CancelledError) as exc:
        # A lost acknowledgement of the final UPDATE must not erase a queued job.
        try:
            await db.rows(
                "DELETE FROM documents WHERE id=? AND operation='extract' AND lease=?",
                doc_id,
                d["lease"],
            )
        except Problem:
            log.warning("extraction_cleanup=deferred")
        if isinstance(exc, TimeoutError):
            raise Problem(
                "Extraction timed out. Split the document and upload it again.", 408
            ) from None
        raise


async def index_batch(d: dict):
    start = d["chunk_count"]
    payloads = await db.rows(
        "SELECT payload FROM chunks WHERE document_id=? AND idx>=? AND idx<? ORDER BY idx LIMIT 12",
        d["id"],
        start,
        d["target_count"],
    )
    chunks = [json.loads(r["payload"]) for r in payloads]
    if not chunks:
        raise Problem("Missing ingestion checkpoint. Retry processing.")
    await update(d, status="embedding")
    await vectors.host()
    embeddings = await vectors.embed([c["text"] for c in chunks])
    # Persist the intent before the network write. A timeout may still mean a committed batch.
    await db.rows("INSERT OR IGNORE INTO vector_writes VALUES(?)", d["id"])
    await update(d, status="indexing")
    await vectors.upsert(d["session_id"], chunks, embeddings)
    count = start + len(chunks)
    done = count == d["target_count"]
    # If acknowledgement is lost, the same IDs can safely be written again.
    await update(
        d,
        chunk_count=count,
        status="completed" if done else "embedding",
        operation="idle" if done else "index",
        lease=None,
        lease_until=0,
        error_message=None,
    )


async def work(session: str | None = None) -> bool:
    t = now()
    jobs = await db.rows(
        """UPDATE documents SET lease=?,lease_until=? WHERE id=(
      SELECT id FROM documents WHERE (? IS NULL OR session_id=?) AND lease_until<=?
      AND (operation IN ('extract','prepare','index','delete','cleanup') OR (operation='pending' AND created_at<?))
      ORDER BY updated_at LIMIT 1) RETURNING *""",
        uid(),
        t + 330000,
        session,
        session,
        t,
        t - 3600000,
    )
    if not jobs:
        return False
    d = jobs[0]
    op = d["operation"]
    try:
        async with asyncio.timeout(245):
            if op in ("delete", "pending", "cleanup", "extract", "prepare"):
                await vectors.remove(d)
                if op == "cleanup":
                    await update(d, chunk_count=0)
                    await finish(d, "failed", "idle", d["error_message"])
                else:
                    await db.rows(
                        "DELETE FROM documents WHERE id=? AND lease=?",
                        d["id"],
                        d["lease"],
                    )
            else:
                await index_batch(d)
    except Exception as exc:
        log.warning("job=%s failure=%s", op, type(exc).__name__)
        error = (
            exc.message
            if isinstance(exc, Problem)
            else "Processing interrupted. Retry from your library."
        )
        if op in ("delete", "pending", "extract", "prepare"):
            await finish(d, "failed", "delete", "Deletion pending. " + error, 60000)
        elif op in ("index", "cleanup"):
            if op == "index":
                # Reassert ownership before compensating. A lost DB response may
                # mean completion already committed and cleared the lease.
                await update(
                    d, operation="cleanup", status="failed", error_message=error
                )
                try:
                    await vectors.remove(d)
                    await update(d, chunk_count=0)
                    await finish(d, "failed", "idle", error)
                    return True
                except Problem:
                    log.warning("index_cleanup=deferred")
            await finish(d, "failed", "cleanup", error, 60000)
        else:
            await finish(d, "failed", "idle", error)
    return True


async def drain(limit: int = 20):
    for _ in range(limit):
        if not await work():
            break


if __name__ == "__main__":
    asyncio.run(drain())
