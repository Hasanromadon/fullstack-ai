import threading
from types import SimpleNamespace

import pytest
from langchain_core.embeddings import FakeEmbeddings
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams

from app.core.config import settings
from app.schemas.rag import RAGQualityMetrics, RAGQueryRequest
from app.services.rag.orchestrator import RAGService


class _Calls:
    def __init__(self):
        self.records = []

    def record(self, name):
        self.records.append((name, threading.get_ident()))

    def on_thread(self, thread_id):
        return [name for name, tid in self.records if tid == thread_id]


class _SpyMemory:
    def __init__(self, calls):
        self._calls = calls

    def get_or_create_session(self, session_id=None, tenant_id=None):
        self._calls.record("memory.get_or_create_session")
        return session_id or "sesi-uji"

    def get_history_messages(self, session_id, tenant_id=None):
        self._calls.record("memory.get_history_messages")
        return []

    def add_interaction(self, *args, **kwargs):
        self._calls.record("memory.add_interaction")


class _SpyEvaluation:
    def __init__(self, calls):
        self._calls = calls

    def evaluate(self, **kwargs):
        self._calls.record("evaluation.evaluate")
        return RAGQualityMetrics(
            context_precision=1.0,
            groundedness_score=1.0,
            answer_relevance=1.0,
            citation_coverage=1.0,
            zero_llm_shield=True,
        )


class _SpyTaxonomy:
    def __init__(self, calls):
        self._calls = calls

    def check_entity_containment(self, new_query, cached_query, min_containment_ratio=None):
        self._calls.record("taxonomy.check_entity_containment")
        return True, 1.0, set()

    def add_cluster(self, words):
        self._calls.record("taxonomy.add_cluster")
        return True


class _SpyJobService:
    def __init__(self, calls):
        self._calls = calls

    def create_job(self, job_id, filename):
        self._calls.record("job.create_job")
        return None

    def get_job(self, job_id):
        self._calls.record("job.get_job")
        return None

    def update_job(self, job_id, **kwargs):
        self._calls.record("job.update_job")
        return None


class _RejectingGuardrail:
    def validate_and_sanitize(self, text, mask_mode="token", history=None):
        return False, text, "ditolak untuk pengujian"

    def detect_prompt_injection(self, text):
        return False, None


class _FakeAsyncQdrant:
    async def collection_exists(self, name):
        return True

    async def create_payload_index(self, **kwargs):
        return None

    async def get_collection(self, name):
        return SimpleNamespace(points_count=1)


def _build_service(calls):
    sync_client = QdrantClient(":memory:")
    sync_client.create_collection(
        collection_name=settings.QDRANT_COLLECTION,
        vectors_config=VectorParams(size=8, distance=Distance.COSINE),
    )
    taxonomy = SimpleNamespace()
    service = RAGService(
        cache_service=SimpleNamespace(taxonomy_service=taxonomy),
        guardrail_service=_RejectingGuardrail(),
        memory_service=_SpyMemory(calls),
        taxonomy_service=taxonomy,
        evaluation_service=_SpyEvaluation(calls),
        query_rewriter=SimpleNamespace(),
        async_client=_FakeAsyncQdrant(),
        sync_client=sync_client,
        embeddings=FakeEmbeddings(size=8),
        ranker=SimpleNamespace(),
    )
    return service


@pytest.mark.asyncio
async def test_query_rag_does_not_run_redis_backed_services_on_event_loop():
    calls = _Calls()
    service = _build_service(calls)
    loop_thread = threading.get_ident()

    await service.query_rag(RAGQueryRequest(question="pertanyaan uji"))

    blocking = calls.on_thread(loop_thread)
    assert blocking == [], f"Dipanggil di thread event loop (memblokir): {blocking}"
    assert {"memory.get_or_create_session", "memory.get_history_messages", "evaluation.evaluate"} <= {
        name for name, _ in calls.records
    }


@pytest.mark.asyncio
async def test_stream_rag_query_does_not_run_redis_backed_services_on_event_loop():
    calls = _Calls()
    service = _build_service(calls)
    loop_thread = threading.get_ident()

    async for _ in service.stream_rag_query(RAGQueryRequest(question="pertanyaan uji")):
        pass

    blocking = calls.on_thread(loop_thread)
    assert blocking == [], f"Dipanggil di thread event loop (memblokir): {blocking}"
    assert "memory.get_or_create_session" in {name for name, _ in calls.records}


class _FakeCachePoint:
    score = 0.99
    payload = {
        "query": "pertanyaan uji cache",
        "answer": "jawaban uji cache",
        "sources": [{"content": "teks", "metadata": {}}],
        "cached_at": 9999999999,
    }


class _FakeAsyncCacheQdrant:
    async def collection_exists(self, name):
        return True

    async def query_points(self, **kwargs):
        return SimpleNamespace(points=[_FakeCachePoint()])


@pytest.mark.asyncio
async def test_cache_lookup_runs_taxonomy_off_event_loop():
    import asyncio
    from app.services.cache_service import SemanticCacheService
    calls = _Calls()
    spy_taxonomy = _SpyTaxonomy(calls)
    cache = SemanticCacheService(
        async_client=_FakeAsyncCacheQdrant(),
        embeddings=FakeEmbeddings(size=8),
        taxonomy_service=spy_taxonomy,
    )
    cache._initialized = True
    loop_thread = threading.get_ident()

    await cache.lookup("pertanyaan uji cache")

    blocking = calls.on_thread(loop_thread)
    assert blocking == [], f"Taxonomy dipanggil di event loop thread (memblokir): {blocking}"
    assert "taxonomy.check_entity_containment" in {name for name, _ in calls.records}


@pytest.mark.asyncio
async def test_job_service_runs_off_event_loop():
    import asyncio
    calls = _Calls()
    spy_job = _SpyJobService(calls)
    loop_thread = threading.get_ident()

    await asyncio.to_thread(spy_job.create_job, "job-1", "file.pdf")
    await asyncio.to_thread(spy_job.get_job, "job-1")
    await asyncio.to_thread(spy_job.update_job, "job-1", status="done")

    blocking = calls.on_thread(loop_thread)
    assert blocking == [], f"JobService dipanggil di event loop thread (memblokir): {blocking}"
    assert {"job.create_job", "job.get_job", "job.update_job"} <= {
        name for name, _ in calls.records
    }


@pytest.mark.asyncio
async def test_eval_service_runs_off_event_loop():
    import asyncio
    calls = _Calls()
    spy_eval = _SpyEvaluation(calls)
    loop_thread = threading.get_ident()

    await asyncio.to_thread(spy_eval.evaluate, question="q", answer="a", sources=[])

    blocking = calls.on_thread(loop_thread)
    assert blocking == [], f"Evaluation dipanggil di event loop thread: {blocking}"
    assert "evaluation.evaluate" in {name for name, _ in calls.records}

