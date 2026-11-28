"""Fasad layanan RAG (orkestrator pipeline)."""

import asyncio
import logging
from typing import AsyncGenerator, List, Optional, Tuple

from flashrank import Ranker
from langchain_core.documents import Document
from langchain_ollama import OllamaEmbeddings
from langchain_qdrant import QdrantVectorStore
from qdrant_client import AsyncQdrantClient, QdrantClient

from app.core.config import settings
from app.services.llm_provider import keep_alive_seconds
from app.schemas.common import LatencyBreakdown
from app.schemas.rag import IngestRequest, IngestResponse, RAGQueryRequest, RAGQueryResponse
from app.services.cache_service import SemanticCacheService
from app.services.evaluation_service import RAGEvaluationService
from app.services.guardrail_service import EnterpriseGuardrailService
from app.services.memory_service import SessionMemoryService
from app.services.query_rewriter import ContextualQueryRewriter
from app.services.rag.collection_manager import ensure_collection_initialized, upsert_sparse_vectors
from app.services.rag.confidence_gate import is_broad_query
from app.services.rag.corpus_loader import DEFAULT_CORPUS, POLICY_SEED_FILE, SEEDS_DIR, load_default_corpus
from app.services.rag.ingestion_engine import DocumentIngestionEngine
from app.services.rag.prompt_builder import RAGPromptBuilder
from app.services.rag.retriever import HybridRetriever
from app.services.rag.collection_idf import CollectionIDF
from app.services.rag.score_fusion import ScoreFusionEngine
from app.services.rag.query_pipeline import execute_query, execute_stream
from app.services.taxonomy_service import TaxonomyService

logger = logging.getLogger(__name__)


