"""One atomic batch per HTTP round trip. Never replay ambiguous writes."""

import asyncio
import sqlite3
from pathlib import Path
from typing import Any

from .config import cfg
from .core import Problem, external, http

Row = dict[str, Any]
Statement = tuple[str, tuple]
ready = False
lock = asyncio.Lock()


def local(statements: list[Statement]) -> list[list[Row]]:
    conn = sqlite3.connect(cfg.local_db, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        with conn:
            conn.execute(
                "BEGIN IMMEDIATE"
                if any(
                    not q.lstrip().upper().startswith("SELECT") for q, _ in statements
                )
                else "BEGIN"
            )
            return [[dict(r) for r in conn.execute(q, args)] for q, args in statements]
    finally:
        conn.close()


def value(x: Any) -> dict:
    if x is None:
        return {"type": "null"}
    if isinstance(x, int):
        return {"type": "integer", "value": str(int(x))}
    return {"type": "float" if isinstance(x, float) else "text", "value": x}


def decode(x: dict) -> Any:
    if x["type"] == "integer":
        return int(x["value"])
    return x.get("value")


async def remote(statements: list[Statement]) -> list[list[Row]]:
    url = cfg.turso_database_url.replace("libsql://", "https://").rstrip("/")
    if not url.startswith("https://") or not cfg.turso_auth_token:
        raise Problem("Configure Turso URL and token.", 503)
    steps = []
    for i, (sql, args) in enumerate(
        [("PRAGMA foreign_keys=ON", ()), ("BEGIN", ()), *statements, ("COMMIT", ())]
    ):
        step = {
            "stmt": {"sql": sql, "args": [value(a) for a in args], "want_rows": True}
        }
        if i:
            step["condition"] = {"type": "ok", "step": i - 1}
        steps.append(step)
    steps.append(
        {
            "stmt": {"sql": "ROLLBACK"},
            "condition": {
                "type": "not",
                "cond": {"type": "ok", "step": len(steps) - 1},
            },
        }
    )
    resp = await http.post(
        url + "/v2/pipeline",
        headers={"Authorization": "Bearer " + cfg.turso_auth_token},
        json={
            "requests": [
                {"type": "batch", "batch": {"steps": steps}},
                {"type": "close"},
            ]
        },
    )
    resp.raise_for_status()
    result = resp.json()["results"][0]["response"]["result"]
    if any(result["step_errors"]):
        raise Problem("Database transaction failed.", 503)
    return [
        [
            {c["name"]: decode(v) for c, v in zip(item["cols"], row, strict=True)}
            for row in item["rows"]
        ]
        for item in result["step_results"][2:-2]
    ]


async def run(statements: list[Statement]) -> list[list[Row]]:
    if cfg.turso_database_url:
        return await remote(statements)
    if cfg.production:
        raise Problem("Turso is required in production.", 503)
    return await asyncio.to_thread(local, statements)


async def migrate() -> None:
    global ready
    async with lock:
        if ready:
            return
        for path in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
            queries = [(q, ()) for q in path.read_text().split(";") if q.strip()]
            await external("Database", lambda batch=queries: run(batch))
        ready = True


async def batch(*statements: Statement) -> list[list[Row]]:
    if not ready:
        await migrate()
    return await external("Database", lambda: run(list(statements)), 0)


async def rows(sql: str, *args) -> list[Row]:
    return (await batch((sql, args)))[0]


async def one(sql: str, *args) -> Row:
    result = await rows(sql, *args)
    if not result:
        raise Problem("Item not found or no longer available.", 404)
    return result[0]


if __name__ == "__main__":
    asyncio.run(migrate())
