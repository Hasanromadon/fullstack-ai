import asyncio
import logging
from typing import List, Tuple, Set, Any, Optional
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    Filter, FieldCondition, HasIdCondition, IsEmptyCondition, MatchAny, MatchText, MatchValue,
    PayloadField, Prefetch, FusionQuery, Fusion
)
from langchain_core.documents import Document
from libs.enterprise_guardrails.nlp.stopwords import extract_keywords as extract_content_keywords
from app.services.rag.score_fusion import extract_entity_phrases
from app.core.config import settings
from app.services.rag.sparse import encode_sparse
from app.services.rag.section_refs import extract_section_refs

logger = logging.getLogger(__name__)


async def _collection_has_sparse(
    async_client: AsyncQdrantClient,
    collection_name: str,
    sparse_vector_name: str
) -> bool:
    """Memeriksa apakah koleksi target memiliki konfigurasi sparse vector yang valid."""
    try:
        info = await async_client.get_collection(collection_name)
        sparse_cfg = getattr(info.config.params, "sparse_vectors", None)
        if sparse_cfg and sparse_vector_name in sparse_cfg:
            return True
    except Exception as e:
        logger.debug(f"Sparse vector check note on {collection_name}: {e}")
    return False


def _point_to_document(pt: Any) -> Optional[Document]:
    payload = pt.payload or {}
    content = payload.get("page_content") or payload.get("content", "")
    if not content:
        return None
    return Document(page_content=content, metadata=payload.get("metadata", {}))


def _merge_unique(target: List[Document], seen: Set[str], docs: List[Document]) -> None:
    for d in docs:
        norm = d.page_content.strip()
        if norm and norm not in seen:
            seen.add(norm)
            target.append(d)


