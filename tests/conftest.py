"""Fixture bersama: test yang MENULIS data tidak boleh menyentuh koleksi live (enterprise_knowledge / semantic_cache)."""
import os
import uuid
from pathlib import Path

import pytest
import pytest_asyncio
from langchain_core.documents import Document
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import Distance, Modifier, SparseVectorParams, VectorParams

from app.api.deps import get_rag_service
from app.core.config import settings
from app.main import app
from app.schemas.rag import IngestResponse
from app.services.rag import collection_manager
from app.services.rag.orchestrator import RAGService


class FakeIngestRAG:
    """Pengganti RAGService untuk test API yang hanya menguji kontrak HTTP/validasi, bukan penulisan ke Qdrant."""

    def __init__(self):
        self.ingested = []

    async def ingest_documents(self, req):
        self.ingested.append(req)
        return IngestResponse(total_ingested=len(req.documents), collection_name="fake")


@pytest.fixture
def fake_rag_override():
    fake = FakeIngestRAG()
    app.dependency_overrides[get_rag_service] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_rag_service, None)


@pytest_asyncio.fixture
async def temp_rag_service(monkeypatch):
    """RAGService sungguhan pada koleksi dan cache sementara bernama unik; keduanya dihapus setelah test."""
    monkeypatch.setattr(
        collection_manager, "DEFAULT_CORPUS",
        [Document(page_content="Dokumen penampung kosong untuk inisialisasi koleksi.", metadata={"source": "_placeholder"})],
    )
    suffix = uuid.uuid4().hex[:8]
    name = f"{settings.QDRANT_COLLECTION}_test_{suffix}"
    client = AsyncQdrantClient(url=settings.QDRANT_URL)
    await client.create_collection(
        collection_name=name,
        vectors_config=VectorParams(size=settings.EMBEDDING_DIMENSION, distance=Distance.COSINE),
        sparse_vectors_config=(
            {settings.SPARSE_VECTOR_NAME: SparseVectorParams(modifier=Modifier.IDF)}
            if settings.HYBRID_SPARSE_ENABLED else None
        ),
    )
    monkeypatch.setattr(settings, "QDRANT_CACHE_COLLECTION", f"{settings.QDRANT_CACHE_COLLECTION}_test_{suffix}")
    rag = RAGService(collection_name=name)
    try:
        yield rag
    finally:
        for col in (name, rag.cache_service.collection_name):
            try:
                await client.delete_collection(col)
            except Exception:
                pass
        await client.close()


@pytest.fixture(autouse=True)
def _isolate_tests_from_local_auth(monkeypatch):
    """Test tidak boleh bergantung pada API_KEY di .env pengembang (mengunci semua endpoint dengan 401).

    Test yang menguji autentikasi memasang kunci sendiri lewat monkeypatch di dalam test (dijalankan setelah fixture ini).
    """
    monkeypatch.setattr(settings, "API_KEY", None)
    monkeypatch.setattr(settings, "API_KEYS", {})


def pytest_collection_modifyitems(config, items):
    """RAG_OFFLINE_TESTS=1 melewati tes yang butuh Qdrant/Redis/Ollama (daftar di tests/requires_services.txt)."""
    if os.environ.get("RAG_OFFLINE_TESTS") != "1":
        return
    listing = Path(__file__).with_name("requires_services.txt")
    needs = {ln.strip() for ln in listing.read_text().splitlines() if ln.strip() and not ln.startswith("#")}
    skip = pytest.mark.skip(reason="butuh layanan eksternal (RAG_OFFLINE_TESTS=1)")
    for item in items:
        if item.nodeid in needs:
            item.add_marker(skip)
