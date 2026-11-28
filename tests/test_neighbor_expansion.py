"""Perluasan potongan tetangga: daftar/klausul yang terbelah di batas potongan tetap terbaca utuh."""
import asyncio
import uuid

import pytest
from langchain_core.documents import Document
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from app.core.config import settings
from app.services.rag.query_pipeline import expand_with_neighbors
from app.services.rag.retriever import HybridRetriever


def _meta(i, **extra):
    return {"source": "a.pdf", "parent_doc_id": "p1", "chunk_index": i, **extra}


class FakeRetriever:
    def __init__(self, chunks):
        self.chunks = chunks  # {chunk_index: teks}
        self.calls = []

    async def fetch_adjacent(self, meta):
        self.calls.append(meta.get("chunk_index"))
        i = meta.get("chunk_index")
        return [Document(page_content=self.chunks[j], metadata=_meta(j)) for j in (i - 1, i + 1) if j in self.chunks]


def _ranked(*items):
    return [{"text": t, "meta": _meta(i), "score": s} for t, i, s in items]


def test_neighbors_sit_next_to_their_parent_in_reading_order():
    fake = FakeRetriever({1: "sebelum", 2: "induk", 3: "sesudah", 9: "lain"})
    out = asyncio.run(expand_with_neighbors(fake, _ranked(("induk", 2, 0.9), ("lain", 9, 0.5)), top_n=1))
    assert [r["text"] for r in out] == ["sebelum", "induk", "sesudah", "lain"]
    assert out[0]["meta"]["neighbor_of"] == 2 and out[2]["meta"]["neighbor_of"] == 2
    assert out[0]["score"] == out[1]["score"] == 0.9  # tetangga memakai skor induk, tidak dinilai ulang
    assert fake.calls == [2]  # hanya top_n yang diperluas


def test_neighbor_already_in_results_is_not_duplicated():
    fake = FakeRetriever({2: "a", 3: "b"})
    out = asyncio.run(expand_with_neighbors(fake, _ranked(("a", 2, 0.9), ("b", 3, 0.8)), top_n=2))
    assert [r["text"] for r in out] == ["a", "b"]


def test_expansion_disabled_for_zero_top_n():
    fake = FakeRetriever({1: "x", 2: "y"})
    out = asyncio.run(expand_with_neighbors(fake, _ranked(("y", 2, 0.9)), top_n=0))
    assert [r["text"] for r in out] == ["y"] and fake.calls == []


@pytest.mark.asyncio
async def test_fetch_adjacent_respects_source_parent_and_tenant():
    name = f"tmp_neighbors_{uuid.uuid4().hex[:8]}"
    client = AsyncQdrantClient(url=settings.QDRANT_URL)
    await client.create_collection(name, vectors_config=VectorParams(size=2, distance=Distance.COSINE))

    def point(n, text, **meta):
        return PointStruct(id=str(uuid.uuid4()), vector=[1.0, 0.1 * n], payload={"page_content": text, "metadata": meta})

    try:
        await client.upsert(name, points=[
            point(1, "c0", **_meta(0)), point(2, "c1", **_meta(1)), point(3, "c2", **_meta(2)),
            point(4, "lain-tenant", **_meta(2, tenant_id="acme")),
            point(5, "lain-induk", source="a.pdf", parent_doc_id="p2", chunk_index=2),
            point(6, "lain-sumber", source="b.pdf", parent_doc_id="p1", chunk_index=2),
        ], wait=True)
        retriever = HybridRetriever(client, name)
        docs = await retriever.fetch_adjacent(_meta(1))
        assert [d.page_content for d in docs] == ["c0", "c2"]
        assert [d.page_content for d in await retriever.fetch_adjacent(_meta(1, tenant_id="acme"))] == ["lain-tenant"]
        assert await retriever.fetch_adjacent({"source": "a.pdf"}) == []  # indeks lama tanpa penanda urutan
        assert await retriever.fetch_adjacent(_meta(1, doc_scope="macro_summary")) == []
    finally:
        await client.delete_collection(name)
        await client.close()
