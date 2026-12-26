import asyncio
import json
import math
import re

from langchain_core.documents import Document

from . import vectors
from .chunking import tokens
from .config import cfg
from .core import Problem, external, log


def rewrite(question: str, history: list[dict]) -> str:
    previous = [r["content"] for r in history if r["role"] == "user"]
    if previous and (
        len(question.split()) < 7
        or re.search(
            r"\b(it|they|those|this|that|other|above|them|these|former|latter|also)\b",
            question,
            re.IGNORECASE,
        )
    ):
        return f"Topic: {previous[-1][:550]}\nFollow-up: {question}"
    return question


def fuse(dense: list[dict], sparse: list[dict]) -> list[Document]:
    candidates = {}
    for branch, hits in (("dense", dense), ("sparse", sparse)):
        seen = set()
        for rank, hit in enumerate(hits, 1):
            key = hit["id"]
            if key in seen or (branch == "sparse" and hit["score"] <= 0):
                continue
            seen.add(key)
            if key not in candidates:
                meta = hit["metadata"].copy()
                candidates[key] = Document(
                    page_content=meta.pop("text"),
                    metadata={**meta, "rrf": 0, "dense": 0, "sparse": 0},
                )
            m = candidates[key].metadata
            m["rrf"] += 1 / (cfg.rrf_constant + rank)
            m[branch] = hit["score"]
    ranked = sorted(candidates.values(), key=lambda d: d.metadata["rrf"], reverse=True)
    return [
        d
        for d in ranked
        if d.metadata["dense"] >= cfg.min_dense_score
        or d.metadata["sparse"] >= cfg.min_sparse_score
    ][: cfg.fusion_k]


async def pinecone_rerank(query: str, candidates: list[Document]) -> list[Document]:
    response = await vectors.pine(
        "/rerank",
        {
            "model": cfg.rerank_model,
            "query": query,
            "documents": [{"text": d.page_content} for d in candidates],
            "top_n": len(candidates),
            "return_documents": False,
            "parameters": {"truncate": "END"},
        },
    )
    return apply_scores(candidates, response)


def apply_scores(candidates: list[Document], response: dict) -> list[Document]:
    """Map provider indices back to full original passages and their citation metadata."""
    data = response.get("data") if isinstance(response, dict) else None
    if not isinstance(data, list) or len(data) != len(candidates):
        raise Problem("Incomplete Pinecone reranking result.", 502)
    scores: dict[int, float] = {}
    for row in data:
        if not isinstance(row, dict):
            raise Problem("Invalid Pinecone reranking result.", 502)
        index, score = row.get("index"), row.get("score")
        if (
            type(index) is not int
            or not 0 <= index < len(candidates)
            or index in scores
            or type(score) not in (int, float)
            or not math.isfinite(score)
            or not 0 <= score <= 1
        ):
            raise Problem("Invalid Pinecone reranking score or index.", 502)
        scores[index] = score
    ranked = []
    for i in sorted(range(len(candidates)), key=scores.__getitem__, reverse=True):
        if scores[i] >= cfg.min_rerank_score:
            doc = candidates[i]
            ranked.append(
                doc.model_copy(
                    update={"metadata": {**doc.metadata, "relevance_score": scores[i]}}
                )
            )
    return ranked


def cohere_rerank(query: str, candidates: list[Document]) -> list[Document]:
    import cohere
    from langchain_cohere import CohereRerank

    client = cohere.ClientV2(
        api_key=cfg.cohere_api_key, timeout=cfg.request_timeout_seconds
    )
    model = CohereRerank(
        model=cfg.cohere_rerank_model, client=client, top_n=cfg.rerank_k
    )
    return [
        d
        for d in model.compress_documents(candidates, query)
        if d.metadata["relevance_score"] >= cfg.min_rerank_score
    ]


class HybridRetriever:
    def __init__(self, session: str, ids: list[str]):
        self.session, self.ids = session, ids

    async def retrieve(self, question: str, history: list[dict]) -> list[Document]:
        if not self.ids:
            return []
        query = rewrite(question, history)
        dense, sparse = await vectors.search(self.session, self.ids, query)
        return fuse(dense, sparse)

    async def rank(
        self, question: str, hits: list[Document]
    ) -> tuple[list[Document], bool]:
        pool = hits[: cfg.rerank_k]
        if not pool:
            return [], False
        if cfg.rerank_enabled:
            try:
                if cfg.rerank_provider == "pinecone":
                    return await pinecone_rerank(question, pool), False
                return await external(
                    "Cohere",
                    lambda: asyncio.to_thread(cohere_rerank, question, pool),
                    0,
                ), False
            except Problem:
                log.warning(
                    "rerank_degraded=unavailable provider=%s", cfg.rerank_provider
                )
        else:
            log.warning("rerank_degraded=unconfigured")
        return [
            d
            for d in pool
            if d.metadata["dense"] >= cfg.fallback_dense_score
            or (
                d.metadata["dense"] >= cfg.min_dense_score
                and d.metadata["sparse"] >= cfg.min_sparse_score
            )
        ], True


def context(hits: list[Document]) -> tuple[list[dict], list[dict]]:
    from .security import safe_passage

    passages = []
    sources = []
    seen = set()
    budget = cfg.context_tokens
    for doc in hits:
        m = doc.metadata
        body = safe_passage(doc.page_content)
        key = " ".join(body.casefold().split())
        if not key or key in seen:
            continue
        n = len(passages) + 1
        passage = dict(
            position=n,
            filename=safe_passage(m["filename"]),
            page_number=int(m["page_number"]),
            section_heading=safe_passage(m["section_heading"]),
            text=body,
        )
        cost = tokens(json.dumps(passage, ensure_ascii=False))
        if cost > budget:
            continue
        seen.add(key)
        budget -= cost
        passages.append(passage)
        sources.append(
            dict(
                position=n,
                document_id=m["document_id"],
                chunk_id=m["chunk_id"],
                filename=passage["filename"],
                page_number=passage["page_number"],
                section_heading=passage["section_heading"],
                relevance_score=m.get("relevance_score", m["rrf"]),
                source_excerpt=body[:700],
            )
        )
        if n >= cfg.final_context_k:
            break
    return passages, sources
