"""Inti harness benchmark: pencocokan bukti, validasi golden, ringkasan dengan ulangan, dan perbandingan baseline."""
import json
from pathlib import Path

import pytest

from app.services.rag.benchmark import (
    Question, compare, load_golden, match_evidence, score_question, summarize,
)

GOLDEN_DIR = Path(__file__).resolve().parent.parent / "benchmarks" / "golden"


@pytest.mark.parametrize("text,items,expected", [
    ("Suhu 1,09°C lebih tinggi", ["1.09"], True),                 # pemisah desimal beda gaya
    ("tarif Rp110.000,00", ["rp10.000", "10.000"], False),         # bukan substring dari angka lain
    ("tarif Rp10.000,00 (sepuluh ribu)", ["10.000"], True),        # nol desimal dibuang
    ("SiLPA Rp19,38 triliun", ["19,38", "19,37"], True),
    ("TER sebesar 0,50%", ["0,5%"], True),
    ("angka 14,00%", ["14%"], True),
    ("tarif 1,4%", ["14%"], False),                                # 1,4 bukan 14
    ("realisasi Rp1.867,87 triliun", ["1,867.87"], True),
    ("pada 2011 tercatat", ["11%"], False),                        # token angka, bukan substring
    ("kategori K/3 dengan 72 juta", ["k/3"], True),                # bukan angka murni: substring
    ("Pidana Tutupan", ["pidana tutupan"], True),
])
def test_match_evidence_numeric_and_text(text, items, expected):
    assert match_evidence(text, items) is expected


def test_load_golden_rejects_questions_without_evidence(tmp_path):
    bad = tmp_path / "g.json"
    bad.write_text(json.dumps({"name": "x", "docs": [], "questions": [{"q": "apa?"}]}))
    with pytest.raises(ValueError, match="bukti"):
        load_golden(bad)


def test_load_golden_accepts_ood_without_evidence(tmp_path):
    ok = tmp_path / "g.json"
    ok.write_text(json.dumps({"name": "x", "docs": ["a.pdf"], "questions": [{"q": "resep nasi goreng?", "ood": True}]}))
    g = load_golden(ok)
    assert g.questions[0].ood and g.docs == ["a.pdf"]


def test_score_question_separates_retrieval_from_answer():
    q = Question(q="berapa?", any=["11%"], doc="d")
    assert score_question(q, "tarif 11%", ["Pasal 7: sebesar 11% (sebelas persen)"], refused=False) == {"retrieval_ok": True, "answer_ok": True}
    assert score_question(q, "tarif 12%", ["Pasal 7: sebesar 11%"], refused=False) == {"retrieval_ok": True, "answer_ok": False}
    assert score_question(q, "tidak ditemukan", [], refused=True) == {"retrieval_ok": False, "answer_ok": False}
    # penolakan yang kebetulan menyebut angka tidak dihitung benar
    assert score_question(q, "11% tidak ditemukan", ["x 11%"], refused=True)["answer_ok"] is False


def test_score_question_ood_passes_on_refusal_or_no_sources():
    q = Question(q="resep?", ood=True)
    assert score_question(q, "Informasi tidak ditemukan", [], refused=True)["answer_ok"] is True
    assert score_question(q, "Berikut resepnya...", ["potongan"], refused=False)["answer_ok"] is False


def _run(*flags):
    return [{"retrieval_ok": r, "answer_ok": a, "ms": ms, "answer": "j", "n_src": 1} for r, a, ms in flags]


def test_summarize_counts_instability_and_groups_by_doc():
    qs = [Question("a", ["1"], "X"), Question("b", ["2"], "Y"), Question("o", [], "", ood=True)]
    runs = [_run((True, True, 100), (True, False, 200), (True, True, 50)),
            _run((True, True, 120), (True, True, 220), (True, True, 60)),
            _run((True, True, 110), (True, False, 210), (True, False, 70))]
    s = summarize(qs, runs)
    assert s["runs"] == 3
    assert s["overall"]["answers"] == pytest.approx(1 + 1 / 3, abs=0.01)      # "a" selalu benar, "b" benar 1 dari 3 run
    assert s["overall"]["n"] == 2 and s["overall"]["unstable"] == 1          # hanya "b" yang berubah antar-run
    assert s["by_doc"]["X"]["answers"] == 1 and s["by_doc"]["Y"]["unstable"] == 1
    assert s["ood"]["n"] == 1 and s["ood"]["refused"] == pytest.approx(2 / 3, abs=0.01)
    assert s["latency_ms"]["median"] == 110                                  # median dari 9 nilai: 50..220


def _summary(answers, ood_refused, n=10):
    pq = [{"q": f"q{i}", "doc": "d", "ood": False, "retrieval_rate": 1.0, "answer_rate": 1.0 if i < answers else 0.0,
           "unstable": False, "answers": [""], "n_src": [1]} for i in range(n)]
    return {"runs": 1, "overall": {"n": n, "retrieval": float(n), "answers": float(answers), "unstable": 0},
            "ood": {"n": 4, "refused": float(ood_refused)}, "by_doc": {}, "latency_ms": {"median": 100, "p90": 150}, "per_question": pq}


def test_compare_flags_real_regressions_but_tolerates_noise():
    base = _summary(8, 4)
    assert compare(base, _summary(7, 4))["regressions"] == []                  # turun 1: noise
    assert any("jawaban" in r for r in compare(base, _summary(5, 4))["regressions"])
    assert any("luar cakupan" in r for r in compare(base, _summary(8, 3))["regressions"])
    better = compare(base, _summary(10, 4))
    assert better["answers_delta"] == 2 and better["regressions"] == []
    assert {c["q"] for c in better["changes"]} == {"q8", "q9"}


@pytest.mark.parametrize("name,n_docs", [("old_tuned_gov_edu", 5), ("heldout_gov_en", 5), ("fresh_legal_tax", 3)])
def test_shipped_golden_sets_are_valid(name, n_docs):
    g = load_golden(GOLDEN_DIR / f"{name}.json")
    assert len(g.docs) == n_docs and len(g.questions) == 27
    assert len({q.q for q in g.questions}) == len(g.questions), "pertanyaan ganda"
    assert sum(q.ood for q in g.questions) == 4
