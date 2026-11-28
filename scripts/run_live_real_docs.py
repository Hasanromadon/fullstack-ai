"""Skrip Uji Coba Nyata End-to-End dengan Dokumen Asli (Live Execution).

Pemakaian: python scripts/run_live_real_docs.py <path_dokumen.pdf>
Alur: Ingest ke Qdrant -> Dense & Sparse Hybrid Retrieval -> FlashRank Rerank -> LLM Generation.
"""

import asyncio
import os
import sys
import time

# Pastikan root direktori terdaftar di sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.config import settings
from app.schemas.rag import IngestRequest, DocumentItem, RAGQueryRequest
from app.services.document_parser import DocumentParserService
from app.services.rag.orchestrator import RAGService
from app.services.cache_service import SemanticCacheService
from app.services.guardrail_service import EnterpriseGuardrailService
from app.services.memory_service import SessionMemoryService
from app.services.taxonomy_service import TaxonomyService
from app.services.evaluation_service import RAGEvaluationService
from app.services.query_rewriter import ContextualQueryRewriter


async def main():
    if len(sys.argv) != 2:
        print("Pemakaian: python scripts/run_live_real_docs.py <path_dokumen.pdf>")
        return
    pdf_path = sys.argv[1]
    if not os.path.exists(pdf_path):
        print(f"Berkas tidak ditemukan: {pdf_path}")
        return

    print("=" * 80)
    print("🚀 PENGUJIAN END-TO-END RAG DENGAN DOKUMEN ASLI")
    print(f"📄 Berkas: {os.path.basename(pdf_path)}")
    print(f"🤖 LLM Model: {settings.DEFAULT_MODEL} | Embedding: {settings.EMBEDDING_MODEL}")
    print("=" * 80)

    # 1. Ekstraksi Dokumen Asli
    print("\n[1/3] Mengekstrak dokumen asli...")
    start_parse = time.perf_counter()
    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()

    doc_items, _ = DocumentParserService().parse_bytes(pdf_bytes, filename=os.path.basename(pdf_path))
    parse_ms = (time.perf_counter() - start_parse) * 1000
    print(f"✓ Selesai mengekstrak {len(doc_items)} halaman dalam {parse_ms:.2f} ms")

    # 2. Inisialisasi Service & Ingest ke Qdrant
    print("\n[2/3] Mengindeks ke Qdrant Vector Store...")
    from app.api.deps import get_rag_service
    orchestrator = get_rag_service()

    await orchestrator.ensure_initialized()

    ingest_req = IngestRequest(documents=doc_items)
    ingest_res = await orchestrator.ingest_documents(ingest_req)
    print(f"✓ Berhasil mengindeks {ingest_res.total_ingested} chunk ke koleksi '{ingest_res.collection_name}' (Ditolak: {ingest_res.rejected_chunks})")

    # 3. Kueri Uji Coba Nyata
    queries = [
        "Aplikasi apa yang digunakan untuk memeriksa dan mengentri data usulan cuti ASN secara online, dan berapa waktu yang dibutuhkan?",
        "Berapa lama waktu yang dibutuhkan untuk mengarsip berkas permohonan cuti yang telah dientrikan di SiMaster?",
        "Dalam format apa usulan cuti ASN dikirimkan ke BKD dan berapa lama estimasi waktunya?",
        "Apa kualifikasi pelaksana minimal untuk petugas pengusulan cuti ASN?",
    ]

    print("\n[3/3] Menjalankan Kueri Pengujian...")
    for idx, q in enumerate(queries, 1):
        print("\n" + "-" * 80)
        print(f"❓ PERTANYAAN {idx}: {q}")
        print("-" * 80)

        query_req = RAGQueryRequest(question=q, top_k=4)
        response, latency = await orchestrator.query_rag(query_req)

        print(f"💡 JAWABAN AI:\n{response.answer}\n")
        print(f"⏱️  LATENSI BREAKDOWN:")
        print(f"   • Total Latensi: {latency.total_ms:.2f} ms")
        print(f"   • Cache Hit: {response.cache_hit}")
        print(f"📚 SUMBER DOKUMEN ({len(response.sources)} referensi):")
        for s in response.sources[:2]:
            snippet = s.content.replace('\n', ' ')[:140]
            src = s.metadata.get("source", "Dokumen")
            page = s.metadata.get("page", 1)
            score_str = f" | Score: {s.relevance_score:.2f}" if s.relevance_score else ""
            print(f"   - [{src} | Hal {page}{score_str}] {snippet}...")


if __name__ == "__main__":
    asyncio.run(main())
