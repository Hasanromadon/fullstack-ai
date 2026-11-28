"""Isolasi multi-tenant: retrieval retry, memori sesi, ingestion, purge, dan invalidasi cache."""

import asyncio
from types import SimpleNamespace

import pytest

from app.core.config import settings
from app.core.tenant_scope import retrieval_scope, scope_key
from app.schemas.rag import DocumentItem, IngestRequest
from app.services.cache_service import SemanticCacheService
from app.services.guardrail_service import EnterpriseGuardrailService
from app.services.memory_service import InMemorySessionStore, SessionMemoryService
from app.services.rag.answer_policy import is_cacheable_answer, is_refusal, normalize_not_found
from app.services.rag.graph_nodes import make_retry_expand_node
from app.services.rag.ingestion_engine import DocumentIngestionEngine
from app.services.rag.orchestrator import RAGService
from app.services.taxonomy_service import TaxonomyService


def test_scope_helpers():
    assert scope_key("acme", "s1") == "acme:s1"
    assert scope_key(None, "s1") == "s1"
    assert scope_key("acme", None) is None
    state = {"source": "a.pdf", "tenant_id": "acme", "filters": {"k": "v"}, "industry_profile": "general"}
    assert retrieval_scope(state) == {
        "source": "a.pdf", "tenant_id": "acme", "filters": {"k": "v"}, "profile_name": "general",
    }
    assert retrieval_scope({}) == {}


def test_retry_expand_keeps_tenant_source_and_filters():
    seen = {}

    class Retriever:
        async def retrieve_candidates(self, **kwargs):
            seen.update(kwargs)
            return [], []

    class Fusion:
        async def rerank_and_fuse(self, **kwargs):
            return []

    state = {
        "effective_query": "q", "query_vector": [0.1], "candidate_k": 5, "top_k": 2, "retry_count": 0,
        "source": "a.pdf", "tenant_id": "acme", "filters": {"bab": "I"}, "industry_profile": None,
    }
    out = asyncio.run(make_retry_expand_node(None, Retriever(), Fusion())(state))
    assert seen["tenant_id"] == "acme"
    assert seen["source"] == "a.pdf"
    assert seen["filters"] == {"bab": "I"}
    assert out["retry_count"] == 1


def test_session_history_is_isolated_per_tenant():
    svc = SessionMemoryService(store=InMemorySessionStore())
    sid = svc.get_or_create_session("shared-id", tenant_id="acme")
    assert sid == "shared-id"
    svc.add_interaction(sid, "rahasia acme", "jawaban acme", tenant_id="acme")
    assert len(svc.get_history_messages(sid, tenant_id="acme")) == 2
    assert svc.get_history_messages(sid, tenant_id="globex") == []
    assert svc.get_history_messages(sid) == []
    assert svc.clear_session(sid, tenant_id="globex") is False
    assert svc.clear_session(sid, tenant_id="acme") is True


def test_in_memory_session_store_is_bounded(monkeypatch):
    monkeypatch.setattr(settings, "SESSION_MAX_IN_MEMORY", 3)
    store = InMemorySessionStore()
    for i in range(10):
        store.get_or_create_session(f"s{i}")
    assert len(store._sessions) == 3


@pytest.mark.asyncio
async def test_same_content_in_two_tenants_gets_distinct_chunk_ids(monkeypatch):
    monkeypatch.setattr(settings, "CONTEXTUAL_PREFIX_ENABLED", False)
    engine = DocumentIngestionEngine(EnterpriseGuardrailService(), TaxonomyService())

    async def ingest(tenant):
        req = IngestRequest(documents=[DocumentItem(
            content="Kebijakan cuti tahunan karyawan adalah dua belas hari kerja per tahun.",
            metadata={"source": "kebijakan.pdf", "tenant_id": tenant},
        )])
        chunks, *_ = await engine.process_and_enrich_chunks_async(req)
        return chunks

    a, b = await ingest("acme"), await ingest("globex")
    assert {c.id for c in a}.isdisjoint({c.id for c in b})
    overview_a = next(c for c in a if c.metadata.get("doc_scope") == "macro_summary")
    assert overview_a.metadata["tenant_id"] == "acme"


class _RecordingQdrant:
    def __init__(self):
        self.deletes = []

    async def delete(self, collection_name, points_selector):
        self.deletes.append(points_selector)

    async def collection_exists(self, name):
        return True


@pytest.mark.asyncio
async def test_purge_previous_versions_is_scoped_by_tenant():
    svc = RAGService.__new__(RAGService)
    svc.async_client = _RecordingQdrant()
    svc.collection_name = "tmp_isolation_test"
    req = IngestRequest(documents=[
        DocumentItem(content="isi dokumen satu", metadata={"source": "a.pdf", "tenant_id": "acme"}),
        DocumentItem(content="isi dokumen dua", metadata={"source": "a.pdf"}),
    ])
    await svc._purge_previous_versions(req)
    assert len(svc.async_client.deletes) == 2
    keys = [[(c.key if hasattr(c, "key") else type(c).__name__) for c in sel.filter.must] for sel in svc.async_client.deletes]
    assert any("metadata.tenant_id" in k for k in keys)
    assert any("IsEmptyCondition" in k for k in keys)


@pytest.mark.asyncio
async def test_cache_invalidation_filters_by_tenant():
    client = _RecordingQdrant()
    cache = SemanticCacheService.__new__(SemanticCacheService)
    cache.enabled = True
    cache.async_client = client
    cache.collection_name = "tmp_cache_isolation_test"
    await cache.invalidate_selective_or_all(["a.pdf"], tenant_id="acme")
    must = client.deletes[0].must
    assert {c.key for c in must} == {"source_files", "tenant_id"}


def test_answer_policy():
    assert is_refusal(settings.NOT_FOUND_MESSAGE)
    assert normalize_not_found("Maaf, tidak ada informasi tentang itu.") == settings.NOT_FOUND_MESSAGE
    long_answer = "Cuti tahunan dua belas hari. " * 10
    assert normalize_not_found(long_answer) == long_answer
    assert is_cacheable_answer("Dua belas hari.", [SimpleNamespace()])
    assert not is_cacheable_answer("Dua belas hari.", [])
    assert not is_cacheable_answer(settings.NOT_FOUND_MESSAGE, [SimpleNamespace()])
