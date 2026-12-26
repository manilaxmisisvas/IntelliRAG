import hmac
import json
from typing import Annotated
from urllib.parse import unquote

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from . import chat, db, files, jobs
from . import schemas as s
from .config import cfg
from .core import Problem, log, now, uid
from .security import sensitive, session

app = FastAPI(
    title="IntelliRAG",
    version="1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)
origins = cfg.allowed_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["X-Session-ID", "Content-Type", "X-File-Name"],
)
api = APIRouter(prefix="/api/v1")
Session = Annotated[str, Depends(session)]


@app.middleware("http")
async def limits(request: Request, call_next):
    size = request.headers.get("content-length", "0")
    upload = request.method == "POST" and request.url.path == "/api/v1/documents/upload"
    limit = cfg.upload_limit_mb * 1048576 if upload else 65536
    if len(size) > 12 or not size.isascii() or not size.isdigit() or int(size) > limit:
        return JSONResponse({"message": "Request too large."}, 413)
    origin = request.headers.get("origin")
    if (
        request.method in ("POST", "PATCH", "DELETE")
        and origin is not None
        and origin not in origins
    ):
        return JSONResponse({"message": "Origin is not allowed."}, 403)
    if request.headers.get("transfer-encoding") and request.method in ("POST", "PATCH"):
        return JSONResponse(
            {"message": "A fixed length JSON request is required."}, 411
        )
    response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store, no-transform"
    return response


@app.exception_handler(Problem)
async def problem(request, exc):
    return JSONResponse(
        {"message": exc.message, "status": exc.status, "retry_after": exc.retry},
        exc.status,
    )


@app.exception_handler(RequestValidationError)
async def validation(request, exc):
    return JSONResponse(
        {"message": "Invalid request. Check the fields and length."}, 422
    )


@app.exception_handler(Exception)
async def unknown(request, exc):
    log.error("request_failure=%s", type(exc).__name__)
    return JSONResponse(
        {"message": "The service could not complete this request."}, 500
    )


@api.get("/health")
async def health():
    return {"status": "ok"}


@api.get("/system/status")
async def status():
    return {
        "services": cfg.services(),
        "model": cfg.gemini_model,
        "rerank_provider": cfg.rerank_provider,
        "rerank_model": cfg.rerank_model,
        "extensions": list(files.MIMES),
        "max_mb": cfg.upload_limit_mb,
    }


@api.get("/settings", response_model=s.Preferences)
async def settings(sid: Session):
    prefs = await db.rows("SELECT theme FROM user_preferences WHERE session_id=?", sid)
    return prefs[0] if prefs else {"theme": "system"}


@api.patch("/settings", response_model=s.Preferences)
async def set_settings(body: s.Preferences, sid: Session):
    return await db.one(
        """INSERT INTO user_preferences VALUES(?,?,?,?) ON CONFLICT(session_id)
      DO UPDATE SET theme=excluded.theme,updated_at=excluded.updated_at RETURNING theme""",
        sid,
        body.theme,
        now(),
        now(),
    )


@api.post("/conversations", response_model=s.Conversation, status_code=201)
async def create_chat(sid: Session, body: s.Title | None = None):
    if body:
        sensitive(body.title)
    return await db.one(
        "INSERT INTO conversations VALUES(?,?,?,0,?,?) RETURNING *",
        uid(),
        sid,
        body.title if body else "New chat",
        now(),
        now(),
    )


@api.get("/conversations", response_model=list[s.Conversation])
async def chats(
    sid: Session, q: str = Query("", max_length=200), offset: int = Query(0, ge=0)
):
    return await db.rows(
        """SELECT * FROM conversations c WHERE session_id=? AND
       (?='' OR instr(lower(title),lower(?)) OR EXISTS(
        SELECT 1 FROM messages m WHERE m.conversation_id=c.id AND instr(lower(m.content),lower(?))))
        ORDER BY is_pinned DESC,updated_at DESC,id LIMIT 30 OFFSET ?""",
        sid,
        q,
        q,
        q,
        offset,
    )


@api.get("/conversations/{cid}", response_model=s.Conversation)
async def get_chat(cid: s.Id, sid: Session):
    return await db.one(
        "SELECT * FROM conversations WHERE id=? AND session_id=?", cid, sid
    )


@api.patch("/conversations/{cid}", response_model=s.Conversation)
async def rename(cid: s.Id, body: s.Title, sid: Session):
    return await db.one(
        "UPDATE conversations SET title=? WHERE id=? AND session_id=? RETURNING *",
        body.title,
        cid,
        sid,
    )


@api.post("/conversations/{cid}/pin", response_model=s.Conversation)
async def pin(cid: s.Id, body: s.Pin, sid: Session):
    return await db.one(
        "UPDATE conversations SET is_pinned=? WHERE id=? AND session_id=? RETURNING *",
        body.is_pinned,
        cid,
        sid,
    )


@api.delete("/conversations/{cid}")
async def delete_chat(cid: s.Id, sid: Session):
    return await db.one(
        "DELETE FROM conversations WHERE id=? AND session_id=? RETURNING id", cid, sid
    )


