"""Hapus dokumen: chunk hilang (per tenant), cache jawaban bersumber dokumen itu ikut bersih, tenant lain utuh."""
import pytest

from app.schemas.rag import DocumentItem, IngestRequest, RAGQueryRequest

DOC = (
    "Kebijakan Perjalanan Dinas PT Contoh. Uang makan harian perjalanan dinas luar kota adalah Rp 175.000 per hari. "
    "Klaim biaya perjalanan dinas diajukan paling lambat 7 hari kerja setelah kembali."
)
Q = "Berapa uang makan harian perjalanan dinas luar kota?"


def _ingest(rag, tenant):
    return rag.ingest_documents(IngestRequest(documents=[
        DocumentItem(content=DOC, metadata={"source": "perjalanan.md", "tenant_id": tenant})
    ]))


@pytest.mark.asyncio
async def test_delete_removes_chunks_and_cached_answers_for_that_tenant_only(temp_rag_service):
    rag = temp_rag_service
    await _ingest(rag, "a")
    await _ingest(rag, "b")

    first, _ = await rag.query_rag(RAGQueryRequest(question=Q, tenant_id="a"))
    again, _ = await rag.query_rag(RAGQueryRequest(question=Q, tenant_id="a"))
    assert "175.000" in first.answer and again.cache_hit  # cache terisi sebelum hapus

    assert await rag.delete_source("perjalanan.md", "a") > 0
    after, _ = await rag.query_rag(RAGQueryRequest(question=Q, tenant_id="a"))
    assert not after.cache_hit and "175.000" not in after.answer  # tidak ada jawaban basi dari cache

    other, _ = await rag.query_rag(RAGQueryRequest(question=Q, tenant_id="b"))
    assert "175.000" in other.answer  # tenant lain tidak tersentuh


@pytest.mark.asyncio
async def test_delete_unknown_source_returns_zero(temp_rag_service):
    assert await temp_rag_service.delete_source("tidak-ada.pdf", None) == 0
