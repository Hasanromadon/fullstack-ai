"""Pengujian komprehensif Metadata Pre-Filtering & Tenant Isolation pada Qdrant Retrieval."""

import pytest
from unittest.mock import AsyncMock, MagicMock
from qdrant_client.models import Filter, FieldCondition, MatchValue
from langchain_core.documents import Document
from app.schemas.rag import RAGQueryRequest, IngestRequest, DocumentItem
from app.services.rag.retriever import HybridRetriever
from app.services.cache_service import SemanticCacheService


def test_retriever_build_filter_builder():
    """Menguji penyusunan Qdrant Filter dari parameter source, tenant_id, dan filters."""
    # 1. Filter kosong
    flt_empty = HybridRetriever.build_filter()
    assert flt_empty is None

    # 2. Filter source saja
    flt_source = HybridRetriever.build_filter(source="laporan_keuangan.pdf")
    assert flt_source is not None
    assert len(flt_source.must) == 1
    cond = flt_source.must[0]
    assert cond.key == "metadata.source"
    assert cond.match.value == "laporan_keuangan.pdf"

    # 3. Filter tenant_id saja
    flt_tenant = HybridRetriever.build_filter(tenant_id="tenant_finance_01")
    assert flt_tenant is not None
    assert len(flt_tenant.must) == 1
    assert flt_tenant.must[0].key == "metadata.tenant_id"
    assert flt_tenant.must[0].match.value == "tenant_finance_01"

    # 4. Filter kustom multi-atribut
    flt_combined = HybridRetriever.build_filter(
        source="surat_edaran.docx",
        tenant_id="div_sdm",
        filters={"file_type": "docx", "metadata.tahun": 2026}
    )
    assert flt_combined is not None
    assert len(flt_combined.must) == 4
    keys = {c.key for c in flt_combined.must}
    assert keys == {"metadata.source", "metadata.tenant_id", "metadata.file_type", "metadata.tahun"}


@pytest.mark.asyncio
async def test_retriever_passes_filter_to_qdrant_queries():
    """Menguji bahwa HybridRetriever menyuntikkan query_filter ke Prefetch dan query_points."""
    mock_qdrant = MagicMock()
    mock_qdrant.get_collection = AsyncMock(return_value=MagicMock(config=MagicMock(params=MagicMock(sparse_vectors={"sparse": None}))))
    mock_qdrant.query_points = AsyncMock(return_value=MagicMock(points=[]))

    retriever = HybridRetriever(async_client=mock_qdrant, collection_name="test_col")
    retriever._has_sparse = True

    query_vec = [0.1] * 768
    await retriever.retrieve_candidates(
        query_vector=query_vec,
        effective_query="berapa kuota cuti tahunan",
        is_broad=False,
        candidate_k=5,
        tenant_id="tenant_alpha",
        source="sop_cuti.pdf"
    )

    # Pastikan query_points dipanggil dengan query_filter yang memuat filter
    assert mock_qdrant.query_points.called
    calls = mock_qdrant.query_points.call_args_list
    assert len(calls) >= 1

    # Periksa call pertama (RRF fusion)
    first_call_kwargs = calls[0].kwargs
    q_filter = first_call_kwargs.get("query_filter")
    assert q_filter is not None
    assert isinstance(q_filter, Filter)
    filter_keys = [c.key for c in q_filter.must]
    assert "metadata.source" in filter_keys
    assert "metadata.tenant_id" in filter_keys

    # Periksa prefetch pada call pertama
    prefetches = first_call_kwargs.get("prefetch")
    assert prefetches is not None
    for pf in prefetches:
        assert pf.filter == q_filter


@pytest.mark.asyncio
async def test_cache_service_tenant_isolation():
    """Menguji isolasi Semantic Cache berdasarkan tenant_id dan source."""
    mock_client = MagicMock()
    mock_client.collection_exists = AsyncMock(return_value=True)
    mock_client.query_points = AsyncMock(return_value=MagicMock(points=[]))
    mock_client.upsert = AsyncMock()

    mock_embeddings = MagicMock()
    mock_embeddings.embed_query = MagicMock(return_value=[0.05] * 768)

    cache = SemanticCacheService(
        async_client=mock_client,
        embeddings=mock_embeddings,
        collection_name="test_cache"
    )

    # 1. Lookup dengan tenant_id
    await cache.lookup(
        query="kebijakan cuti tahunan karyawan tetap",
        query_vector=[0.05] * 768,
        tenant_id="tenant_indonesia",
        source="cuti.pdf"
    )

    assert mock_client.query_points.called
    lookup_kwargs = mock_client.query_points.call_args.kwargs
    query_flt = lookup_kwargs.get("query_filter")
    assert query_flt is not None
    filter_keys = [c.key for c in query_flt.must]
    assert "tenant_id" in filter_keys
    assert "source_files" in filter_keys

    # 2. Store dengan tenant_id
    await cache.store(
        query="kebijakan cuti tahunan karyawan tetap",
        answer="Hak cuti adalah 12 hari.",
        sources=[{"metadata": {"source": "cuti.pdf"}}],
        query_vector=[0.05] * 768,
        tenant_id="tenant_indonesia"
    )

    assert mock_client.upsert.called
    upsert_kwargs = mock_client.upsert.call_args.kwargs
    points = upsert_kwargs.get("points")
    assert points and len(points) == 1
    assert points[0].payload.get("tenant_id") == "tenant_indonesia"
    assert points[0].payload.get("source_files") == ["cuti.pdf"]