class RAGService:
    """Fasad layanan RAG (orkestrator pipeline)."""

    def __init__(
        self,
        cache_service: Optional[SemanticCacheService] = None,
        guardrail_service: Optional[EnterpriseGuardrailService] = None,
        memory_service: Optional[SessionMemoryService] = None,
        taxonomy_service: Optional[TaxonomyService] = None,
        evaluation_service: Optional[RAGEvaluationService] = None,
        query_rewriter: Optional[ContextualQueryRewriter] = None,
        async_client: Optional[AsyncQdrantClient] = None,
        sync_client: Optional[QdrantClient] = None,
        embeddings: Optional[OllamaEmbeddings] = None,
        ranker: Optional[Ranker] = None,
        collection_name: Optional[str] = None,
    ):
        self.embeddings = embeddings or OllamaEmbeddings(
            model=settings.EMBEDDING_MODEL,
            base_url=settings.OLLAMA_BASE_URL,
            keep_alive=keep_alive_seconds(),
        )
        self.collection_name = collection_name or settings.resolved_collection_name
        self.async_client = async_client or AsyncQdrantClient(url=settings.QDRANT_URL)
        self.client = sync_client or QdrantClient(url=settings.QDRANT_URL)

        self.vector_store = QdrantVectorStore(
            client=self.client,
            collection_name=self.collection_name,
            embedding=self.embeddings,
        )

        if ranker is not None:
            self.ranker = ranker
        elif settings.RERANKER_BACKEND == "bge_onnx":
            from app.services.rag.onnx_reranker import OnnxCrossEncoder
            self.ranker = OnnxCrossEncoder(settings.RERANKER_ONNX_DIR, settings.RERANKER_ONNX_FILE)
        else:
            self.ranker = Ranker(model_name=settings.FLASHRANK_MODEL, cache_dir=settings.FLASHRANK_CACHE_DIR)
        self.taxonomy_service = taxonomy_service or getattr(cache_service, "taxonomy_service", None) or TaxonomyService()
        cache_col = (
            f"{settings.QDRANT_CACHE_COLLECTION}_{self.collection_name.replace(settings.QDRANT_COLLECTION, '').lstrip('_')}"
            if self.collection_name != settings.QDRANT_COLLECTION
            else settings.resolved_cache_collection_name
        )
        self.cache_service = cache_service or SemanticCacheService(
            async_client=self.async_client,
            embeddings=self.embeddings,
            taxonomy_service=self.taxonomy_service,
            collection_name=cache_col,
        )
        self.guardrail_service = guardrail_service or EnterpriseGuardrailService()
        self.memory_service = memory_service or SessionMemoryService()
        self.evaluation_service = evaluation_service or RAGEvaluationService()
        self.query_rewriter = query_rewriter or ContextualQueryRewriter()

        # Modular Sub-Engines
        self.retriever = HybridRetriever(self.async_client, self.collection_name)
        self.score_fusion = ScoreFusionEngine(self.ranker, idf_provider=CollectionIDF(self.async_client, self.collection_name))
        self.prompt_builder = RAGPromptBuilder()
        self.ingestion_engine = DocumentIngestionEngine(self.guardrail_service, self.taxonomy_service)

        self._initialized = False

    async def ensure_initialized(self) -> None:
        """Inisialisasi koleksi Qdrant dan seeding secara asinkron tanpa memblokir constructor."""
        if self._initialized:
            return

        success = await ensure_collection_initialized(
            async_client=self.async_client,
            collection_name=self.collection_name,
            vector_store=self.vector_store,
            retriever=self.retriever,
            taxonomy_service=self.taxonomy_service,
        )
        if success:
            self._initialized = True

    async def _upsert_sparse_vectors(self, chunks: List[Document]) -> None:
        """Menambahkan vektor sparse ke chunk yang baru disimpan jika koleksi mendukung sparse."""
        await upsert_sparse_vectors(self.async_client, self.collection_name, self.retriever, chunks)

    @staticmethod
    def _source_scopes(req: IngestRequest) -> List[Tuple[str, Optional[str]]]:
        """Pasangan unik (source, tenant_id) dari dokumen yang di-ingest."""
        scopes = {
            (item.metadata["source"], item.metadata.get("tenant_id"))
            for item in req.documents
            if item.metadata and item.metadata.get("source")
        }
        return sorted(scopes, key=lambda sc: (sc[0], sc[1] or ""))

    @staticmethod
    def _scope_filter(src: str, tenant: Optional[str]):
        from qdrant_client.http import models as q_models

        must = [q_models.FieldCondition(key="metadata.source", match=q_models.MatchValue(value=src))]
        if tenant:
            must.append(q_models.FieldCondition(key="metadata.tenant_id", match=q_models.MatchValue(value=tenant)))
        else:
            must.append(q_models.IsEmptyCondition(is_empty=q_models.PayloadField(key="metadata.tenant_id")))
        return q_models.Filter(must=must)

    async def _purge_previous_versions(self, req: IngestRequest) -> None:
        """Hapus chunk versi lama per (source, tenant) sehingga ingest satu tenant tidak menyentuh tenant lain."""
        from qdrant_client.http import models as q_models

        for src, tenant in self._source_scopes(req):
            try:
                await self.async_client.delete(
                    collection_name=self.collection_name,
                    points_selector=q_models.FilterSelector(filter=self._scope_filter(src, tenant)),
                )
            except Exception as exc:
                logger.warning(f"Pembersihan chunk lama untuk '{src}' (tenant={tenant}) gagal: {exc}")

    async def list_documents(self, tenant_id: Optional[str] = None, all_tenants: bool = False) -> List[dict]:
        """Daftar dokumen terindeks per (sumber, tenant): jumlah chunk, jumlah halaman berbeda, dan tipe berkas.

        `all_tenants=True` mencakup semua tenant (untuk admin); selain itu hanya `tenant_id` tersebut
        (None = dokumen tanpa tenant). Penampung inisialisasi koleksi tidak dihitung.
        """
        from qdrant_client.http import models as q_models

        await self.ensure_initialized()
        flt = None
        if not all_tenants:
            cond = (
                q_models.FieldCondition(key="metadata.tenant_id", match=q_models.MatchValue(value=tenant_id))
                if tenant_id
                else q_models.IsEmptyCondition(is_empty=q_models.PayloadField(key="metadata.tenant_id"))
            )
            flt = q_models.Filter(must=[cond])

        groups: dict = {}
        offset = None
        while True:
            points, offset = await self.async_client.scroll(
                collection_name=self.collection_name, scroll_filter=flt, limit=1000, offset=offset,
                with_payload=["metadata.source", "metadata.tenant_id", "metadata.page", "metadata.file_type"],
                with_vectors=False,
            )
            for point in points:
                meta = (point.payload or {}).get("metadata") or {}
                source = meta.get("source")
                if not source or source == "_placeholder":
                    continue
                entry = groups.setdefault((source, meta.get("tenant_id")), {"chunks": 0, "pages": set(), "file_type": None})
                entry["chunks"] += 1
                if meta.get("page") is not None:
                    entry["pages"].add(meta["page"])
                entry["file_type"] = entry["file_type"] or meta.get("file_type")
            if offset is None:
                break
        return [
            {"source": src, "tenant_id": tenant, "chunks": v["chunks"], "pages": len(v["pages"]), "file_type": v["file_type"]}
            for (src, tenant), v in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1] or ""))
        ]

    async def delete_source(self, source: str, tenant_id: Optional[str] = None) -> int:
        """Hapus seluruh chunk satu dokumen (per tenant) dan cache jawaban yang bersumber darinya.

        Mengembalikan jumlah chunk yang dihapus (0 bila dokumen tidak ditemukan). Cache hanya dibersihkan
        untuk sumber ini, bukan reset total.
        """
        from qdrant_client.http import models as q_models

        await self.ensure_initialized()
        flt = self._scope_filter(source, tenant_id)
        found = (await self.async_client.count(collection_name=self.collection_name, count_filter=flt, exact=True)).count
        if found:
            await self.async_client.delete(
                collection_name=self.collection_name, points_selector=q_models.FilterSelector(filter=flt),
            )
        await self.cache_service.invalidate_selective_or_all([source], tenant_id=tenant_id)
        return int(found)

    async def _invalidate_cache(self, req: IngestRequest, source_names: List[str]) -> None:
        if not source_names:
            await self.cache_service.invalidate_selective_or_all(None)
            return
        by_tenant: dict = {}
        for src, tenant in self._source_scopes(req):
            by_tenant.setdefault(tenant, []).append(src)
        for tenant, sources in by_tenant.items():
            await self.cache_service.invalidate_selective_or_all(sources, tenant_id=tenant)

    async def query_rag_graph(self, req: RAGQueryRequest) -> Tuple[RAGQueryResponse, LatencyBreakdown]:
        """Alias query_rag: satu pipeline untuk semua jalur (retry otomatis dan multi-intent routing ikut)."""
        return await execute_query(self, req)

    @staticmethod
    def _is_broad_query(query: str) -> bool:
        """Helper backward-compatible untuk deteksi kueri makro."""
        return is_broad_query(query)

    async def ingest_documents(self, req: IngestRequest) -> IngestResponse:
        """Ingest dokumen dengan Contextual Retrieval, Deduplikasi SHA-256, dan Cache Invalidation."""
        await self.ensure_initialized()

        all_chunks, rejected_chunks, security_warnings, source_names = (
            await self.ingestion_engine.process_and_enrich_chunks_async(req)
        )

        if all_chunks:
            await self._purge_previous_versions(req)
            await asyncio.to_thread(self.vector_store.add_documents, all_chunks)
            await self._upsert_sparse_vectors(all_chunks)

        raw_docs = [
            Document(page_content=item.content, metadata=item.metadata or {})
            for item in req.documents
        ]
        await asyncio.to_thread(self.taxonomy_service.extract_and_register_from_documents, raw_docs)
        await self._invalidate_cache(req, source_names)

        return IngestResponse(
            total_ingested=len(all_chunks),
            collection_name=self.collection_name,
            rejected_chunks=rejected_chunks,
            security_warnings=security_warnings,
        )

    async def query_rag(self, req: RAGQueryRequest) -> Tuple[RAGQueryResponse, LatencyBreakdown]:
        """Mencari dokumen relevan dengan Guardrail, Semantic Caching, Hybrid Search, FlashRank, dan Confidence Gate."""
        return await execute_query(self, req)

    async def stream_rag_query(self, req: RAGQueryRequest) -> AsyncGenerator[str, None]:
        """Streaming response RAG token-demi-token via SSE dengan pelacakan sitasi dan TTFT."""
        async for item in execute_stream(self, req):
            yield item


__all__ = [
    "RAGService",
    "DEFAULT_CORPUS",
    "load_default_corpus",
    "POLICY_SEED_FILE",
    "SEEDS_DIR",
]
