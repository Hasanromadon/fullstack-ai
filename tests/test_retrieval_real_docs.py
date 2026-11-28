"""Golden set dokumen NYATA (PDF dari GOLDEN_REAL_DOCS_DIR, tidak disimpan di repo): mengukur Hit@k dan abstain pada koleksi sementara, tanpa LLM dan tanpa menyentuh koleksi live.

Dokumen ada di tests/golden/*.md (dua domain berbeda) dan pertanyaan di tests/golden/questions.json.
Set GOLDEN_REAL_DOCS_DIR ke folder berisi PDF publik (contoh: PMK 168/2023 PPh 21 TER, SOP Cuti ASN Disdik Jatim,
SOP Produksi/Pemasaran/PPID perusahaan beras; PPID adalah scan ber-OCR bernoise). Tanpa variabel itu test dilewati.
Baseline: kegagalan terbesar ada pada (1) tabel yang judul kategorinya kecil (TER B/C), (2) baris tabel scan, dan
(3) pertanyaan di luar domain yang lolos gerbang di korpus nyata (skor 0,56-0,71); jawaban akhir tetap ditolak oleh LLM.
Kategori: factual, short (query pendek), near_miss (hampir sama tapi jawabannya beda), out_of_domain.
Saat ambang gagal, laporan per kategori dicetak (pytest -s) agar perubahan ambang/aturan bisa dinilai dengan angka.
"""

import json
import os
import re
import uuid
from collections import defaultdict
from pathlib import Path

import pytest
from langchain_core.documents import Document
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import Distance, Modifier, SparseVectorParams, VectorParams

from app.core.config import settings
from app.schemas.rag import IngestRequest
from app.services.document_parser import DocumentParserService
from app.services.rag import collection_manager
from app.services.rag.confidence_gate import assess_retrieval, is_broad_query
from app.services.rag.orchestrator import RAGService
from app.services.rag.retrieval_enhancer import enhance_candidate_pool

GOLDEN_DIR = Path(__file__).parent / "golden"
from app.services.rag.gate_calibration import _norm  # noqa: E402

REAL_DIR = Path(os.environ.get("GOLDEN_REAL_DOCS_DIR", "/nonexistent"))
TOP_K = int(os.environ.get("GOLDEN_TOP_K", "2"))
# Baseline (2026-11-25, bge_onnx + OCR hibrida): top_k=2 dan 3 -> 26/26 (hit 20/20, abstain 6/6). Dengan FlashRank lebih rendah.
# Naikkan seiring perbaikan retrieval; jangan diturunkan tanpa alasan tertulis.
MIN_HIT_RATE = 0.70
MIN_ABSTAIN_RATE = 0.60


def _services_available() -> bool:
    import httpx

    try:
        return (
            httpx.get(f"{settings.QDRANT_URL}/collections", timeout=2).status_code == 200
            and httpx.get(f"{settings.OLLAMA_BASE_URL}/api/tags", timeout=2).status_code == 200
        )
    except Exception:
        return False


async def _answer_retrieval(rag: RAGService, question: str):
    vector = rag.embeddings.embed_query(question)
    broad = is_broad_query(question)
    candidates, dense = await rag.retriever.retrieve_candidates(
        query_vector=vector, effective_query=question, is_broad=broad, candidate_k=20,
    )
    candidates, dense, _ = await enhance_candidate_pool(
        service=rag, candidate_docs=candidates, dense_points=dense, effective_query=question,
        candidate_k=20, use_hyde=False,
    )
    ranked = await rag.score_fusion.rerank_and_fuse(
        candidate_docs=candidates, dense_points=dense, effective_query=question, is_broad=broad, top_k=TOP_K,
    )
    confident, score, ranked = assess_retrieval(ranked, settings.MIN_RAG_CONFIDENCE_THRESHOLD, query=question)
    return confident, score, ranked


@pytest.mark.asyncio
@pytest.mark.skipif(not _services_available() or not REAL_DIR.is_dir(), reason="Qdrant/Ollama atau GOLDEN_REAL_DOCS_DIR tidak tersedia")
async def test_real_docs_retrieval_and_abstention(monkeypatch):
    # Koleksi sementara tidak boleh terisi seed bawaan; cukup satu dokumen penampung netral.
    monkeypatch.setattr(
        collection_manager, "DEFAULT_CORPUS",
        [Document(page_content="Dokumen penampung kosong untuk inisialisasi koleksi.", metadata={"source": "_placeholder"})],
    )
    name = f"{settings.QDRANT_COLLECTION}_realdocs_{uuid.uuid4().hex[:8]}"
    cleanup = AsyncQdrantClient(url=settings.QDRANT_URL)
    rag = None
    try:
        await cleanup.create_collection(
            collection_name=name,
            vectors_config=VectorParams(size=settings.EMBEDDING_DIMENSION, distance=Distance.COSINE),
            sparse_vectors_config=(
                {settings.SPARSE_VECTOR_NAME: SparseVectorParams(modifier=Modifier.IDF)}
                if settings.HYBRID_SPARSE_ENABLED else None
            ),
        )
        rag = RAGService(collection_name=name)
        for md in sorted(p for p in REAL_DIR.iterdir() if p.suffix.lower() in (".pdf", ".docx", ".md", ".txt")):
            items, _ = DocumentParserService.parse_bytes(md.read_bytes(), md.name)
            await rag.ingest_documents(IngestRequest(documents=items))

        questions = json.loads((GOLDEN_DIR / "real_docs.json").read_text(encoding="utf-8"))
        by_cat = defaultdict(lambda: [0, 0])
        failures = []
        for case in questions:
            confident, score, ranked = await _answer_retrieval(rag, case["q"])
            if case.get("ood"):
                ok = not confident
            else:
                text = _norm(" ".join(r["text"] for r in ranked))
                ok = confident and any(_norm(s) in text for s in case["any"])
            by_cat[case["cat"]][0] += int(ok)
            by_cat[case["cat"]][1] += 1
            if not ok:
                failures.append(f"[{case['cat']}] {case['q']} -> confident={confident} score={score:.2f} top={[(r['meta'].get('source'), r['meta'].get('page')) for r in ranked]}")

        print("\n=== GOLDEN RETRIEVAL REPORT ===")
        for cat, (hit, total) in sorted(by_cat.items()):
            print(f"{cat:14s} {hit}/{total}")
        for line in failures:
            print("  GAGAL", line)

        answerable = [(h, t) for c, (h, t) in by_cat.items() if c != "out_of_domain"]
        hit_rate = sum(h for h, _ in answerable) / sum(t for _, t in answerable)
        ood_hit, ood_total = by_cat["out_of_domain"]
        assert hit_rate >= MIN_HIT_RATE, f"Hit@{TOP_K} {hit_rate:.2f} < {MIN_HIT_RATE}"
        assert ood_hit / ood_total >= MIN_ABSTAIN_RATE, f"abstain {ood_hit}/{ood_total} < {MIN_ABSTAIN_RATE}"
    finally:
        for col in (name, rag.cache_service.collection_name if rag else name):
            try:
                await cleanup.delete_collection(col)
            except Exception:
                pass
        await cleanup.close()
