import asyncio

import pytest
from types import SimpleNamespace

from app.services.rag.score_fusion import ScoreFusionEngine, extract_entity_phrases


class SaturatedRanker:
    """Cross-encoder yang menjenuh: semua passage mendapat skor hampir sama."""

    def rerank(self, request):
        return [{"id": p["id"], "text": p["text"], "meta": p["meta"], "score": 0.9998} for p in request.passages]


def _doc(text):
    return SimpleNamespace(page_content=text, metadata={})


def test_entity_phrases_are_extracted_and_normalised():
    assert extract_entity_phrases("UMK Kabupaten Serang tahun 2026 berapa?") == ["kabupaten serang"]
    assert extract_entity_phrases("bandingkan Kota Depok dan Kab. Bogor") == ["kabupaten bogor", "kota depok"]
    assert extract_entity_phrases("berapa umk serang") == []


def test_exact_entity_phrase_breaks_ties_when_cross_encoder_saturates():
    docs = [
        _doc("NO: 34; KABUPATEN/KOTA: Kota Serang; UMK 2026 (Rp): 4,665,927.94"),
        _doc("NO: 35; KABUPATEN/KOTA: Kota Tangerang Selatan; UMK 2026 (Rp): 5,247,870.00"),
        _doc("NO: 31; KABUPATEN/KOTA: Kabupaten Serang; UMK 2026 (Rp): 5,178,521.19"),
    ]
    engine = ScoreFusionEngine(SaturatedRanker())
    ranked = asyncio.run(engine.rerank_and_fuse(docs, [], "UMK Kabupaten Serang tahun 2026 berapa?", False, 3))
    assert "Kabupaten Serang" in ranked[0]["text"]


@pytest.mark.asyncio
async def test_empty_candidate_pool_returns_empty_without_calling_ranker():
    """Tenant tanpa dokumen: pool kandidat kosong tidak boleh sampai ke FlashRank (error ONNX -> HTTP 500)."""
    from app.services.rag.score_fusion import ScoreFusionEngine

    class ExplodingRanker:
        def rerank(self, _req):
            raise AssertionError("ranker tidak boleh dipanggil untuk input kosong")

    engine = ScoreFusionEngine(ExplodingRanker())
    assert await engine.rerank_and_fuse([], [], "pertanyaan apa saja", is_broad=False, top_k=3) == []


def _run_guard(monkeypatch, backend, raw_score, dense=0.5):
    from app.core.config import settings
    from flashrank import RerankRequest  # noqa: F401

    monkeypatch.setattr(settings, "RERANKER_BACKEND", backend)

    class Ranker:
        def rerank(self, req):
            return [{"id": 0, "text": "Prosedur Pengajuan Cuti Lengkap: login HR Portal lalu pilih menu.", "meta": {}, "score": raw_score}]

    class Pt:
        score = dense
        payload = {"page_content": "Prosedur Pengajuan Cuti Lengkap: login HR Portal lalu pilih menu."}

    engine = ScoreFusionEngine(Ranker())
    out = asyncio.run(engine.rerank_and_fuse(
        [SimpleNamespace(page_content="Prosedur Pengajuan Cuti Lengkap: login HR Portal lalu pilih menu.", metadata={})],
        [Pt()], "dimana mengajukan cuti?", is_broad=False, top_k=3,
    ))
    return out[0]["score"]


def test_lexical_penalties_spare_confident_calibrated_reranker_but_not_flashrank(monkeypatch):
    # morfologi: 'mengajukan' != 'pengajuan' -> kecocokan leksikal lemah, penalti kecocokan-lemah berlaku
    confident = _run_guard(monkeypatch, "bge_onnx", 0.80)
    unsure = _run_guard(monkeypatch, "bge_onnx", 0.10)
    saturated = _run_guard(monkeypatch, "flashrank", 0.99)
    assert confident > 0.5                 # reranker terkalibrasi yakin -> tidak ditekan
    assert unsure <= 0.40                  # reranker tidak yakin -> tetap ditekan
    assert saturated <= 0.40               # FlashRank menjenuh ~1,0 -> penalti tetap berlaku
    assert confident > saturated + 0.15