@api.get("/conversations/{cid}/messages", response_model=list[s.Message])
async def messages(cid: s.Id, sid: Session):
    await get_chat(cid, sid)
    rows, sources = await db.batch(
        (
            """SELECT m.*,f.rating FROM messages m LEFT JOIN feedback f ON m.id=f.message_id
          WHERE m.conversation_id=? ORDER BY m.created_at,m.rowid""",
            (cid,),
        ),
        (
            """SELECT s.* FROM message_sources s JOIN messages m ON m.id=s.message_id
          WHERE m.conversation_id=? ORDER BY position""",
            (cid,),
        ),
    )
    grouped = {}
    for item in sources:
        grouped.setdefault(item["message_id"], []).append(item)
    for row in rows:
        row["sources"] = grouped.get(row["id"], [])
        row["scope"] = json.loads(row["scope"])
    return rows


@api.post("/messages/{mid}/feedback", response_model=s.Rating)
async def feedback(mid: s.Id, body: s.Rating, sid: Session):
    return await db.one(
        """INSERT INTO feedback SELECT ?,m.id,?,?,? FROM messages m
       JOIN conversations c ON c.id=m.conversation_id WHERE m.id=? AND c.session_id=? AND
       m.role='assistant' AND m.status='completed' ON CONFLICT(message_id) DO UPDATE SET
       rating=excluded.rating,updated_at=excluded.updated_at RETURNING rating""",
        uid(),
        body.rating,
        now(),
        now(),
        mid,
        sid,
    )


@api.post("/chat/stream")
async def stream(request: Request, body: s.Prompt, sid: Session):
    ids, history = await chat.prepare(sid, body)
    return StreamingResponse(
        chat.stream(request, body, sid, ids, history),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache, no-transform"},
    )


@api.post(
    "/documents/upload",
    response_model=s.Document,
    status_code=202,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {
                    "schema": {"type": "string", "format": "binary"}
                }
            },
        }
    },
)
async def upload(
    request: Request, sid: Session, x_file_name: Annotated[str, Header(max_length=2200)]
):
    try:
        name = unquote(x_file_name, errors="strict").strip()
    except UnicodeError:
        raise Problem("Invalid filename encoding.") from None
    mime = (
        request.headers.get("content-type", "application/octet-stream")
        .split(";", 1)[0]
        .strip()
        .lower()
    )
    size = int(request.headers.get("content-length", 0))
    kind = files.validate(name, mime, size)
    # Read the raw stream instead of using multipart, which may spool files to disk.
    data = bytearray()
    async for part in request.stream():
        if len(data) + len(part) > size:
            raise Problem("Upload exceeds the declared length.", 413)
        data.extend(part)
    if len(data) != size:
        raise Problem("Incomplete upload. Please select the file again.")
    return await jobs.ingest(sid, name, mime, kind, bytes(data))


@api.get("/documents", response_model=list[s.Document])
async def documents(sid: Session):
    return await db.rows(
        "SELECT * FROM documents WHERE session_id=? AND operation!='pending' ORDER BY created_at DESC",
        sid,
    )


@api.get("/documents/{did}", response_model=s.Document)
async def document(did: s.Id, sid: Session):
    return await db.one("SELECT * FROM documents WHERE id=? AND session_id=?", did, sid)


@api.delete("/documents/{did}", status_code=202)
async def delete_doc(did: s.Id, sid: Session):
    await document(did, sid)
    result = await db.rows(
        """UPDATE documents SET operation='delete',status='deleting',error_message=NULL,lease=NULL,lease_until=0
        WHERE id=? AND session_id=? AND (lease IS NULL OR lease_until<?) RETURNING id""",
        did,
        sid,
        now(),
    )
    if not result:
        raise Problem(
            "Processing is active. Retry deletion once this step finishes.", 409
        )
    return result[0]


@api.post("/documents/{did}/retry", response_model=s.Document)
async def retry(did: s.Id, sid: Session):
    doc = await document(did, sid)
    if doc["status"] != "failed":
        raise Problem("Only failed documents can be retried.", 409)
    op = doc["operation"]
    if op == "cleanup":
        raise Problem("Vector cleanup is pending. Try again shortly.", 409)
    if op == "idle":
        if not doc["target_count"]:
            raise Problem(
                "No extracted text is available. Delete this entry and upload the file again.",
                409,
            )
        op = "index"
    return await db.one(
        """UPDATE documents SET lease_until=0,operation=?,error_message=NULL,status=?
        WHERE id=? AND session_id=? AND status='failed' AND lease IS NULL RETURNING *""",
        op,
        "deleting" if op == "delete" else "uploaded",
        did,
        sid,
    )


@api.post("/jobs/next")
async def next_job(sid: Session):
    return {"worked": await jobs.work(sid)}


@api.get("/jobs/cron")
async def cron(request: Request):
    if not cfg.cron_secret or not hmac.compare_digest(
        request.headers.get("authorization", ""), "Bearer " + cfg.cron_secret
    ):
        raise Problem("Unauthorized.", 401)
    await db.rows("DELETE FROM limits WHERE window<?", now() // 60000 - 1440)
    return {"worked": await jobs.work()}


app.include_router(api)