class HybridRetriever:
    """Lapisan retrieval hibrida: dense, sparse (RRF), dan jangkar makro."""

    def __init__(self, async_client: AsyncQdrantClient, collection_name: str):
        self.async_client = async_client
        self.collection_name = collection_name
        self._has_sparse: Optional[bool] = None

    async def has_sparse_config(self) -> bool:
        if self._has_sparse is None:
            self._has_sparse = await _collection_has_sparse(
                self.async_client, self.collection_name, settings.SPARSE_VECTOR_NAME
            )
        return self._has_sparse

    @staticmethod
    def build_filter(
        source: Optional[str] = None,
        tenant_id: Optional[str] = None,
        filters: Optional[dict] = None,
    ) -> Optional[Filter]:
        """Menyusun Qdrant Filter berdasarkan metadata source, tenant_id, atau field kustom."""
        must_conditions = []
        if source:
            must_conditions.append(
                FieldCondition(key="metadata.source", match=MatchValue(value=source))
            )
        if tenant_id:
            must_conditions.append(
                FieldCondition(key="metadata.tenant_id", match=MatchValue(value=tenant_id))
            )
        if filters:
            for k, v in filters.items():
                if v is not None:
                    field_key = k if k.startswith("metadata.") else f"metadata.{k}"
                    must_conditions.append(
                        FieldCondition(key=field_key, match=MatchValue(value=v))
                    )
        if not must_conditions:
            return None
        return Filter(must=must_conditions)

    async def retrieve_candidates(
        self,
        query_vector: List[float],
        effective_query: str,
        is_broad: bool,
        candidate_k: int = 10,
        query_filter: Optional[Filter] = None,
        source: Optional[str] = None,
        tenant_id: Optional[str] = None,
        filters: Optional[dict] = None,
        profile_name: Optional[str] = None,
    ) -> Tuple[List[Document], List[Any]]:
        """Mengambil kandidat dokumen dengan dukungan Qdrant metadata pre-filtering (tenant_id, source, filters).
        
        Menggunakan native Qdrant RRF hybrid jika koleksi memiliki konfigurasi sparse vector,
        atau fallback ke dense + keyword scroll jika koleksi bertipe legacy dense-only.
        """
        active_filter = query_filter or self.build_filter(source=source, tenant_id=tenant_id, filters=filters)
        use_hybrid = settings.HYBRID_SPARSE_ENABLED and (await self.has_sparse_config())

        if use_hybrid:
            docs, points = await self._retrieve_hybrid(
                query_vector, effective_query, is_broad, candidate_k, query_filter=active_filter, profile_name=profile_name
            )
        else:
            docs, points = await self._retrieve_legacy(
                query_vector, effective_query, is_broad, candidate_k, query_filter=active_filter, profile_name=profile_name
            )
        return await self._add_referenced_sections(query_vector, effective_query, docs, points, active_filter)

    _MAX_REFERENCED_CHUNKS = 10

    async def _add_referenced_sections(
        self, query_vector: List[float], query: str, docs: List[Document], points: List[Any], query_filter: Optional[Filter]
    ) -> Tuple[List[Document], List[Any]]:
        """Pertanyaan yang menyebut "Pasal N": ambil potongan berlabel pasal itu langsung (embedding buta pada nomor)."""
        refs = extract_section_refs(query)
        if not refs:
            return docs, points
        flt = Filter(
            must=[FieldCondition(key="metadata.section_ref", match=MatchAny(any=refs))]
            + list(getattr(query_filter, "must", None) or []),
            should=getattr(query_filter, "should", None),
            must_not=getattr(query_filter, "must_not", None),
        )
        try:
            # Label yang sama bisa dimiliki banyak potongan dan dokumen ("Pasal 1" di setiap undang-undang, definisinya terpecah
            # puluhan potongan). Pilih yang paling cocok dengan pertanyaan di antara potongan berlabel itu: fusi dense + sparse
            # seperti retrieval utama (embedding buta pada potongan semacam ini, kata kunci tidak).
            if settings.HYBRID_SPARSE_ENABLED and await self.has_sparse_config():
                res = await self.async_client.query_points(
                    collection_name=self.collection_name,
                    prefetch=[
                        Prefetch(query=query_vector, filter=flt, limit=50),
                        Prefetch(query=encode_sparse(query), using=settings.SPARSE_VECTOR_NAME, filter=flt, limit=50),
                    ],
                    query=FusionQuery(fusion=Fusion.RRF), query_filter=flt, limit=self._MAX_REFERENCED_CHUNKS, with_payload=True,
                )
            else:
                res = await self.async_client.query_points(
                    collection_name=self.collection_name, query=query_vector, query_filter=flt,
                    limit=self._MAX_REFERENCED_CHUNKS, with_payload=True,
                )
            matches = list(res.points)
        except Exception as e:
            logger.debug(f"Section reference lookup skipped: {e}")
            return docs, points
        if not matches:
            return docs, points
        merged = list(docs)
        _merge_unique(merged, {d.page_content.strip() for d in merged}, [d for d in map(_point_to_document, matches) if d])
        known = {p.id for p in points}
        # skor RRF bukan cosine: lengkapi dengan cosine dense asli agar ScoreFusion tidak menganggapnya 0
        extra = await self._dense_scores_for(query_vector, [m.id for m in matches if m.id not in known], query_filter)
        return merged, list(points) + extra

    async def fetch_adjacent(self, meta: dict) -> List[Document]:
        """Potongan yang berurutan tepat sebelum/sesudah potongan bermetadata `meta` (halaman/seksi yang sama).

        Daftar, langkah, dan klausul sering terbelah di batas potongan: potongan yang cocok hanya memuat sebagian.
        Mengembalikan [] bila potongan tidak punya penanda urutan (indeks lama) atau bukan potongan isi biasa."""
        index, parent, source = meta.get("chunk_index"), meta.get("parent_doc_id"), meta.get("source")
        if not isinstance(index, int) or not parent or not source or meta.get("doc_scope") == "macro_summary":
            return []
        tenant = meta.get("tenant_id")
        must = [
            FieldCondition(key="metadata.source", match=MatchValue(value=source)),
            FieldCondition(key="metadata.parent_doc_id", match=MatchValue(value=parent)),
            FieldCondition(key="metadata.chunk_index", match=MatchAny(any=[index - 1, index + 1])),
            FieldCondition(key="metadata.tenant_id", match=MatchValue(value=tenant)) if tenant
            else IsEmptyCondition(is_empty=PayloadField(key="metadata.tenant_id")),
        ]
        try:
            points, _ = await self.async_client.scroll(
                collection_name=self.collection_name, scroll_filter=Filter(must=must), limit=4, with_payload=True
            )
        except Exception as e:
            logger.debug(f"Adjacent chunk lookup skipped: {e}")
            return []
        docs = [d for d in map(_point_to_document, points) if d and d.metadata.get("chunk_index") in (index - 1, index + 1)]
        return sorted(docs, key=lambda d: d.metadata["chunk_index"])

    async def _fetch_macro_candidates(self, query_filter: Optional[Filter]) -> List[Document]:
        """Mengambil kandidat ringkasan makro dokumen (doc_scope: macro_summary) secara netral dan agnostik."""
        docs: List[Document] = []
        try:
            must_conds = [FieldCondition(key="metadata.doc_scope", match=MatchValue(value="macro_summary"))]
            if query_filter and query_filter.must:
                must_conds.extend(query_filter.must)
            matches, _ = await self.async_client.scroll(
                collection_name=self.collection_name,
                scroll_filter=Filter(must=must_conds),
                limit=15
            )
            docs.extend(d for d in map(_point_to_document, matches) if d)
        except Exception as e:
            logger.debug(f"Macro summary scroll notice: {e}")
        return docs

    async def _retrieve_hybrid(
        self,
        query_vector: List[float],
        effective_query: str,
        is_broad: bool,
        candidate_k: int,
        query_filter: Optional[Filter] = None,
        profile_name: Optional[str] = None,
    ) -> Tuple[List[Document], List[Any]]:
        """Native Qdrant Hybrid Retrieval (Dense Vector + Sparse Term Frequency + RRF Fusion)."""
        sparse_vec = encode_sparse(effective_query)
        dense_limit = settings.HYBRID_DENSE_CANDIDATES
        sparse_limit = settings.HYBRID_SPARSE_CANDIDATES

        prefetches = [
            Prefetch(query=query_vector, filter=query_filter, limit=dense_limit),
            Prefetch(
                query=sparse_vec,
                using=settings.SPARSE_VECTOR_NAME,
                filter=query_filter,
                limit=sparse_limit
            )
        ]

        # RRF (kandidat) dan dense murni (skor cosine untuk ScoreFusion & Confidence Gate) berjalan paralel
        macro_task = self._fetch_macro_candidates(query_filter) if is_broad else asyncio.sleep(0, result=[])
        rrf_result, dense_points, macro_docs = await asyncio.gather(
            self.async_client.query_points(
                collection_name=self.collection_name,
                prefetch=prefetches,
                query=FusionQuery(fusion=Fusion.RRF),
                query_filter=query_filter,
                limit=candidate_k,
            ),
            self.async_client.query_points(
                collection_name=self.collection_name,
                query=query_vector,
                query_filter=query_filter,
                limit=candidate_k,
            ),
            macro_task,
        )

        candidate_docs: List[Document] = []
        seen_texts: Set[str] = set()
        _merge_unique(candidate_docs, seen_texts, [d for d in map(_point_to_document, rrf_result.points) if d])
        _merge_unique(candidate_docs, seen_texts, macro_docs)

        # Kandidat yang masuk lewat cabang sparse tapi di luar `candidate_k` teratas dense tidak punya skor cosine;
        # ScoreFusion akan menganggapnya 0 dan menjatuhkannya (~0,2/1,5 skor fusi). Lengkapi dengan cosine aslinya.
        scored = list(dense_points.points)
        known = {p.id for p in scored}
        missing = [p.id for p in rrf_result.points if p.id not in known]
        scored.extend(await self._dense_scores_for(query_vector, missing, query_filter))
        return candidate_docs, scored

    async def _dense_scores_for(
        self, query_vector: List[float], point_ids: List[Any], query_filter: Optional[Filter]
    ) -> List[Any]:
        """Skor cosine dense untuk titik tertentu (kueri berfilter ID, filter pemanggil tetap berlaku)."""
        if not point_ids:
            return []
        id_filter = Filter(
            must=[HasIdCondition(has_id=point_ids)] + list(getattr(query_filter, "must", None) or []),
            should=getattr(query_filter, "should", None),
            must_not=getattr(query_filter, "must_not", None),
        )
        try:
            res = await self.async_client.query_points(
                collection_name=self.collection_name,
                query=query_vector,
                query_filter=id_filter,
                limit=len(point_ids),
            )
            return list(res.points)
        except Exception as e:
            logger.debug(f"Dense score completion skipped: {e}")
            return []

    async def _retrieve_legacy(
        self,
        query_vector: List[float],
        effective_query: str,
        is_broad: bool,
        candidate_k: int,
        query_filter: Optional[Filter] = None,
        profile_name: Optional[str] = None,
    ) -> Tuple[List[Document], List[Any]]:
        """Legacy fallback: Concurrent Dense Vector Semantic Search + Full-Text Keyword Match."""
        search_queries = extract_entity_phrases(effective_query, profile_name=profile_name)[:5]
        search_kw = extract_content_keywords(effective_query)
        if search_kw and search_kw not in search_queries:
            search_queries.append(search_kw)
        for w in (search_kw or "").split():
            if len(w) >= 4 and w not in search_queries and len(search_queries) < 10:
                search_queries.append(w)

        async def _fetch_dense():
            return await self.async_client.query_points(
                collection_name=self.collection_name,
                query=query_vector,
                query_filter=query_filter,
                limit=candidate_k
            )

        async def _fetch_kw(text_query: str):
            try:
                must_conds = [FieldCondition(key="page_content", match=MatchText(text=text_query))]
                if query_filter and query_filter.must:
                    must_conds.extend(query_filter.must)
                matches, _ = await self.async_client.scroll(
                    collection_name=self.collection_name,
                    scroll_filter=Filter(must=must_conds),
                    limit=candidate_k
                )
                return matches
            except Exception as e:
                logger.debug(f"Keyword search scroll notice ({text_query}): {e}")
                return []

        async def _fetch_macro():
            if is_broad:
                return await self._fetch_macro_candidates(query_filter)
            return []

        # Eksekusi Branch A, Branch B, dan Branch C secara simultan (I/O Concurrency)
        tasks = [_fetch_dense(), _fetch_macro()] + [_fetch_kw(q) for q in search_queries]
        results = await asyncio.gather(*tasks)

        dense_points = results[0]
        macro_docs = results[1]
        kw_batches = results[2:]

        dense_docs = [d for d in map(_point_to_document, dense_points.points) if d]
        keyword_docs: List[Document] = []
        seen_kw: Set[str] = set()
        for batch in kw_batches:
            _merge_unique(keyword_docs, seen_kw, [d for d in map(_point_to_document, batch) if d])
        keyword_docs.extend(macro_docs)

        candidate_docs: List[Document] = []
        seen_texts: Set[str] = set()
        _merge_unique(candidate_docs, seen_texts, dense_docs + keyword_docs)

        return candidate_docs, dense_points.points
