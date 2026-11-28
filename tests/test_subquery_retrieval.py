import asyncio
from types import SimpleNamespace

from app.services.rag.pipeline_graph import make_rerank_node, make_retrieve_node


def _doc(text):
    return SimpleNamespace(page_content=text, metadata={})


class FakeRetriever:
    async def retrieve_candidates(self, query_vector, effective_query, is_broad, candidate_k, **scope):
        if "Depok" in effective_query:
            return [_doc("chunk depok")], []
        return [_doc("chunk karawang")], []


class FakeEmbeddings:
    def embed_query(self, q):
        return [0.0]

    def embed_documents(self, texts):
        return [[0.0] for _ in texts]


class FakeFusion:
    async def rerank_and_fuse(self, candidate_docs, dense_points, effective_query, is_broad, top_k, **kwargs):
        pick = [d for d in candidate_docs if ("depok" in d.page_content) == ("Depok" in effective_query)]
        return [{"text": d.page_content, "score": 0.9, "meta": {}} for d in pick][:top_k]


def _state():
    return {
        "effective_query": "UMK Karawang dan Kota Depok", "query_vector": [0.0], "candidate_k": 5, "top_k": 1,
        "sub_queries": ["UMK Karawang", "Kota Depok"], "is_broad": False,
    }


def test_each_sub_query_contributes_candidates_and_a_reserved_slot():
    out = asyncio.run(make_retrieve_node(FakeRetriever(), FakeEmbeddings())(_state()))
    assert {d.page_content for d in out["candidate_docs"]} == {"chunk karawang", "chunk depok"}
    ranked = asyncio.run(make_rerank_node(FakeFusion())(out))["top_ranked"]
    assert {r["text"] for r in ranked} == {"chunk karawang", "chunk depok"}
