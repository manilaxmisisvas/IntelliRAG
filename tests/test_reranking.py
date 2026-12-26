import asyncio

import httpx
import pytest
from langchain_core.documents import Document

from backend import core, vectors
from backend.config import cfg
from backend.core import Problem
from backend.retrieval import HybridRetriever, apply_scores


def passages():
    return [
        Document(
            page_content="Paragraph " + str(i),
            metadata={
                "chunk_id": str(i),
                "page_number": i + 1,
                "dense": score,
                "sparse": 0,
                "rrf": 1 / (61 + i),
            },
        )
        for i, score in enumerate((0.7, 0.41, 0.62))
    ]


def test_score_mapping_keeps_citations(monkeypatch):
    monkeypatch.setattr(cfg, "min_rerank_score", 0.12)
    pool = passages()
    ranked = apply_scores(
        pool,
        {
            "data": [
                {"index": 1, "score": 0.9},
                {"index": 2, "score": 0.6},
                {"index": 0, "score": 0.06},
            ]
        },
    )
    assert [doc.metadata["page_number"] for doc in ranked] == [2, 3]
    assert ranked[0].metadata["relevance_score"] == 0.9
    assert ranked[0].page_content == pool[1].page_content
    assert "relevance_score" not in pool[1].metadata
    assert (
        apply_scores(pool, {"data": [{"index": i, "score": 0.01} for i in range(3)]})
        == []
    )


@pytest.mark.parametrize(
    "data",
    [
        [],
        [{"index": 0, "score": float("nan")}],
        [{"index": -1, "score": 0.5}],
        [{"index": 0, "score": 0.1}, {"index": 0, "score": 0.8}],
    ],
)
def test_bad_rankings_rejected(data):
    with pytest.raises(Problem):
        apply_scores(passages()[: max(1, len(data))], {"data": data})


def test_rerank_rate_limit_does_not_disable_search(monkeypatch):
    monkeypatch.setattr(cfg, "pinecone_api_key", "test")
    monkeypatch.setattr(cfg, "rerank_provider", "pinecone")
    monkeypatch.setattr(cfg, "fallback_dense_score", 0.55)
    monkeypatch.setattr(core, "circuits", {})
    calls = []

    def quota(request):
        calls.append(request.url.path)
        return httpx.Response(429)

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(quota)) as client:
            monkeypatch.setattr(vectors, "http", client)
            for _ in range(4):
                docs, degraded = await HybridRetriever("test", []).rank(
                    "find the passage", passages()
                )
                assert degraded and [d.metadata["chunk_id"] for d in docs] == ["0", "2"]
                assert "Pinecone" not in core.circuits

    asyncio.run(exercise())
    assert calls == ["/rerank"] * 3
