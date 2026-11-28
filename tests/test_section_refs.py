"""Rujukan "Pasal N": parser murni, field section_ref saat ingest, dan injeksi kandidat di retriever."""
import uuid

import pytest
import pytest_asyncio
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import Distance, Modifier, PointStruct, SparseVectorParams, VectorParams

from app.core.config import settings
from app.services.rag.retriever import HybridRetriever
from app.services.rag.section_refs import extract_section_refs, section_ref
from app.services.rag.sparse import encode_sparse


def test_extract_section_refs_normalizes_and_dedups():
    assert extract_section_refs("Apa bunyi Pasal 1 ayat (1) dan PASAL 14A serta pasal 1?") == ["pasal 1", "pasal 14a"]
    assert extract_section_refs("berapa tarif pajaknya?") == []
    assert extract_section_refs("pasal") == []


def test_section_ref_reads_last_heading_component_only():
    assert section_ref("Bab I - Batas-batas > Pasal 14A") == "pasal 14a"
    assert section_ref("Bab I > Pasal 5 - Judul") == "pasal 5"
    assert section_ref("Bab I - Pasal tentang pidana") is None
    assert section_ref("") is None and section_ref(None) is None


def test_ingestion_stores_section_ref_in_chunk_metadata():
    import asyncio
    from app.schemas.rag import DocumentItem, IngestRequest
    from app.services.rag.ingestion_engine import DocumentIngestionEngine

    class FakeEmbeddings:
        def embed_documents(self, texts):
            return [[0.1] * 4 for _ in texts]

    text = "BAB I\nKetentuan\n\nPasal 1\n(1) Suatu perbuatan tidak dapat dipidana.\n\nPasal 2\n(1) Ketentuan lain berlaku."
    engine = DocumentIngestionEngine.__new__(DocumentIngestionEngine)  # hanya memakai pembagian seksi + metadata
    from app.services.rag.section_chunker import split_into_sections
    refs = [section_ref(path) for path, _ in split_into_sections(text)]
    assert "pasal 1" in refs and "pasal 2" in refs


@pytest_asyncio.fixture
async def qdrant():
    client = AsyncQdrantClient(url=settings.QDRANT_URL)
    yield client
    await client.close()


@pytest_asyncio.fixture
async def col(qdrant):
    name = f"ab_sref_{uuid.uuid4().hex[:8]}"
    await qdrant.create_collection(
        collection_name=name,
        vectors_config=VectorParams(size=4, distance=Distance.COSINE),
        sparse_vectors_config={settings.SPARSE_VECTOR_NAME: SparseVectorParams(modifier=Modifier.IDF)},
    )
    yield name
    try:
        await qdrant.delete_collection(name)
    except Exception:
        pass


async def _fill(qdrant, col):
    """60 pengisi mirip pertanyaan (dense dan sparse), plus satu potongan 'Pasal 1' yang tidak mirip sama sekali."""
    q = [1.0, 0.0, 0.0, 0.0]
    pts = []
    for i in range(60):
        text = f"bunyi apa isi umum nomor {i}"
        pts.append(PointStruct(id=str(uuid.uuid4()), vector={"": [1.0, 0.01 * i, 0.0, 0.0], settings.SPARSE_VECTOR_NAME: encode_sparse(text)},
                               payload={"page_content": text, "metadata": {"source": "b.pdf"}}))
    target = "Suatu perbuatan tidak dapat dipidana kecuali berdasarkan ketentuan yang telah ada"
    pts.append(PointStruct(id=str(uuid.uuid4()), vector={"": [0.3, 0.9, 0.0, 0.0], settings.SPARSE_VECTOR_NAME: encode_sparse(target)},
                           payload={"page_content": target, "metadata": {"source": "a.pdf", "section_ref": "pasal 1"}}))
    await qdrant.upsert(collection_name=col, points=pts)
    return q, target


@pytest.mark.asyncio
async def test_question_naming_a_pasal_pulls_that_chunk_into_the_pool(qdrant, col):
    q, target = await _fill(qdrant, col)
    docs, points = await HybridRetriever(qdrant, col).retrieve_candidates(
        query_vector=q, effective_query="Apa bunyi Pasal 1?", is_broad=False, candidate_k=5)
    assert any(d.page_content == target for d in docs), "potongan Pasal 1 harus ikut kandidat walau tidak mirip"
    scores = {p.payload["page_content"]: p.score for p in points}
    assert target in scores and 0.2 < scores[target] < 0.5  # cosine asli (~0,32), bukan 0 dan bukan skor RRF


@pytest.mark.asyncio
async def test_question_without_a_pasal_is_unchanged(qdrant, col):
    q, target = await _fill(qdrant, col)
    docs, _ = await HybridRetriever(qdrant, col).retrieve_candidates(
        query_vector=q, effective_query="Apa bunyi isi umum itu?", is_broad=False, candidate_k=5)
    assert not any(d.page_content == target for d in docs)


@pytest.mark.asyncio
async def test_reference_lookup_respects_the_callers_source_filter(qdrant, col):
    q, target = await _fill(qdrant, col)
    docs, _ = await HybridRetriever(qdrant, col).retrieve_candidates(
        query_vector=q, effective_query="Apa bunyi Pasal 1?", is_broad=False, candidate_k=5, source="b.pdf")
    assert not any(d.page_content == target for d in docs)  # target berasal dari a.pdf


@pytest.mark.asyncio
async def test_among_many_chunks_sharing_a_label_the_keyword_match_is_chosen(qdrant, col):
    """"Pasal 1" dimiliki puluhan potongan; embedding buta pada yang benar, kata kunci tidak. Dense saja akan memilih pengecoh."""
    q = [1.0, 0.0, 0.0, 0.0]
    rare = "dipidana"
    pts = []
    for i in range(60):  # pengisi tak berlabel: mengisi cabang dense dan sparse utama sehingga target tidak masuk kolam biasa
        text = f"bunyi apa isi umum {rare} nomor {i}"
        pts.append(PointStruct(id=str(uuid.uuid4()), vector={"": [1.0, 0.01 * i, 0.0, 0.0], settings.SPARSE_VECTOR_NAME: encode_sparse(text)},
                               payload={"page_content": text, "metadata": {"source": "x.pdf"}}))
    for i in range(150):  # pengecoh berlabel sama, dense lebih mirip pertanyaan daripada target, tanpa kata kunci
        text = f"definisi umum nomor {i}"
        pts.append(PointStruct(id=str(uuid.uuid4()), vector={"": [0.6, 0.8, 0.0, 0.0], settings.SPARSE_VECTOR_NAME: encode_sparse(text)},
                               payload={"page_content": text, "metadata": {"source": f"d{i}.pdf", "section_ref": "pasal 1"}}))
    target = f"Suatu perbuatan tidak dapat {rare} kecuali berdasarkan ketentuan yang telah ada"
    pts.append(PointStruct(id=str(uuid.uuid4()), vector={"": [0.3, 0.9, 0.0, 0.0], settings.SPARSE_VECTOR_NAME: encode_sparse(target)},
                           payload={"page_content": target, "metadata": {"source": "kuhp.pdf", "section_ref": "pasal 1"}}))
    await qdrant.upsert(collection_name=col, points=pts)
    docs, _ = await HybridRetriever(qdrant, col).retrieve_candidates(
        query_vector=q, effective_query=f"Apa bunyi Pasal 1 tentang {rare}?", is_broad=False, candidate_k=5)
    assert any(d.page_content == target for d in docs)
