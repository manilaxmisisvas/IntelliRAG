"""Opt-in acceptance test against a real, configured IntelliRAG installation."""

import argparse
import json
import secrets
import time

import httpx


def run(origin: str):
    client = httpx.Client(
        base_url=origin.rstrip("/") + "/api/v1/",
        headers={"X-Session-ID": secrets.token_hex(32)},
        timeout=290,
    )
    docs = []
    cid = None

    def call(method, path, body=None):
        response = client.request(method, path, json=body)
        response.raise_for_status()
        return response.json()

    def upload():
        payload = b"# Aurora\n\nThe Aurora observatory houses precisely 37 telescopes in its main dome. The observatory is operated by a local astronomy club."
        headers = {"Content-Type": "text/markdown", "X-File-Name": "Aurora.md"}
        response = client.post("documents/upload", headers=headers, content=payload)
        if response.status_code != 202:
            raise RuntimeError(response.json().get("message", "Upload failed"))
        did = response.json()["id"]
        docs.append(did)
        duplicate = client.post("documents/upload", headers=headers, content=payload)
        assert (
            duplicate.status_code == 409 and "Duplicate" in duplicate.json()["message"]
        )
        for _ in range(8):
            call("POST", "jobs/next")
            doc = call("GET", "documents/" + did)
            print("Document", doc["status"], doc["chunk_count"])
            if doc["status"] in ("completed", "failed"):
                return doc
            time.sleep(2)
        raise TimeoutError("Processing deadline exceeded")

    try:
        services = call("GET", "system/status")["services"]
        missing = [
            k for k in ("gemini", "pinecone", "embeddings", "turso") if not services[k]
        ]
        if missing:
            raise RuntimeError(
                "Configure " + ", ".join(missing) + " before running the live test"
            )
        doc = upload()
        assert doc["status"] == "completed", doc.get("error_message")
        cid = call("POST", "conversations", {"title": "Live verification"})["id"]
        time.sleep(4)
        events = []
        start = time.monotonic()
        with client.stream(
            "POST",
            "chat/stream",
            json={
                "conversation_id": cid,
                "question": "How many telescopes does the Aurora observatory house in its main dome?",
                "document_ids": [doc["id"]],
            },
        ) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if line.startswith("event: "):
                    name = line[7:]
                elif line.startswith("data: "):
                    data = json.loads(line[6:])
                    print(
                        round(time.monotonic() - start, 2), name, data.get("stage", "")
                    )
                    if name == "error":
                        raise RuntimeError(data["message"])
                    if services["reranker"]:
                        assert data.get("stage") != "degraded"
                    events.append((name, data))
        assert events[-1][0] == "done"
        answer = call("GET", "conversations/" + cid + "/messages")[-1]
        assert answer["id"] == events[-1][1]["message_id"]
        assert (
            "37" in answer["content"]
            and answer["sources"][0]["document_id"] == doc["id"]
        )
        for rating in (1, -1):
            assert (
                call(
                    "POST", "messages/" + answer["id"] + "/feedback", {"rating": rating}
                )["rating"]
                == rating
            )
    finally:
        try:
            if cid:
                call("DELETE", "conversations/" + cid)
            for did in docs:
                call("DELETE", "documents/" + did)
            for _ in docs:
                call("POST", "jobs/next")
            if docs:
                assert not call("GET", "documents"), "Check the durable cleanup queue"
        finally:
            client.close()
    print("Live checks passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("origin")
    try:
        run(parser.parse_args().origin)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