@pytest.mark.asyncio
async def test_e2e_orchestrator_multi_tenant_isolation(monkeypatch):
    """Menguji alur E2E RAG Orchestrator bahwa kueri dengan tenant_id/source meneruskannya ke retriever & cache."""
    from app.services.rag.orchestrator import RAGService
    from app.schemas.rag import RAGQueryRequest

    mock_qdrant = MagicMock()
    mock_qdrant.collection_exists = AsyncMock(return_value=True)
    mock_qdrant.get_collection = AsyncMock(return_value=MagicMock(config=MagicMock(params=MagicMock(sparse_vectors=None))))
    mock_qdrant.query_points = AsyncMock(return_value=MagicMock(points=[]))

    from langchain_core.embeddings import Embeddings

    class DummyEmbeddings(Embeddings):
        def embed_documents(self, texts):
            return [[0.1] * 768 for _ in texts]
        def embed_query(self, text):
            return [0.1] * 768

    mock_sync_qdrant = MagicMock()
    mock_coll_info = MagicMock()
    from qdrant_client.models import VectorParams, Distance
    mock_coll_info.config.params.vectors = VectorParams(size=768, distance=Distance.COSINE)
    mock_sync_qdrant.get_collection.return_value = mock_coll_info

    mock_embeddings = DummyEmbeddings()
    mock_ranker = MagicMock()
    mock_ranker.rerank = MagicMock(return_value=[])

    orch = RAGService(
        async_client=mock_qdrant,
        sync_client=mock_sync_qdrant,
        embeddings=mock_embeddings,
        ranker=mock_ranker,
        collection_name="test_col"
    )
    orch._initialized = True

    # Panggil query_rag dengan tenant_id & source spesifik
    req = RAGQueryRequest(
        question="Berapa hari kuota cuti besar pegawai?",
        tenant_id="tenant_korporat_b",
        source="sop_kepegawaian_2026.pdf",
        filters={"file_type": "pdf"}
    )

    # Mock retriever.retrieve_candidates untuk memverifikasi argumen yang diterima
    orch.retriever.retrieve_candidates = AsyncMock(return_value=([], []))
    orch.cache_service.lookup = AsyncMock(return_value=None)

    resp, latency = await orch.query_rag(req)

    # Verifikasi cache lookup menerima parameter isolasi
    assert orch.cache_service.lookup.called
    cache_call_kwargs = orch.cache_service.lookup.call_args.kwargs
    assert cache_call_kwargs.get("tenant_id") == "tenant_korporat_b"
    assert cache_call_kwargs.get("source") == "sop_kepegawaian_2026.pdf"

    # Verifikasi retriever menerima parameter filter
    assert orch.retriever.retrieve_candidates.called
    retriever_call_kwargs = orch.retriever.retrieve_candidates.call_args.kwargs
    assert retriever_call_kwargs.get("tenant_id") == "tenant_korporat_b"
    assert retriever_call_kwargs.get("source") == "sop_kepegawaian_2026.pdf"
    assert retriever_call_kwargs.get("filters") == {"file_type": "pdf"}


@pytest.mark.asyncio
async def test_pipeline_graph_retrieve_node_passes_metadata_filters():
    """Menguji bahwa node retriever dalam pipeline graph LangGraph meneruskan metadata filter."""
    from app.services.rag.pipeline_graph import make_retrieve_node, RAGPipelineState

    mock_retriever = MagicMock()
    mock_retriever.retrieve_candidates = AsyncMock(return_value=([], []))

    retrieve_node = make_retrieve_node(retriever=mock_retriever, embeddings=None)

    state: RAGPipelineState = {
        "question": "kebijakan cuti",
        "session_id": "test_sess",
        "top_k": 2,
        "candidate_k": 5,
        "history_msgs": [],
        "source": "sop_2026.csv",
        "tenant_id": "tenant_xyz",
        "filters": {"file_type": "csv"},
        "effective_query": "kebijakan cuti",
        "sub_queries": ["kebijakan cuti"],
        "query_vector": [0.1] * 768,
        "candidate_docs": [],
        "dense_points": [],
        "top_ranked": [],
        "is_broad": False,
        "is_confident": False,
        "top_confidence": 0.0,
        "retry_count": 0,
        "raw_answer": "",
        "structured": None,
        "answer": "",
        "not_found": False,
        "timings": {},
    }

    new_state = await retrieve_node(state)
    assert mock_retriever.retrieve_candidates.called
    kwargs = mock_retriever.retrieve_candidates.call_args.kwargs
    assert kwargs.get("source") == "sop_2026.csv"
    assert kwargs.get("tenant_id") == "tenant_xyz"
    assert kwargs.get("filters") == {"file_type": "csv"}
