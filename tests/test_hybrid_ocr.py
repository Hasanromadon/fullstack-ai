"""OCR hibrida untuk halaman scan yang membawa lapisan teks bawaan yang buruk."""
import pytest

from app.services import ocr_engine
from app.services.document_parser import DocumentParserService
from app.services.ocr_engine import Word, words_to_text


def _w(text, x0, top, h=20):
    return Word(text, x0, x0 + 10 * len(text), top, top + h, 0.9)


def test_words_to_text_groups_words_into_lines_in_reading_order():
    words = [_w("hari", 120, 102), _w("Kerja", 60, 100), _w("Baris", 10, 200), _w("1", 10, 100), _w("dua", 60, 198)]
    assert words_to_text(words) == "1 Kerja hari\nBaris dua"
    assert words_to_text([]) == ""


def test_token_similarity_detects_near_duplicates_and_differences():
    sim = DocumentParserService._token_similarity
    assert sim("cuti tahunan dua belas hari", "Cuti Tahunan dua belas hari") == 1.0
    assert sim("penerimaan permohonan informasi satu hari", "keja pennohonan infonnasi") < 0.2


def test_hybrid_text_added_only_when_ocr_differs_from_layer(monkeypatch):
    layer = "Menerima permohonan informasi I Hari Kerja dari pemohon"
    monkeypatch.setattr(ocr_engine, "ocr_pdf_page", lambda c, i: ([_w("Menerima", 0, 0), _w("permohonan", 90, 0), _w("informasi", 200, 0), _w("1", 300, 0), _w("Hari", 320, 0), _w("Kerja", 370, 0), _w("dari", 430, 0), _w("pemohon", 480, 0)], None))
    assert DocumentParserService._hybrid_ocr_text(b"", 0, layer) == ""  # hampir identik -> tidak digandakan

    monkeypatch.setattr(ocr_engine, "ocr_pdf_page", lambda c, i: ([_w("Berkas", 0, 0), _w("dikirim", 90, 0), _w("maksimal", 200, 0), _w("2", 300, 0), _w("hari", 320, 0)], None))
    added = DocumentParserService._hybrid_ocr_text(b"", 0, layer)
    assert "maksimal 2 hari" in added


def test_hybrid_ocr_failure_is_swallowed(monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("ocr down")

    monkeypatch.setattr(ocr_engine, "ocr_pdf_page", boom)
    assert DocumentParserService._hybrid_ocr_text(b"", 0, "teks lapisan") == ""


def test_hybrid_coverage_is_zero_when_disabled_or_broken(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "OCR_HYBRID_ENABLED", False)
    assert DocumentParserService._hybrid_coverage(b"%PDF", 3) == [0.0, 0.0, 0.0]
    monkeypatch.setattr(settings, "OCR_HYBRID_ENABLED", True)
    assert DocumentParserService._hybrid_coverage(b"bukan pdf", 2) == [0.0, 0.0]
