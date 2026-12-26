import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend import db, gemini
from backend.config import cfg
from backend.main import app

A = {"x-session-id": "a" * 64}
B = {"x-session-id": "b" * 64}
BASE = "/api/v1"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setattr(cfg, "app_env", "test")
    monkeypatch.setattr(cfg, "local_db", str(tmp_path / "test.sqlite"))
    monkeypatch.setattr(cfg, "turso_database_url", "")
    monkeypatch.setattr(db, "ready", False)
    monkeypatch.setattr(gemini, "keys", gemini.GeminiKeyManager())
    with TestClient(app, headers=A) as c:
        yield c


def test_ownership(client):
    path = BASE + "/conversations"
    c = client.post(path, json={"title": "Session A"}).json()
    item = path + "/" + c["id"]
    assert client.get(path, headers=B).json() == []
    assert client.post(item + "/pin", json={"is_pinned": True}).json()["is_pinned"]
    assert client.patch(item, json={"title": "Edited"}).json()["title"] == "Edited"
    assert client.get(path + "?q=edited").json()[0]["id"] == c["id"]
    assert client.get(item + "/messages", headers=B).status_code == 404
    assert client.delete(item, headers=B).status_code == 404
    body = dict(conversation_id=c["id"], question="How does this work?", mode="general")
    assert client.post(BASE + "/chat/stream", json=body, headers=B).status_code == 404
    result = client.post(BASE + "/chat/stream", json=body)
    assert "event: error" in result.text and "event: done" not in result.text
    msgs = client.get(item + "/messages").json()
    assert len(msgs) == 1 and msgs[0]["role"] == "user"
    assert client.get(path + "?q=does").json()[0]["id"] == c["id"]
    body.update(mode="documents", document_ids=["e" * 32])
    assert client.post(BASE + "/chat/stream", json=body).status_code == 409
    with sqlite3.connect(cfg.local_db) as conn:
        conn.execute(
            "INSERT INTO messages VALUES(?,?, 'assistant','A','completed',1,1,'[]','general')",
            ("c" * 32, c["id"]),
        )
    feedback = BASE + "/messages/" + "c" * 32 + "/feedback"
    assert client.post(feedback, headers=B, json={"rating": 1}).status_code == 404
    for rating in (1, -1):
        assert client.post(feedback, json={"rating": rating}).json() == {
            "rating": rating
        }
    assert client.delete(item).status_code == 200
    with sqlite3.connect(cfg.local_db) as conn:
        assert conn.execute("SELECT count(*) FROM feedback").fetchone() == (0,)


def test_limits(client, monkeypatch):
    monkeypatch.setattr(cfg, "requests_per_minute", 1)
    path = BASE + "/settings"
    assert client.patch(path, json={"theme": "dark"}).status_code == 200
    assert client.get(path).json()["theme"] == "dark"
    assert client.get(path, headers=B).json()["theme"] == "system"
    assert client.patch(path, json={"theme": "dark"}).status_code == 429
    assert client.get(BASE + "/jobs/cron").status_code == 401
    assert client.post(BASE + "/jobs/next", headers=B).json() == {"worked": False}


def test_direct_upload_and_cleanup(client, monkeypatch):
    monkeypatch.setattr(cfg, "scan_url", "")
    payload = b"# Notes\n\nAurora research.\n\n" + b"Observatory study. " * 4400
    headers = {"content-type": "text/markdown", "X-File-Name": "Study%20notes.md"}
    res = client.post(BASE + "/documents/upload", content=payload, headers=headers)
    assert res.status_code == 202, res.text
    doc = res.json()
    did = doc["id"]
    path = BASE + "/documents/" + did
    assert doc["filename"] == "Study notes.md" and doc["status"] == "embedding"
    with sqlite3.connect(cfg.local_db) as conn:
        rows = conn.execute(
            "SELECT payload FROM chunks WHERE document_id=? ORDER BY idx", (did,)
        ).fetchall()
        assert len(rows) > 1 and "Aurora research" in rows[0][0]
        assert "source_storage_key" not in rows[0][0]
        assert conn.execute(
            "SELECT count(*) FROM documents WHERE storage_key=id"
        ).fetchone() == (1,)
    assert client.get(path, headers=B).status_code == 404
    assert client.delete(path, headers=B).status_code == 404
    assert (
        client.post(
            BASE + "/documents/upload", content=payload, headers=headers
        ).status_code
        == 409
    )
    assert len(client.get(BASE + "/documents").json()) == 1
    assert client.delete(path).status_code == 202
    assert client.post(BASE + "/jobs/next").json()["worked"]
    assert client.get(path).status_code == 404
    with sqlite3.connect(cfg.local_db) as conn:
        assert conn.execute("SELECT count(*) FROM chunks").fetchone() == (0,)


def test_bad_upload_has_no_checkpoint(client, monkeypatch):
    monkeypatch.setattr(cfg, "scan_url", "")
    path = BASE + "/documents/upload"
    headers = {"content-type": "application/pdf", "X-File-Name": "broken.pdf"}
    for data in (b"broken", b"", b"%PDF-1.7\ninvalid\n%%EOF"):
        assert client.post(path, headers=headers, content=data).status_code == 400
    assert client.get(BASE + "/documents").json() == []
    monkeypatch.setenv("VERCEL", "1")
    assert client.get(BASE + "/system/status").json()["max_mb"] <= 4
    assert (
        client.post(path, headers=headers, content=b"x" * (4 * 1048576 + 1)).status_code
        == 413
    )


def test_reclaim_failed_batch(client, monkeypatch):
    import hashlib

    from backend import vectors

    monkeypatch.setattr(cfg, "pinecone_api_key", "")
    monkeypatch.setattr(vectors, "host_cache", ("", 0))
    client.get(BASE + "/documents")
    did = "d" * 32
    owner = hashlib.sha256(A["x-session-id"].encode()).hexdigest()
    with sqlite3.connect(cfg.local_db) as conn:
        conn.execute(
            """INSERT INTO documents (id,session_id,filename,file_type,file_size,mime,storage_key,status,created_at,updated_at,target_count,lease,lease_until,operation)
            VALUES (?,?,'notes.txt','txt',5,'text/plain','original','embedding',0,0,1,'expired',1,'index')""",
            (did, owner),
        )
        conn.execute("INSERT INTO chunks VALUES(?,0,?)", (did, '{"text":"notes"}'))
    assert not client.post(BASE + "/jobs/next", headers=B).json()["worked"]
    assert client.post(BASE + "/jobs/next").json()["worked"]
    doc = client.get(BASE + "/documents/" + did).json()
    assert doc["status"] == "failed" and doc["chunk_count"] == 0
    assert "Pinecone" in doc["error_message"]
    assert (
        client.post(BASE + "/documents/" + did + "/retry").json()["status"]
        == "uploaded"
    )


def test_transaction_rollback(client):
    client.get(BASE + "/settings")
    with pytest.raises(sqlite3.IntegrityError):
        db.local(
            [
                ("INSERT INTO user_preferences VALUES('x','dark',1,1)", ()),
                ("INSERT INTO user_preferences VALUES('x','light',1,1)", ()),
            ]
        )
    assert db.local([("SELECT * FROM user_preferences", ())]) == [[]]


def test_no_production_fallback(client, monkeypatch):
    monkeypatch.setattr(cfg, "app_env", "production")
    response = client.get(BASE + "/settings")
    assert response.status_code == 503 and "Turso" in response.json()["message"]
