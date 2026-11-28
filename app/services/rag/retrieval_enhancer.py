"""Retrieval Enhancer: Sub-Question Decomposition and HyDE (Hypothetical Document Embeddings)."""

import asyncio
import logging
from typing import Any, List, Optional, Tuple

from langchain_core.documents import Document

from app.core.config import settings
from app.services.rag.pipeline_state import detect_sub_queries
from app.core.tenant_scope import retrieval_scope

logger = logging.getLogger(__name__)


async def enhance_candidate_pool(
    service: Any,
    candidate_docs: List[Document],
    dense_points: List[Any],
    effective_query: str,
    candidate_k: int = 10,
    source: Optional[str] = None,
    tenant_id: Optional[str] = None,
    filters: Optional[dict] = None,
    profile_name: Optional[str] = None,
    sub_queries: Optional[List[str]] = None,
    use_hyde: bool = False,
) -> Tuple[List[Document], List[Any], Optional[str]]:
    """Memperluas kumpulan kandidat dokumen menggunakan Sub-Question Decomposition dan HyDE."""
    docs = list(candidate_docs)
    points = list(dense_points)
    seen_texts = {d.page_content for d in docs}
    generated_hypo_doc: Optional[str] = None
    scope = retrieval_scope({
        "source": source, "tenant_id": tenant_id, "filters": filters, "industry_profile": profile_name,
    })

    # 1. Sub-Question Decomposition Retrieval
    active_sub_queries = sub_queries if (sub_queries is not None and len(sub_queries) > 1) else detect_sub_queries(effective_query)
    if len(active_sub_queries) > 1:
        logger.info(f"Sub-Query Retrieval aktif: {active_sub_queries}")

        sub_vectors = await asyncio.to_thread(service.embeddings.embed_documents, active_sub_queries)

        async def _fetch_sub(sq: str, vec: List[float]):
            try:
                return await service.retriever.retrieve_candidates(
                    query_vector=vec, effective_query=sq, is_broad=False, candidate_k=candidate_k, **scope
                )
            except Exception as exc:
                logger.debug(f"Sub-query fetch failed for '{sq}': {exc}")
                return [], []

        sub_results = await asyncio.gather(*[_fetch_sub(sq, v) for sq, v in zip(active_sub_queries, sub_vectors)])
        for s_docs, s_points in sub_results:
            for doc in s_docs:
                if doc.page_content not in seen_texts:
                    seen_texts.add(doc.page_content)
                    docs.append(doc)
            points.extend(s_points)

    # 2. HyDE (Hypothetical Document Embeddings)
    should_run_hyde = use_hyde or getattr(settings, "HYDE_ENABLED", False)
    if should_run_hyde and hasattr(service, "query_rewriter"):
        try:
            hypo_doc = await service.query_rewriter.generate_hypothetical_document(effective_query)
            if hypo_doc and len(hypo_doc.strip()) > 15:
                logger.info(f"HyDE passage dihasilkan: {hypo_doc[:80]}...")
                hypo_vec = await asyncio.to_thread(service.embeddings.embed_query, hypo_doc)
                h_docs, h_points = await service.retriever.retrieve_candidates(
                    query_vector=hypo_vec, effective_query=hypo_doc, is_broad=False, candidate_k=candidate_k, **scope
                )
                for doc in h_docs:
                    if doc.page_content not in seen_texts:
                        seen_texts.add(doc.page_content)
                        docs.append(doc)
                generated_hypo_doc = hypo_doc
                points.extend(h_points)
        except Exception as exc:
            logger.debug(f"HyDE expansion skipped or failed: {exc}")

    return docs, points, generated_hypo_doc
