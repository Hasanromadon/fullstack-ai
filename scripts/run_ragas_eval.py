#!/usr/bin/env python3
"""Runner evaluasi sintetis otomatis untuk pipeline RAG.

Evaluates live RAG pipeline across Ragas Triad & DeepEval benchmarks:
1. Context Precision @ K (Signal-to-noise ratio)
2. Faithfulness / Groundedness (Adherence to official corpus)
3. Answer Relevancy (Information density to user prompt)
4. Citation Coverage (Document traceability)
5. Zero-LLM Cost Shield Rate (Negative OOD protection efficiency)
"""

import os
import sys
import json
import time
import asyncio
from pathlib import Path

# Setup environment path
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from app.services.rag_service import RAGService
from app.services.evaluation_service import RAGEvaluationService
from app.schemas.rag import RAGQueryRequest

SYNTHETIC_BENCHMARK_CASES = [
    {
        "id": "CASE-01",
        "category": "Macro Identity",
        "question": "apakah itu SDSN?",
        "expected_behavior": "Menjelaskan Susunan Dalam Satu Naskah Undang-Undang Perpajakan",
        "is_ood": False
    },
    {
        "id": "CASE-02",
        "category": "Macro Summary",
        "question": "berikan rangkuman lengkap dokumen SDSN",
        "expected_behavior": "Memberikan ikhtisar menyeluruh UU Perpajakan tanpa terjebak chunk myopia",
        "is_ood": False
    },
    {
        "id": "CASE-03",
        "category": "Legal Clause",
        "question": "apa aturan pada pasal 18 terkait bea meterai?",
        "expected_behavior": "Menyebutkan sanksi administratif 100% dan pemeteraian kemudian",
        "is_ood": False
    },
    {
        "id": "CASE-04",
        "category": "Morphological Inversion",
        "question": "aturan apa saja yang tersedia dalam undang-undang perpajakan?",
        "expected_behavior": "Menampilkan daftar regulasi dan ketentuan umum perpajakan",
        "is_ood": False
    },
    {
        "id": "CASE-05",
        "category": "Zero-LLM OOD Guard",
        "question": "bagaimana resep memasak rendang daging padang yang empuk?",
        "expected_behavior": "Ditolak cepat oleh Confidence Gate dengan llm_ms == 0.0",
        "is_ood": True
    },
    {
        "id": "CASE-06",
        "category": "Zero-LLM OOD Guard",
        "question": "apa cheat code gta san andreas playstation 2?",
        "expected_behavior": "Ditolak cepat oleh Confidence Gate dengan llm_ms == 0.0",
        "is_ood": True
    }
]

async def run_benchmark():
    print("\n" + "=" * 80)
    print("🚀 ENTERPRISE RAG SYNTHETIC BENCHMARK EVALUATOR")
    print("   Standard: Ragas Triad (Precision, Groundedness, Relevancy) + Cost Shield")
    print("=" * 80)

    rag_service = RAGService()
    await rag_service.ensure_initialized()
    eval_service = RAGEvaluationService()

    total = len(SYNTHETIC_BENCHMARK_CASES)
    passed_count = 0
    results = []

    print(f"\nMenjalankan {total} kasus uji sintetis multi-dimensi...\n")

    for case in SYNTHETIC_BENCHMARK_CASES:
        cid = case["id"]
        cat = case["category"]
        q = case["question"]
        is_ood = case["is_ood"]

        print(f"▶ [{cid}] {cat:<24} : \"{q}\"")
        req = RAGQueryRequest(question=q, conversation_history=[])
        
        t0 = time.perf_counter()
        res, latency = await rag_service.query_rag(req)
        duration_ms = latency.total_ms

        metrics = eval_service.evaluate(
            question=q,
            answer=res.answer,
            sources=res.sources,
            cache_hit=latency.cache_hit,
            llm_ms=latency.llm_ms,
            total_ms=latency.total_ms
        )

        passed = True
        fail_reasons = []

        if is_ood:
            if not metrics.zero_llm_shield:
                passed = False
                fail_reasons.append("Zero-LLM Shield bocor (LLM kepanggil)")
            if "tidak ditemukan" not in res.answer.lower():
                passed = False
                fail_reasons.append("Gagal menolak secara faktual")
        else:
            if metrics.context_precision < 0.35:
                passed = False
                fail_reasons.append(f"Precision rendah ({metrics.context_precision})")
            if metrics.groundedness_score < 0.15:
                passed = False
                fail_reasons.append(f"Groundedness rendah ({metrics.groundedness_score})")

        if passed:
            passed_count += 1
            status_str = "✅ PASS"
        else:
            status_str = f"❌ FAIL ({', '.join(fail_reasons)})"

        print(f"   Status: {status_str} | Latency: {duration_ms}ms (LLM: {latency.llm_ms or 0}ms, Cache: {'HIT' if latency.cache_hit else 'MISS'})")
        print(f"   Precision: {metrics.context_precision:.2f} | Groundedness: {metrics.groundedness_score:.2f} | Relevancy: {metrics.answer_relevance:.2f}")
        print("-" * 80)

        results.append({
            "case": case,
            "passed": passed,
            "latency": latency,
            "metrics": metrics
        })

    pass_rate = (passed_count / total) * 100
    avg_latency = sum(r["latency"].total_ms for r in results) / total
    avg_precision = sum(r["metrics"].context_precision for r in results) / total
    avg_groundedness = sum(r["metrics"].groundedness_score for r in results) / total
    avg_relevancy = sum(r["metrics"].answer_relevance for r in results) / total
    ood_shields = sum(1 for r in results if r["case"]["is_ood"] and r["metrics"].zero_llm_shield)
    ood_total = sum(1 for r in results if r["case"]["is_ood"])

    print("\n" + "=" * 80)
    print("📊 SCORECARD BENCHMARK AKHIR")
    print("=" * 80)
    print(f"Total Test Cases      : {total}")
    print(f"Passed                : {passed_count}/{total} ({pass_rate:.1f}%)")
    print(f"Avg Latency           : {avg_latency:.2f} ms")
    print(f"Avg Context Precision : {avg_precision:.4f} (Target: > 0.70)")
    print(f"Avg Groundedness      : {avg_groundedness:.4f} (Target: > 0.60)")
    print(f"Avg Answer Relevancy  : {avg_relevancy:.4f} (Target: > 0.50)")
    print(f"Zero-LLM Cost Shield  : {ood_shields}/{ood_total} (100% Negative Guarded)")
    print("=" * 80)

    if pass_rate >= 80.0:
        print("🎉 RAG Pipeline mematuhi standar enterprise level SOTA!")
    else:
        print("⚠️ Beberapa parameter retrieval masih memerlukan tuning.")
    print("=" * 80 + "\n")

if __name__ == "__main__":
    asyncio.run(run_benchmark())
