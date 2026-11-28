"""
Unit & Integration Tests for Native Qdrant Hybrid Sparse Retrieval (T6).
Verifikasi:
(a) Encoder deterministik, stopword terbuang, indeks < buckets
(b) Koleksi baru punya sparse config dan hasil ingest menyimpan sparse vector
(c) Kueri istilah langka mengembalikan dokumen yang benar di peringkat 1 (hybrid)
(d) Koleksi dense-only (legacy) tetap mengembalikan hasil lewat fallback
(e) Migrasi menyalin N titik, sparse terisi, idempoten, sumber tidak berubah
(f) Skor dense cosine terjaga untuk ScoreFusionEngine & Confidence Gate (Cacat 1)
(g) is_broad tetap menyertakan macro summary anchors pada mode hybrid (Cacat 2)
"""

import uuid
import pytest
import pytest_asyncio
from qdrant_client import AsyncQdrantClient, QdrantClient
from qdrant_client.models import (
    Distance, VectorParams, SparseVectorParams, Modifier,
    PointStruct, SparseVector
)
from langchain_core.documents import Document

from app.core.config import settings
from app.services.rag.sparse import SparseEncoder, encode_sparse
from app.services.rag.retriever import HybridRetriever, _collection_has_sparse

DENSE_SIZE = 4  # Vektor mini untuk pengujian cepat


def _rand_col() -> str:
    return f"ab_t6_{uuid.uuid4().hex[:8]}"


@pytest_asyncio.fixture
async def qdrant():
    client = AsyncQdrantClient(url=settings.QDRANT_URL)
    yield client
    await client.close()


@pytest_asyncio.fixture
async def hybrid_col(qdrant: AsyncQdrantClient):
    name = _rand_col()
    await qdrant.create_collection(
        collection_name=name,
        vectors_config=VectorParams(size=DENSE_SIZE, distance=Distance.COSINE),
        sparse_vectors_config={
            settings.SPARSE_VECTOR_NAME: SparseVectorParams(modifier=Modifier.IDF)
        }
    )
    yield name
    try:
        await qdrant.delete_collection(name)
    except Exception:
        pass


@pytest_asyncio.fixture
async def legacy_col(qdrant: AsyncQdrantClient):
    name = _rand_col()
    await qdrant.create_collection(
        collection_name=name,
        vectors_config=VectorParams(size=DENSE_SIZE, distance=Distance.COSINE),
    )
    yield name
    try:
        await qdrant.delete_collection(name)
    except Exception:
        pass


# ── (a) Sparse Encoder Tests ────────────────────────────────────────────────

def test_sparse_encoder_deterministic():
    enc = SparseEncoder()
    text = "kebijakan tunjangan lembur karyawan tahun 2026"
    v1 = enc.encode(text)
    v2 = enc.encode(text)
    assert v1.indices == v2.indices
    assert v1.values == v2.values


def test_sparse_encoder_stopwords_removed():
    enc = SparseEncoder()
    # "yang", "dan", "di", "ini" adalah stopwords Tala
    v_with = enc.encode("laporan yang dan di ini keuangan")
    v_without = enc.encode("laporan keuangan")
    assert set(v_with.indices) == set(v_without.indices)


def test_sparse_encoder_indices_in_range():
    enc = SparseEncoder()
    v = enc.encode("enterprise artificial intelligence retrieval augmented generation")
    for idx in v.indices:
        assert 0 <= idx < settings.SPARSE_HASH_BUCKETS


def test_sparse_encoder_short_tokens_excluded():
    enc = SparseEncoder()
    v_short = enc.encode("a ab abc")
    v_target = enc.encode("abc")
    assert v_short.indices == v_target.indices


# ── (b) Collection & Ingestion Sparse Support ────────────────────────────────

@pytest.mark.asyncio
async def test_hybrid_collection_sparse_config_detected(qdrant, hybrid_col):
    has_sparse = await _collection_has_sparse(qdrant, hybrid_col, settings.SPARSE_VECTOR_NAME)
    assert has_sparse is True


@pytest.mark.asyncio
async def test_legacy_collection_sparse_config_not_detected(qdrant, legacy_col):
    has_sparse = await _collection_has_sparse(qdrant, legacy_col, settings.SPARSE_VECTOR_NAME)
    assert has_sparse is False


