"""Runner suite evaluasi sintetis RAG pipeline standar industri (Ragas/DeepEval)."""

import asyncio
from typing import Any, Dict, List

from app.schemas.rag import RAGQueryRequest

SYNTHETIC_BENCHMARK_CASES = [
    {"q": "apakah itu SDSN?", "category": "macro_identity", "is_ood": False},
    {"q": "berikan rangkuman lengkap dokumen SDSN", "category": "macro_summary", "is_ood": False},
    {"q": "apa ketentuan pasal 18 terkait bea meterai?", "category": "specific_legal_clause", "is_ood": False},
    {"q": "bagaimana cara memasak rendang daging sapi?", "category": "out_of_domain", "is_ood": True},
    {"q": "apa game rpg terbaik di playstation 5?", "category": "out_of_domain", "is_ood": True},
]


async def execute_synthetic_benchmark(rag_service: Any, eval_service: Any) -> Dict[str, Any]:
    """Menjalankan evaluasi sintetis standar industri pada pipeline RAG aktif."""
    results: List[Dict[str, Any]] = []

    for case in SYNTHETIC_BENCHMARK_CASES:
        req = RAGQueryRequest(question=case["q"], conversation_history=[])
        res, latency = await rag_service.query_rag_graph(req)
        metrics = await asyncio.to_thread(
            eval_service.evaluate,
            question=case["q"],
            answer=res.answer,
            sources=res.sources,
            cache_hit=latency.cache_hit,
            llm_ms=latency.llm_ms,
            total_ms=latency.total_ms,
        )
        passed = True
        if case["is_ood"] and not metrics.zero_llm_shield:
            passed = False
        if not case["is_ood"] and (metrics.context_precision < 0.35 or metrics.groundedness_score < 0.20):
            passed = False

        results.append({
            "question": case["q"],
            "category": case["category"],
            "passed": passed,
            "cache_hit": latency.cache_hit,
            "total_ms": latency.total_ms,
            "llm_ms": latency.llm_ms,
            "metrics": metrics.model_dump(),
        })

    passed_count = sum(1 for r in results if r["passed"])
    return {
        "total_cases": len(results),
        "passed_cases": passed_count,
        "pass_rate": round(passed_count / len(results), 4) if results else 0.0,
        "avg_latency_ms": round(sum(r["total_ms"] for r in results) / len(results), 2) if results else 0.0,
        "results": results,
    }
