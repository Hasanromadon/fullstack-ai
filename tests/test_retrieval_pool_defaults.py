"""Bawaan kolam kandidat 50 dan perilaku retry yang tidak boleh mengecilkan atau mengulang kolam yang sama."""
import asyncio

from app.core.config import settings
from app.schemas.rag import RAGQueryRequest
from app.services.rag.graph_nodes import make_retry_expand_node


def test_candidate_pool_defaults_are_50():
    assert settings.HYBRID_DENSE_CANDIDATES == 50
    assert settings.HYBRID_SPARSE_CANDIDATES == 50
    assert RAGQueryRequest(question="apa itu?").candidate_k == 50


def _run_retry(candidate_k):
    calls = []

    class Retriever:
        async def retrieve_candidates(self, **kwargs):
            calls.append(kwargs["candidate_k"])
            return [], []

    class Fusion:
        async def rerank_and_fuse(self, **kwargs):
            return []

    state = {"effective_query": "q", "query_vector": [0.1], "candidate_k": candidate_k, "top_k": 2, "retry_count": 0,
             "dense_points": [], "candidate_docs": ["kept"], "top_ranked": ["kept"], "is_confident": False,
             "source": None, "tenant_id": None, "filters": None, "industry_profile": None}
    out = asyncio.run(make_retry_expand_node(None, Retriever(), Fusion())(state))
    return calls, out


def test_retry_skips_when_pool_cannot_grow():
    calls, out = _run_retry(50)
    assert calls == []  # tidak mengambil ulang kolam yang sama dan tidak mengecilkannya ke 30
    assert out["retry_count"] == 1 and out["candidate_docs"] == ["kept"]


def test_retry_still_expands_smaller_pools():
    assert _run_retry(5)[0] == [10]
    assert _run_retry(20)[0] == [30]