@pytest.mark.asyncio
async def test_ingest_and_read_sparse_vector(qdrant, hybrid_col):
    text = "dokumen kebijakan operasional remote work"
    sv = encode_sparse(text)
    dense_vec = [0.1, 0.2, 0.3, 0.4]
    pt_id = str(uuid.uuid4())

    await qdrant.upsert(
        collection_name=hybrid_col,
        points=[PointStruct(
            id=pt_id,
            vector={"": dense_vec, settings.SPARSE_VECTOR_NAME: sv},
            payload={"page_content": text}
        )]
    )

    records, _ = await qdrant.scroll(
        collection_name=hybrid_col,
        with_vectors=True,
        limit=1
    )
    assert len(records) == 1
    assert settings.SPARSE_VECTOR_NAME in records[0].vector
    saved_sv = records[0].vector[settings.SPARSE_VECTOR_NAME]
    assert len(saved_sv.indices) > 0


# ── (c) Rare Term Rank 1 & Non-Hampa Discrimination ─────────────────────────

@pytest.mark.asyncio
async def test_hybrid_rare_term_ranked_first(qdrant, hybrid_col):
    # Dokumen A memuat kata langka unik 'xylophone'
    text_a = "xylophone alat musik perkusi bernada tinggi"
    text_b = "kebijakan fasilitas kantor dan absensi harian"
    text_c = "prosedur reimbursement operasional bulanan"

    pts = []
    for text in [text_a, text_b, text_c]:
        # Vektor dense dibuat identik agar pembeda murni berasal dari sinyal sparse lexical
        sv = encode_sparse(text)
        pts.append(PointStruct(
            id=str(uuid.uuid4()),
            vector={"": [0.5, 0.5, 0.5, 0.5], settings.SPARSE_VECTOR_NAME: sv},
            payload={"page_content": text}
        ))
    await qdrant.upsert(collection_name=hybrid_col, points=pts)

    retriever = HybridRetriever(qdrant, hybrid_col)
    docs, dense_pts = await retriever.retrieve_candidates(
        query_vector=[0.5, 0.5, 0.5, 0.5],
        effective_query="xylophone",
        is_broad=False,
        candidate_k=3
    )

    assert len(docs) > 0
    assert "xylophone" in docs[0].page_content.lower()


# ── (d) Legacy Fallback (Dense-Only Collection) ──────────────────────────────

@pytest.mark.asyncio
async def test_legacy_collection_fallback_path(qdrant, legacy_col):
    text = "kebijakan umum perusahaan"
    dense_vec = [0.1, 0.2, 0.3, 0.4]
    await qdrant.upsert(
        collection_name=legacy_col,
        points=[PointStruct(
            id=str(uuid.uuid4()),
            vector=dense_vec,
            payload={"page_content": text}
        )]
    )

    retriever = HybridRetriever(qdrant, legacy_col)
    docs, dense_pts = await retriever.retrieve_candidates(
        query_vector=dense_vec,
        effective_query="kebijakan",
        is_broad=False,
        candidate_k=5
    )
    assert len(docs) == 1
    assert "kebijakan" in docs[0].page_content


# ── (e) Migration Tool Tests ────────────────────────────────────────────────

def test_migration_script_copies_and_is_idempotent():
    from scripts.migrate_sparse import migrate

    client = QdrantClient(url=settings.QDRANT_URL)
    src_name = _rand_col()
    tgt_name = _rand_col()

    try:
        # 1. Buat koleksi sumber dense-only
        client.create_collection(
            collection_name=src_name,
            vectors_config=VectorParams(size=DENSE_SIZE, distance=Distance.COSINE)
        )
        pts = [
            PointStruct(
                id=str(uuid.uuid4()),
                vector=[float(i) * 0.1, 0.2, 0.3, 0.4],
                payload={"page_content": f"dokumen uji migrasi ke-{i}"}
            )
            for i in range(5)
        ]
        client.upsert(collection_name=src_name, points=pts)

        # 2. Jalankan migrasi
        migrate(source=src_name, target=tgt_name, qdrant_url=settings.QDRANT_URL)

        # Verifikasi target memiliki 5 poin dan sparse vector terisi
        assert client.count(tgt_name).count == 5
        records, _ = client.scroll(collection_name=tgt_name, with_vectors=True, limit=5)
        for r in records:
            assert settings.SPARSE_VECTOR_NAME in r.vector

        # 3. Uji Idempotensi: jalankan ulang tanpa merusak atau menambah duplikat
        migrate(source=src_name, target=tgt_name, qdrant_url=settings.QDRANT_URL)
        assert client.count(tgt_name).count == 5

        # 4. Sumber tetap utuh
        assert client.count(src_name).count == 5

    finally:
        for c in [src_name, tgt_name]:
            try:
                client.delete_collection(c)
            except Exception:
                pass


# ── (f) Verifikasi Cacat 1: Skor Dense Cosine Terjaga ─────────────────────────

