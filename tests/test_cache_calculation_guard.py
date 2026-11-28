"""Jawaban hitung yang salah tidak boleh masuk semantic cache."""
from app.schemas.rag import SourceDocument
from app.services.rag.answer_policy import is_cacheable_answer

_TEXT = (
    "[DAFTAR-UMK.pdf | Halaman 1] Daftar UMK 2026: Kota Bekasi sebesar Rp 5.999.443,00; "
    "Kabupaten Karawang sebesar Rp 5.599.592,00; Kabupaten Bekasi sebesar Rp 5.517.204,00."
)
_SRC = [SourceDocument(content=_TEXT, metadata={"source": "DAFTAR-UMK.pdf"}, relevance_score=0.9)]
_Q = "Berapa selisih UMK Kota Bekasi dan Kabupaten Karawang?"


def test_correct_difference_is_cacheable():
    assert is_cacheable_answer("Selisihnya Rp399.851,00.", _SRC, query=_Q)


def test_wrong_difference_is_not_cacheable():
    assert not is_cacheable_answer("Selisihnya Rp5.999.442.", _SRC, query=_Q)


def test_non_calculation_query_unaffected():
    assert is_cacheable_answer("UMK Kota Bekasi Rp 5.999.443,00.", _SRC, query="Berapa UMK Kota Bekasi?")


def test_no_query_keeps_old_behaviour():
    assert is_cacheable_answer("apa saja", _SRC)
    assert not is_cacheable_answer("", _SRC)
