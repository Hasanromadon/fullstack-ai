"""Test suite untuk Corrective RAG (CRAG) Evaluator dan Adaptive RAG Complexity Router."""

import pytest
from app.services.rag.crag_evaluator import (
    CRAGEvaluator,
    CRAGAction,
    evaluate_crag_retrieval,
    refine_crag_knowledge,
)
from app.services.rag.intent_router import (
    AdaptiveComplexityRouter,
    QueryComplexityTier,
    classify_query_complexity,
)
from app.services.rag.confidence_gate import assess_retrieval, evaluate_compound_confidence


def test_crag_tri_state_evaluation():
    """Menguji klasifikasi tri-state CRAG: CORRECT, AMBIGUOUS, INCORRECT."""
    evaluator = CRAGEvaluator(upper_threshold=0.45, lower_threshold=0.25)

    # 1. High confidence -> CORRECT
    res1, score1 = evaluator.evaluate_retrieval([{"text": "A", "score": 0.52}])
    assert res1 == CRAGAction.CORRECT
    assert score1 == 0.52

    # 2. Compound evidence -> CORRECT
    res2, score2 = evaluator.evaluate_retrieval([{"text": "A", "score": 0.39}, {"text": "B", "score": 0.35}])
    assert res2 == CRAGAction.CORRECT

    # 3. Moderate confidence -> AMBIGUOUS
    res3, score3 = evaluator.evaluate_retrieval([{"text": "A", "score": 0.32}])
    assert res3 == CRAGAction.AMBIGUOUS
    assert score3 == 0.32

    # 4. Low confidence -> INCORRECT
    res4, score4 = evaluator.evaluate_retrieval([{"text": "A", "score": 0.15}])
    assert res4 == CRAGAction.INCORRECT
    assert score4 == 0.15

    # 5. Empty docs -> INCORRECT
    res5, score5 = evaluator.evaluate_retrieval([])
    assert res5 == CRAGAction.INCORRECT
    assert score5 == 0.0


def test_crag_knowledge_refinement_table_strips():
    """Menguji pemurnian pengetahuan (Knowledge Refinement) pada tabel markdown ber-noise."""
    evaluator = CRAGEvaluator()
    table_text = (
        "| No | Entitas | Nilai |\n"
        "|---|---|---|\n"
        "| 1 | Kota Bekasi | Rp 5.999.443 |\n"
        "| 2 | Banjarnegara | Rp 2.327.813 |\n"
        "| 3 | Kabupaten Malang | Rp 3.000.000 |\n"
    )
    docs = [{"text": table_text, "score": 0.35}]

    refined, has_valid = evaluator.refine_knowledge_strips(docs, "Berapa UMK Kota Bekasi?")
    assert has_valid is True
    assert len(refined) == 1
    assert "Kota Bekasi" in refined[0]["text"]
    assert "Malang" not in refined[0]["text"]
    assert refined[0].get("crag_refined") is True


def test_crag_knowledge_refinement_narrative_strips():
    """Menguji dekomposisi kalimat (Sentence-level Knowledge Stripping) pada narasi ambigu."""
    evaluator = CRAGEvaluator()
    narrative_text = (
        "Rapat kerja Bappeda tahunan resmi dibuka pagi hari. "
        "Realisasi Belanja Operasi tahun 2024 mencapai Rp 76,22 Miliar. "
        "Setelah pemaparan, panitia membagikan konsumsi kepada undangan."
    )
    docs = [{"text": narrative_text, "score": 0.32}]

    refined, has_valid = evaluator.refine_knowledge_strips(docs, "Berapa Belanja Operasi?")
    assert has_valid is True
    assert "Belanja Operasi" in refined[0]["text"]
    assert "konsumsi" not in refined[0]["text"]
    assert refined[0].get("crag_refined") is True


def test_crag_clarification_message():
    """Menguji pembuatan pesan klarifikasi terarah saat bukti INCORRECT."""
    msg = CRAGEvaluator.generate_clarification_message(
        "Kapan jadwal pemilu?",
        ["DAFTAR-UMK-TAHUN-2026.pdf", "Laporan-Keuangan-Bappeda-2024.pdf"]
    )
    assert "tidak ditemukan secara meyakinkan" in msg
    assert "DAFTAR-UMK-TAHUN-2026.pdf" in msg
    assert "Laporan-Keuangan-Bappeda-2024.pdf" in msg


def test_adaptive_complexity_classification():
    """Menguji klasifikasi kompleksitas query Adaptive RAG (Tier 0, Tier 1, Tier 2)."""
    # Tier 0: Conversational
    assert classify_query_complexity("Terima kasih banyak ya mas") == QueryComplexityTier.TIER_0_CONVERSATIONAL
    assert classify_query_complexity("Halo selamat pagi") == QueryComplexityTier.TIER_0_CONVERSATIONAL

    # Tier 1: Direct factoid
    assert classify_query_complexity("Berapa UMK Kota Bekasi tahun 2026?") == QueryComplexityTier.TIER_1_DIRECT_FACTOID
    assert classify_query_complexity("What is the stock price of Adobe?") == QueryComplexityTier.TIER_1_DIRECT_FACTOID

    # Tier 2: Complex / Comparative / Superlative / Multi-Hop
    assert classify_query_complexity("Bandingkan UMK Kota Bekasi dengan Banjarnegara") == QueryComplexityTier.TIER_2_COMPLEX_MULTI_HOP
    assert classify_query_complexity("Daerah mana yang memiliki UMK tertinggi?") == QueryComplexityTier.TIER_2_COMPLEX_MULTI_HOP
    assert classify_query_complexity("Berapa total belanja operasi dan bagaimana perbandingannya?") == QueryComplexityTier.TIER_2_COMPLEX_MULTI_HOP
    assert classify_query_complexity("Berapa UMK Bekasi? Dan berapa UMK Karawang?") == QueryComplexityTier.TIER_2_COMPLEX_MULTI_HOP


def test_confidence_gate_crag_integration():
    """Menguji bahwa ambang batas confidence gate mengintegrasikan CRAG refinement."""
    # Ambigu (0.35) tapi strip tabel memuat fakta yang dicari -> di-refine dan diterima
    ambiguous_table = (
        "| Daerah | UMK |\n|---|---|\n"
        "| Kota Bekasi | Rp 5.999.443 |\n"
        "| Klaten | Rp 2.200.000 |\n"
    )
    ranked = [{"text": ambiguous_table, "score": 0.35}]

    original_text = ranked[0]["text"]
    is_conf, score, refined = assess_retrieval(ranked, min_confidence=0.45, query="Berapa UMK Kota Bekasi?")
    assert is_conf is True
    assert "Kota Bekasi" in refined[0]["text"]
    assert "Klaten" not in refined[0]["text"]
    assert ranked[0]["text"] == original_text  # input tidak dimutasi
    assert evaluate_compound_confidence(ranked, min_confidence=0.45, query="Berapa UMK Kota Bekasi?")[0] is True