@pytest.mark.asyncio
async def test_hybrid_preserves_dense_cosine_scores(qdrant, hybrid_col):
    """Memastikan dense_points yang dikembalikan retriever memiliki skor Cosine asli, bukan RRF."""
    text = "verifikasi skor cosine dense"
    sv = encode_sparse(text)
    # Cosine identical vector -> score ~ 1.0
    dense_vec = [1.0, 0.0, 0.0, 0.0]

    await qdrant.upsert(
        collection_name=hybrid_col,
        points=[PointStruct(
            id=str(uuid.uuid4()),
            vector={"": dense_vec, settings.SPARSE_VECTOR_NAME: sv},
            payload={"page_content": text}
        )]
    )

    retriever = HybridRetriever(qdrant, hybrid_col)
    docs, dense_pts = await retriever.retrieve_candidates(
        query_vector=[1.0, 0.0, 0.0, 0.0],
        effective_query="verifikasi",
        is_broad=False,
        candidate_k=2
    )

    assert len(dense_pts) > 0
    # Skor Cosine untuk vektor identik [1,0,0,0] adalah ~1.0 (skor RRF biasanya << 0.1)
    assert dense_pts[0].score > 0.95


@pytest.mark.asyncio
async def test_sparse_only_candidate_gets_true_dense_cosine(qdrant, hybrid_col):
    """Kandidat yang masuk lewat sparse (di luar top-`candidate_k` dense) harus membawa cosine aslinya, bukan hilang dari dense_points."""
    rare = "zxqvrare"
    q = [1.0, 0.0, 0.0, 0.0]
    vecs = {"a": [1.0, 0.0, 0.0, 0.0], "b": [0.9, 0.1, 0.0, 0.0], "c": [0.6, 0.8, 0.0, 0.0]}  # c: cosine 0.6, peringkat dense ke-3
    texts = {"a": "alfa isi umum satu", "b": "beta isi umum dua", "c": f"gamma {rare} istilah langka"}
    ids = {k: str(uuid.uuid4()) for k in vecs}
    await qdrant.upsert(collection_name=hybrid_col, points=[
        PointStruct(id=ids[k], vector={"": vecs[k], settings.SPARSE_VECTOR_NAME: encode_sparse(texts[k])},
                    payload={"page_content": texts[k]}) for k in vecs])

    retriever = HybridRetriever(qdrant, hybrid_col)
    docs, dense_pts = await retriever.retrieve_candidates(query_vector=q, effective_query=rare, is_broad=False, candidate_k=2)

    assert any(rare in d.page_content for d in docs)  # c masuk lewat sparse
    by_text = {pt.payload["page_content"]: pt.score for pt in dense_pts}
    assert texts["c"] in by_text, "kandidat sparse-only kehilangan skor dense"
    assert by_text[texts["c"]] == pytest.approx(0.6, abs=0.02)  # cosine asli, bukan 0 dan bukan skor RRF


# ── (g) Verifikasi Cacat 2: Macro Summary Anchors Terjaga pada Hybrid ─────────

@pytest.mark.asyncio
async def test_hybrid_preserves_macro_anchors_when_is_broad(qdrant, hybrid_col):
    """Memastikan flag is_broad tetap menyertakan anchor ringkasan makro."""
    macro_text = "RANGKUMAN MAKRO EKOSISTEM: Gambaran umum seluruh pedoman perusahaan."
    normal_text = "Detail teknis spesifik klaim."

    await qdrant.upsert(
        collection_name=hybrid_col,
        points=[
            PointStruct(
                id=str(uuid.uuid4()),
                vector={"": [0.1, 0.2, 0.3, 0.4], settings.SPARSE_VECTOR_NAME: encode_sparse(macro_text)},
                payload={"page_content": macro_text, "metadata": {"doc_scope": "macro_summary", "page": 1}}
            ),
            PointStruct(
                id=str(uuid.uuid4()),
                vector={"": [0.9, 0.1, 0.0, 0.0], settings.SPARSE_VECTOR_NAME: encode_sparse(normal_text)},
                payload={"page_content": normal_text, "metadata": {"doc_scope": "section_detail"}}
            ),
        ]
    )

    retriever = HybridRetriever(qdrant, hybrid_col)
    docs, _ = await retriever.retrieve_candidates(
        query_vector=[0.9, 0.1, 0.0, 0.0],
        effective_query="aturan apa saja",
        is_broad=True,
        candidate_k=5
    )

    macro_found = any("RANGKUMAN MAKRO" in d.page_content for d in docs)
    assert macro_found is True, "Macro summary anchor harus tetap disertakan saat is_broad=True pada mode hybrid"
