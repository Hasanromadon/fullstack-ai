import time
import uuid
import asyncio
import logging
from typing import Optional, Tuple, List, Dict, Any
from qdrant_client import AsyncQdrantClient, QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct, Filter, FieldCondition, MatchValue
from langchain_ollama import OllamaEmbeddings
from app.core.config import settings
from app.services.llm_provider import keep_alive_seconds
from app.services.taxonomy_service import TaxonomyService
from app.services.cache_guardrails import (
    get_default_taxonomy_service,
    check_target_dimension_consistency,
    is_cacheable_query,
    check_semantic_divergence,
    check_core_entity_retention,
)

logger = logging.getLogger(__name__)


class SemanticCacheService:
    def __init__(
        self,
        async_client: Optional[AsyncQdrantClient] = None,
        sync_client: Optional[QdrantClient] = None,
        embeddings: Optional[OllamaEmbeddings] = None,
        taxonomy_service: Optional[TaxonomyService] = None,
        collection_name: Optional[str] = None
    ):
        self.async_client = async_client or AsyncQdrantClient(url=settings.QDRANT_URL)
        self.client = sync_client or QdrantClient(url=settings.QDRANT_URL)
        self.threshold = settings.SEMANTIC_CACHE_THRESHOLD
        self.enabled = settings.SEMANTIC_CACHE_ENABLED
        self.ttl_seconds = settings.SEMANTIC_CACHE_TTL_SECONDS
        self.taxonomy_service = taxonomy_service or get_default_taxonomy_service()

        self.embeddings = embeddings or OllamaEmbeddings(
            model=settings.EMBEDDING_MODEL,
            base_url=settings.OLLAMA_BASE_URL,
            keep_alive=keep_alive_seconds(),
        )

        if collection_name:
            self.collection_name = collection_name
        elif getattr(self.embeddings, "model", "") not in ("", "nomic-embed-text", settings.EMBEDDING_MODEL):
            sanitized = getattr(self.embeddings, "model", "custom").replace("-", "_").replace(":", "_").replace(".", "_")
            self.collection_name = f"{settings.QDRANT_CACHE_COLLECTION}_{sanitized}"
        else:
            self.collection_name = settings.resolved_cache_collection_name

        self._initialized = False

    async def ensure_initialized(self) -> None:
        """Inisialisasi koleksi semantic_cache secara asinkron tanpa memblokir constructor."""
        if not self.enabled or self._initialized:
            return

        try:
            exists = await self.async_client.collection_exists(self.collection_name)
            if not exists:
                dim = settings.EMBEDDING_DIMENSION
                if getattr(self.embeddings, "model", "") not in ("", "nomic-embed-text") and hasattr(self.embeddings, "embed_query"):
                    try:
                        probe_vec = await asyncio.to_thread(self.embeddings.embed_query, "probe")
                        dim = len(probe_vec)
                    except Exception:
                        pass
                await self.async_client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=VectorParams(size=dim, distance=Distance.COSINE)
                )
            self._initialized = True
        except Exception as e:
            logger.warning(f"Gagal inisialisasi async collection {self.collection_name}: {e}")

    async def lookup(
        self,
        query: str,
        query_vector: Optional[List[float]] = None,
        source: Optional[str] = None,
        tenant_id: Optional[str] = None,
    ) -> Optional[Tuple[str, List[Dict[str, Any]], float, float]]:
        """Mencari jawaban tersimpan berdasarkan kemiripan semantik (Cosine Similarity >= threshold).
        Dilengkapi pengaman divergensi polaritas (Polarity Divergence Check) serta isolasi tenant/source.
        """
        if not self.enabled:
            return None

        # Kueri buntung (informasi terlalu sedikit) melewati cache
        if not is_cacheable_query(query):
            logger.info(f"Semantic Cache Lookup Skipped: Query '{query}' adalah kueri buntung / under-specified.")
            return None

        await self.ensure_initialized()

        start_time = time.perf_counter()
        if query_vector is None:
            query_vector = await asyncio.to_thread(self.embeddings.embed_query, query)

        # Bangun filter untuk isolasi cache jika parameter source/tenant_id ditentukan
        cache_filter = None
        filter_conditions = []
        if source:
            filter_conditions.append(FieldCondition(key="source_files", match=MatchValue(value=source)))
        if tenant_id:
            filter_conditions.append(FieldCondition(key="tenant_id", match=MatchValue(value=tenant_id)))
        if filter_conditions:
            cache_filter = Filter(must=filter_conditions)

        try:
            results = await self.async_client.query_points(
                collection_name=self.collection_name,
                query=query_vector,
                query_filter=cache_filter,
                limit=1,
                score_threshold=self.threshold
            )
        except Exception as e:
            logger.error(f"Error querying semantic cache: {e}")
            return None

        lookup_ms = round((time.perf_counter() - start_time) * 1000, 2)

        if results.points:
            top_point = results.points[0]
            score = float(top_point.score)
            payload = top_point.payload or {}
            cached_query = payload.get("query", "")

            # 0. TTL (murah) dicek lebih dulu sebelum guard yang lebih mahal
            cached_at = payload.get("cached_at", 0)
            if self.ttl_seconds and (time.time() - cached_at > self.ttl_seconds):
                logger.info(f"Semantic Cache TTL Expired ({round(time.time() - cached_at)}s > {self.ttl_seconds}s)")
                return None

            # 1. Pengecekan Divergensi Polaritas (Pengaman False Positive)
            if check_semantic_divergence(query, cached_query):
                logger.info(f"Semantic Cache Divergence: '{query}' bertentangan dengan '{cached_query}'. Cache HIT dibatalkan.")
                return None

            # 2. Pengecekan Kesesuaian Dimensi Target (Target Dimension Consistency Guard)
            answer = payload.get("answer", "")
            if not check_target_dimension_consistency(query, answer):
                logger.info(
                    f"Semantic Cache Dimension Mismatch: Query '{query}' tidak konsisten dengan dimensi jawaban '{answer}'. "
                    f"Cache HIT dibatalkan."
                )
                return None

            # 3. Pengecekan Entitas & Retensi Konten Dinamis (Dynamic Entity & Keyword Retention Check)
            is_valid, containment_ratio, missing = await asyncio.to_thread(
                self.taxonomy_service.check_entity_containment, query, cached_query
            )
            if not is_valid:
                logger.info(
                    f"Semantic Cache Subject Drop: '{query}' kehilangan entitas kunci {missing} dari '{cached_query}' "
                    f"(Containment: {containment_ratio:.2f}). Cache HIT dibatalkan."
                )
                return None

            sources = payload.get("sources", [])
            return answer, sources, score, lookup_ms

        return None

    async def store(
        self,
        query: str,
        answer: str,
        sources: List[Dict[str, Any]],
        query_vector: Optional[List[float]] = None,
        tenant_id: Optional[str] = None,
    ) -> None:
        """Menyimpan query, vektor embedding, dan jawaban ke Semantic Cache di Qdrant (Async)."""
        if not self.enabled:
            return

        # Cegah kueri buntung mencemari cache
        if not is_cacheable_query(query):
            logger.info(f"Semantic Cache Store Skipped: Query '{query}' densitas informasi terlalu rendah (under-specified).")
            return

        await self.ensure_initialized()

        if query_vector is None:
            query_vector = await asyncio.to_thread(self.embeddings.embed_query, query)

        point_id = str(uuid.uuid4())
        
        # Ekstrak daftar file sumber untuk invalidasi selektif
        source_files = list({
            s.get("metadata", {}).get("source")
            for s in sources
            if isinstance(s, dict) and s.get("metadata", {}).get("source")
        })

        try:
            await self.async_client.upsert(
                collection_name=self.collection_name,
                points=[
                    PointStruct(
                        id=point_id,
                        vector=query_vector,
                        payload={
                            "query": query,
                            "answer": answer,
                            "sources": sources,
                            "source_files": source_files,
                            "tenant_id": tenant_id,
                            "cached_at": time.time()
                        }
                    )
                ]
            )
        except Exception as e:
            logger.error(f"Gagal menyimpan ke semantic cache: {e}")

    async def invalidate_selective_or_all(
        self, source_names: Optional[List[str]] = None, tenant_id: Optional[str] = None
    ) -> int:
        """Membersihkan cache secara selektif jika source_names diberikan,
        atau reset total jika source_names kosong.
        Mencegah Cache Stampede (tidak menghapus semua cache saat hanya 1 dokumen diperbarui).
        """
        if not self.enabled:
            return 0
        try:
            exists = await self.async_client.collection_exists(self.collection_name)
            if not exists:
                return 0

            # Jika ada daftar sumber spesifik, hapus hanya poin yang terkait
            if source_names:
                for src in source_names:
                    must = [FieldCondition(key="source_files", match=MatchValue(value=src))]
                    if tenant_id:
                        must.append(FieldCondition(key="tenant_id", match=MatchValue(value=tenant_id)))
                    try:
                        await self.async_client.delete(
                            collection_name=self.collection_name,
                            points_selector=Filter(must=must),
                        )
                        logger.info(f"Selective cache invalidation for source: {src}")
                    except Exception as err:
                        logger.warning(f"Error selective invalidation on {src}: {err}")
                return len(source_names)

            # Jika tidak ada filter, baru lakukan reset total
            await self.async_client.delete_collection(self.collection_name)
            await self.async_client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(size=settings.EMBEDDING_DIMENSION, distance=Distance.COSINE)
            )
            self._initialized = True
            logger.info("Global Semantic Cache reset successfully.")
            return 1
        except Exception as e:
            logger.error(f"Gagal invalidate semantic cache: {e}")
        return 0

    async def invalidate_all(self) -> int:
        """Alias untuk reset total cache."""
        return await self.invalidate_selective_or_all(None)
