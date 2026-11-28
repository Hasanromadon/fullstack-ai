"""Pembentukan respons satu giliran (turn) RAG yang dipakai bersama oleh eksekutor linear dan graph."""

import asyncio
import time
from typing import Any, List, Optional, Tuple

from app.schemas.common import LatencyBreakdown
from app.services.rag.answer_policy import is_refusal
from app.schemas.rag import RAGQualityMetrics, RAGQueryRequest, RAGQueryResponse, SourceDocument

ZERO_LLM_METRICS = RAGQualityMetrics(
    context_precision=1.0, groundedness_score=1.0, answer_relevance=1.0, citation_coverage=1.0, zero_llm_shield=True
)


async def finish_turn(
    service: Any,
    req: RAGQueryRequest,
    *,
    session_id: str,
    answer: str,
    start_total: float,
    sources: Optional[List[SourceDocument]] = None,
    remember_question: Optional[str] = None,
    cache_hit: bool = False,
    llm_ms: float = 0.0,
    metrics: Optional[RAGQualityMetrics] = None,
    user_id: Optional[str] = None,
    **latency_fields: Any,
) -> Tuple[RAGQueryResponse, LatencyBreakdown]:
    """Simpan interaksi (bila diminta), hitung metrik, dan bangun respons + rincian latensi."""
    sources = sources or []
    total_ms = round((time.perf_counter() - start_total) * 1000, 2)
    if remember_question is not None:
        await asyncio.to_thread(
            service.memory_service.add_interaction, session_id, remember_question, answer, tenant_id=req.tenant_id
        )
    if metrics is None:
        metrics = await asyncio.to_thread(
            service.evaluation_service.evaluate,
            question=req.question, answer=answer, sources=sources, cache_hit=cache_hit, llm_ms=llm_ms, total_ms=total_ms,
            refused=is_refusal(answer), retrieval_ms=latency_fields.get("retrieval_ms"), rerank_ms=latency_fields.get("rerank_ms"),
        )
    response = RAGQueryResponse(
        question=req.question, session_id=session_id, user_id=user_id, answer=answer,
        sources=sources, cache_hit=cache_hit, quality_metrics=metrics,
    )
    latency = LatencyBreakdown(cache_hit=cache_hit, llm_ms=llm_ms, total_ms=total_ms, **latency_fields)
    return response, latency
