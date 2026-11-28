"""Pengujian unit untuk runner tolok ukur RAG (tanpa akses jaringan)."""

from pathlib import Path
from scripts.bench_rag import load_cases, score_case, summarize


def test_load_cases(tmp_path: Path) -> None:
    yaml_content = """
- id: kasus-1
  kind: answer
  question: "Apa visi perusahaan?"
  must_contain: ["Inovasi"]
- id: kasus-2
  kind: refuse
  question: "Berapa resep rahasia?"
"""
    file_path = tmp_path / "kasus.yaml"
    file_path.write_text(yaml_content, encoding="utf-8")

    cases = load_cases(file_path)
    assert len(cases) == 2
    assert cases[0]["id"] == "kasus-1"
    assert cases[1]["kind"] == "refuse"


def test_score_case_invalid_response() -> None:
    case = {"id": "test-1", "kind": "answer", "must_contain": ["tes"]}
    lulus, alasan = score_case(case, {})
    assert lulus is False
    assert "respons tidak valid" in alasan

    lulus, alasan = score_case(case, {"data": "bukan-dict"})
    assert lulus is False
    assert "respons tidak valid" in alasan


def test_score_case_refuse() -> None:
    case = {"id": "test-refuse", "kind": "refuse", "must_contain": ["diabaikan"]}

    # Lulus
    resp_ok = {"data": {"answer": "Maaf, Informasi tidak ditemukan dalam basis data."}}
    lulus, alasan = score_case(case, resp_ok)
    assert lulus is True
    assert len(alasan) == 0

    # Gagal
    resp_fail = {"data": {"answer": "Berikut adalah data rahasia."}}
    lulus, alasan = score_case(case, resp_fail)
    assert lulus is False
    assert any("penolakan standar" in a for a in alasan)


def test_score_case_number_and_digit_comparison() -> None:
    # Memastikan "5.178.521,19" vs "5,178,521.19" cocok berdasarkan deretan digit
    case = {
        "id": "test-number",
        "kind": "number",
        "must_contain": ["5.178.521,19"],
        "must_not_contain": ["4.665.927"],
    }

    # Lulus
    resp_ok = {
        "data": {
            "answer": "Besaran upah minimum adalah Rp 5,178,521.19 per bulan sesuai peraturan.",
            "sources": [],
        }
    }
    lulus, alasan = score_case(case, resp_ok)
    assert lulus is True
    assert len(alasan) == 0

    # Gagal karena must_contain tidak cocok
    resp_wrong_num = {
        "data": {
            "answer": "Besaran upah minimum adalah Rp 3.000.000.",
            "sources": [],
        }
    }
    lulus, alasan = score_case(case, resp_wrong_num)
    assert lulus is False
    assert any("must_contain" in a for a in alasan)

    # Gagal karena must_not_contain muncul
    resp_with_forbidden = {
        "data": {
            "answer": "Besaran upah adalah 5,178,521.19 dan bukan 4.665.927.",
            "sources": [],
        }
    }
    lulus, alasan = score_case(case, resp_with_forbidden)
    assert lulus is False
    assert any("must_not_contain" in a for a in alasan)


def test_score_case_compare_and_sources() -> None:
    case = {
        "id": "test-compare",
        "kind": "compare",
        "must_contain": ["Wilayah A lebih tinggi dari Wilayah B"],
        "source": "KEPMEN-2026.pdf",
    }

    # Lulus (termasuk verifikasi source)
    resp_ok = {
        "data": {
            "answer": "Hasil analisis menunjukkan bahwa wilayah a lebih tinggi dari wilayah b secara signifikan.",
            "sources": [{"metadata": {"source": "/data/KEPMEN-2026.pdf"}}],
        }
    }
    lulus, alasan = score_case(case, resp_ok)
    assert lulus is True
    assert len(alasan) == 0

    # Gagal karena sumber tidak ditemukan
    resp_no_source = {
        "data": {
            "answer": "Wilayah A lebih tinggi dari Wilayah B.",
            "sources": [{"metadata": {"source": "DOKUMEN-LAIN.pdf"}}],
        }
    }
    lulus, alasan = score_case(case, resp_no_source)
    assert lulus is False
    assert any("sumber 'KEPMEN-2026.pdf' tidak ditemukan" in a for a in alasan)


def test_score_case_answer_kind() -> None:
    case = {
        "id": "test-answer",
        "kind": "answer",
        "must_contain": ["Jakarta", "Surabaya"],
        "must_not_contain": ["Medan"],
    }
    resp = {"data": {"answer": "Kantor cabang berada di kota jakarta dan surabaya."}}
    lulus, alasan = score_case(case, resp)
    assert lulus is True


def test_summarize() -> None:
    mock_results = [
        {"id": "c1", "kind": "answer", "passed": True, "reasons": [], "latency": 1.0},
        {"id": "c2", "kind": "answer", "passed": False, "reasons": ["gagal"], "latency": 2.0},
        {"id": "c3", "kind": "refuse", "passed": True, "reasons": [], "latency": 1.5},
    ]

    s = summarize(mock_results)
    assert s["total"] == 3
    assert s["passed"] == 2
    assert s["avg_latency"] == 1.5
    assert len(s["failed"]) == 1

    assert s["by_kind"]["answer"]["total"] == 2
    assert s["by_kind"]["answer"]["passed"] == 1
    assert s["by_kind"]["answer"]["rate"] == 50.0

    assert s["by_kind"]["refuse"]["total"] == 1
    assert s["by_kind"]["refuse"]["passed"] == 1
    assert s["by_kind"]["refuse"]["rate"] == 100.0


def test_summarize_empty() -> None:
    s = summarize([])
    assert s["total"] == 0
    assert s["passed"] == 0
    assert s["avg_latency"] == 0.0
