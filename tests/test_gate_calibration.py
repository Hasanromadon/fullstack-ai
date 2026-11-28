"""Kalibrasi gerbang: keputusan meniru assess_retrieval dan rekomendasi memilih pusat dataran."""
from app.services.rag.confidence_gate import assess_retrieval
from app.services.rag.gate_calibration import Record, decide, grid_search, outcome, recommend


def _doc(text, score):
    return {"text": text, "score": score, "meta": {}}


def _records():
    good = [Record(f"Berapa batas cuti nomor {i}?", False, ("12 hari",), [_doc("Cuti tahunan 12 hari per tahun karyawan.", 0.8)]) for i in range(4)]
    weak_good = [Record("Berapa uang makan dinas?", False, ("175.000",), [_doc("Uang makan dinas Rp 175.000 per hari.", 0.33)])]
    ood = [Record(f"Cara menanam padi variasi {i}?", True, (), [_doc("Dokumen tentang cuti karyawan tahunan.", 0.28)]) for i in range(3)]
    return good + weak_good + ood


def test_decide_matches_assess_retrieval():
    rec = _records()[0]
    for upper, lower in [(0.4, 0.25), (0.9, 0.25), (0.4, 0.9)]:
        expected, _, _ = assess_retrieval(rec.ranked, upper, query=rec.question) if lower == 0.25 else (None, None, None)
        got, _ = decide(rec, upper, lower)
        if expected is not None:
            assert got == expected
    assert decide(rec, 0.4, 0.25)[0] is True
    assert decide(rec, 0.95, 0.9)[0] is False


def test_grid_search_separates_weak_answer_from_out_of_domain_and_recommends_plateau_center():
    rows = grid_search(_records(), top_k=3)
    best = rows[0]
    assert best["hit"] == 1.0 and best["abstain"] == 1.0
    rec = recommend(rows, (0.40, 0.25))
    assert rec["best"]["balanced"] == 1.0 and rec["plateau_size"] >= 1
    assert rec["current"] is not None
    b = rec["best"]
    assert all(outcome(r, b["upper"], b["lower"], 3) for r in _records())  # rekomendasi benar untuk SEMUA pertanyaan


def test_crag_lower_threshold_defaults_follow_reranker_backend(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "CRAG_LOWER_THRESHOLD", None)
    monkeypatch.setattr(settings, "RERANKER_BACKEND", "flashrank")
    assert settings.resolved_crag_lower_threshold == 0.25
    monkeypatch.setattr(settings, "RERANKER_BACKEND", "bge_onnx")
    assert settings.resolved_crag_lower_threshold == 0.30
    monkeypatch.setattr(settings, "CRAG_LOWER_THRESHOLD", 0.42)
    assert settings.resolved_crag_lower_threshold == 0.42


def test_fused_weights_default_follow_reranker_backend_and_explicit_env_wins(monkeypatch):
    from app.core.config import settings

    for name in ("FUSED_WEIGHT_FLASHRANK", "FUSED_WEIGHT_DENSE", "FUSED_WEIGHT_LEXICAL"):
        monkeypatch.setattr(settings, name, None)
    monkeypatch.setattr(settings, "RERANKER_BACKEND", "flashrank")
    assert settings.resolved_fused_weights == (0.5, 0.3, 0.4)
    monkeypatch.setattr(settings, "RERANKER_BACKEND", "bge_onnx")
    assert settings.resolved_fused_weights == (1.0, 0.2, 0.3)
    monkeypatch.setattr(settings, "FUSED_WEIGHT_DENSE", 0.5)
    assert settings.resolved_fused_weights == (1.0, 0.5, 0.3)


def test_norm_equates_dash_variants():
    from app.services.rag.gate_calibration import _norm
    assert _norm("(2 – 5) tahun") == _norm("(2 - 5) tahun")
