"""Pinecone Vectors API: one dot-product index, two independent rankings."""

import asyncio
import math
import time

from . import db
from .config import cfg
from .core import Problem, external, http

API = "https://api.pinecone.io"
SPARSE = "pinecone-sparse-english-v0"
host_cache = ("", 0.0)


async def pine(path: str, body: dict | None = None, base: str = API) -> dict:
    if not cfg.pinecone_api_key:
        raise Problem("Pinecone is not configured.", 503)

    async def call():
        r = await http.request(
            "GET" if body is None else "POST",
            base + path,
            json=body,
            headers={
                "Api-Key": cfg.pinecone_api_key,
                "X-Pinecone-Api-Version": "2026-04",
            },
        )
        r.raise_for_status()
        return r.json()

    # Rerank quotas and outages must never trip the vector search circuit.
    if path == "/rerank":
        return await external("Pinecone reranking", call, retries=0)
    return await external("Pinecone", call)


async def create():
    return await pine(
        "/indexes",
        {
            "name": cfg.pinecone_index_name,
            "dimension": cfg.embedding_dimension,
            "metric": "dotproduct",
            "vector_type": "dense",
            "spec": {
                "serverless": {
                    "cloud": cfg.pinecone_cloud,
                    "region": cfg.pinecone_region,
                }
            },
        },
    )


async def host() -> str:
    global host_cache
    if time.monotonic() < host_cache[1]:
        return host_cache[0]
    desc = await pine("/indexes/" + cfg.pinecone_index_name)
    if desc["dimension"] != cfg.embedding_dimension or desc["metric"] != "dotproduct":
        raise Problem("Pinecone dimension or metric mismatch. Check the index.", 409)
    if not desc["status"]["ready"]:
        raise Problem("Pinecone index is not ready.", 503)
    name = "active"
    # An index switch would strand previously uploaded vectors during deletion.
    spec = f"{desc['host']}:{cfg.embedding_model}:{cfg.embedding_dimension}:{SPARSE}"
    _, rows = await db.batch(
        ("INSERT OR IGNORE INTO index_config VALUES(?,?)", (name, spec)),
        ("SELECT spec FROM index_config WHERE name=?", (name,)),
    )
    if rows[0]["spec"] != spec:
        raise Problem(
            "The embedding configuration changed. Reindex before continuing.", 409
        )
    host_cache = ("https://" + desc["host"], time.monotonic() + 120)
    return host_cache[0]


def normalize(v: list[float]) -> list[float]:
    norm = math.hypot(*v)
    if len(v) != cfg.embedding_dimension or not math.isfinite(norm) or not norm:
        raise Problem("Invalid Google embedding dimension or values.", 502)
    return [x / norm for x in v]


async def dense(texts: list[str], query: bool) -> list[list[float]]:
    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    from .gemini import embedding_keys, keys

    async def generate(key):
        model = GoogleGenerativeAIEmbeddings(
            model=cfg.embedding_model,
            google_api_key=key,
            vertexai=False,
            output_dimensionality=cfg.embedding_dimension,
        )
        if query:
            return [await model.aembed_query(texts[0])]
        return await model.aembed_documents(texts, batch_size=16)

    manager = embedding_keys if cfg.google_embedding_api_key else keys
    result = await manager.invoke(generate)
    if len(result) != len(texts):
        raise Problem("Incomplete dense embedding batch.", 502)
    return [normalize(v) for v in result]


async def sparse(texts: list[str], query: bool) -> list[dict]:
    result = await pine(
        "/embed",
        {
            "model": SPARSE,
            "parameters": {
                "input_type": "query" if query else "passage",
                "truncate": "NONE",
                "max_tokens_per_sequence": 2048,
            },
            "inputs": [{"text": s} for s in texts],
        },
    )
    vectors = []
    for row in result["data"]:
        indices, values = row["sparse_indices"], row["sparse_values"]
        if not indices or len(indices) != len(values):
            raise Problem("No sparse terms for this text.", 422)
        vectors.append(dict(indices=indices, values=values))
    if len(vectors) != len(texts):
        raise Problem("Incomplete sparse embedding batch.", 502)
    return vectors


async def embed(
    texts: list[str], query: bool = False
) -> list[tuple[list[float], dict]]:
    if not texts or not all(t.strip() for t in texts):
        raise Problem("Nothing to embed.")
    unique = list(dict.fromkeys(texts))
    a, b = await asyncio.gather(dense(unique, query), sparse(unique, query))
    lookup = dict(zip(unique, zip(a, b, strict=True), strict=True))
    return [lookup[t] for t in texts]


async def upsert(namespace: str, chunks: list[dict], embeddings: list):
    rows = [
        {
            "id": chunk["chunk_id"],
            "values": dense_v,
            "sparseValues": sparse_v,
            "metadata": {
                **chunk,
                "model": cfg.embedding_model,
                "dimension": cfg.embedding_dimension,
                "sparse_model": SPARSE,
            },
        }
        for chunk, (dense_v, sparse_v) in zip(chunks, embeddings, strict=True)
    ]
    result = await pine(
        "/vectors/upsert", {"namespace": namespace, "vectors": rows}, await host()
    )
    if result.get("upsertedCount") != len(rows):
        raise Problem("Incomplete Pinecone write.", 502)


async def remove(doc: dict):
    if doc["target_count"] and await db.rows(
        "SELECT 1 FROM vector_writes WHERE document_id=?", doc["id"]
    ):
        await pine(
            "/vectors/delete",
            {
                "namespace": doc["session_id"],
                "ids": [f"{doc['id']}:{i}" for i in range(doc["target_count"])],
            },
            await host(),
        )


async def search(namespace: str, ids: list[str], query: str) -> tuple[list, list]:
    endpoint = await host()
    [(dense_query, sparse_query)] = await embed([query], True)
    params = {
        "namespace": namespace,
        "filter": {
            "document_id": {"$in": ids},
            "model": {"$eq": cfg.embedding_model},
            "dimension": {"$eq": cfg.embedding_dimension},
            "sparse_model": {"$eq": SPARSE},
        },
        "includeMetadata": True,
    }
    dense_hits, sparse_hits = await asyncio.gather(
        pine(
            "/query",
            {**params, "vector": dense_query, "topK": cfg.dense_top_k},
            endpoint,
        ),
        pine(
            "/query",
            {
                **params,
                "vector": [0.0] * cfg.embedding_dimension,
                "sparseVector": sparse_query,
                "topK": cfg.sparse_top_k,
            },
            endpoint,
        ),
    )

    def scoped(result):
        return [
            m
            for m in result["matches"]
            if m["metadata"]["document_id"] in ids
            and m["id"] == m["metadata"]["chunk_id"]
        ]

    return scoped(dense_hits), scoped(sparse_hits)


if __name__ == "__main__":
    asyncio.run(create())
