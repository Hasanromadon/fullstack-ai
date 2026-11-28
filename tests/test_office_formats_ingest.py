"""Pengujian integrasi parser dokumen untuk format Office baru (DOCX, XLSX, PPTX, HTML)."""

import io
import pytest
from fastapi import HTTPException

import docx
import openpyxl
import pptx

from app.services.document_parser import DocumentParserService, ALLOWED_EXTENSIONS, OFFICE_EXTENSIONS


def _make_docx(text: str = "Isi kebijakan dokumen resmi perusahaan.") -> bytes:
    doc = docx.Document()
    doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _make_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Rekap"
    ws.append(["Kode", "Nama Barang", "Harga"])
    ws.append(["BRG01", "Laptop Core i7", 15000000])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_pptx() -> bytes:
    prs = pptx.Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Presentasi Bisnis"
    slide.placeholders[1].text = "Ringkasan Eksekutif 2026"
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _make_html() -> bytes:
    html_text = """<!DOCTYPE html>
    <html>
    <head><title>Halaman Regulasi</title></head>
    <body>
        <p>Seluruh karyawan wajib mematuhi standar operasional.</p>
    </body>
    </html>"""
    return html_text.encode("utf-8")


def test_office_extensions_in_allowed():
    assert {".docx", ".xlsx", ".pptx", ".html", ".htm"}.issubset(ALLOWED_EXTENSIONS)
    assert OFFICE_EXTENSIONS == {".docx", ".xlsx", ".pptx", ".html", ".htm"}


def test_macro_and_legacy_extensions_rejected():
    for bad_ext in ("file.docm", "data.xlsm", "slide.pptm", "old.doc", "old.xls", "old.ppt"):
        with pytest.raises(HTTPException) as exc_info:
            DocumentParserService.parse_bytes(b"dummy data", bad_ext)
        assert exc_info.value.status_code == 400
        assert "tidak didukung" in exc_info.value.detail.lower()


def test_parse_docx_success():
    data = _make_docx("Dokumen Pedoman Karyawan Tahun 2026.")
    items, safe_name = DocumentParserService.parse_bytes(data, "Pedoman-2026.docx")
    assert safe_name == "Pedoman-2026.docx"
    assert len(items) == 1
    doc = items[0]
    assert "Dokumen Pedoman Karyawan Tahun 2026." in doc.content
    assert doc.metadata["source"] == "Pedoman-2026.docx"
    assert doc.metadata["file_type"] == "docx"
    assert doc.metadata["page"] == 1
    assert doc.metadata["total_pages"] == 1
    assert doc.metadata["section_label"] == "Dokumen"
    assert doc.metadata["contains_table"] is False
    assert doc.metadata["table_count"] == 0
    assert doc.metadata["truncated"] is False
    assert doc.metadata["extraction_mode"] == "docx_text"


def test_parse_docx_with_table():
    doc = docx.Document()
    doc.add_paragraph("Tabel Gaji:")
    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Golongan"
    tbl.cell(0, 1).text = "Gaji Pokok"
    tbl.cell(1, 0).text = "Golongan IV"
    tbl.cell(1, 1).text = "10.000.000"
    buf = io.BytesIO()
    doc.save(buf)

    items, _ = DocumentParserService.parse_bytes(buf.getvalue(), "gaji.docx")
    assert len(items) == 1
    doc = items[0]
    assert doc.metadata["contains_table"] is True
    assert doc.metadata["table_count"] == 1
    assert doc.metadata["extraction_mode"] == "docx_records"


def test_parse_xlsx_success():
    data = _make_xlsx()
    items, safe_name = DocumentParserService.parse_bytes(data, "rekap_harga.xlsx")
    assert safe_name == "rekap_harga.xlsx"
    assert len(items) == 1
    doc = items[0]
    assert "Kode: BRG01; Nama Barang: Laptop Core i7; Harga: 15000000" in doc.content
    assert doc.metadata["source"] == "rekap_harga.xlsx"
    assert doc.metadata["file_type"] == "xlsx"
    assert doc.metadata["page"] == 1
    assert doc.metadata["total_pages"] == 1
    assert doc.metadata["section_label"] == "Sheet: Rekap"
    assert doc.metadata["contains_table"] is True
    assert doc.metadata["table_count"] == 1
    assert doc.metadata["truncated"] is False
    assert doc.metadata["extraction_mode"] == "xlsx_records"


def test_parse_pptx_success():
    data = _make_pptx()
    items, safe_name = DocumentParserService.parse_bytes(data, "pitch_deck.pptx")
    assert safe_name == "pitch_deck.pptx"
    assert len(items) == 1
    doc = items[0]
    assert "Presentasi Bisnis" in doc.content
    assert "Ringkasan Eksekutif 2026" in doc.content
    assert doc.metadata["source"] == "pitch_deck.pptx"
    assert doc.metadata["file_type"] == "pptx"
    assert doc.metadata["page"] == 1
    assert doc.metadata["total_pages"] == 1
    assert doc.metadata["section_label"] == "Slide 1"
    assert doc.metadata["truncated"] is False
    assert doc.metadata["extraction_mode"] == "pptx_text"


def test_parse_html_success():
    data = _make_html()
    items, safe_name = DocumentParserService.parse_bytes(data, "aturan.html")
    assert safe_name == "aturan.html"
    assert len(items) == 1
    doc = items[0]
    assert "Halaman Regulasi" in doc.content
    assert "Seluruh karyawan wajib mematuhi standar operasional." in doc.content
    assert doc.metadata["source"] == "aturan.html"
    assert doc.metadata["file_type"] == "html"
    assert doc.metadata["page"] == 1
    assert doc.metadata["total_pages"] == 1
    assert doc.metadata["section_label"] == "Dokumen"
    assert doc.metadata["extraction_mode"] == "html_text"


def test_parse_office_corrupted_file():
    with pytest.raises(HTTPException) as exc_info:
        DocumentParserService.parse_bytes(b"data korup", "dokumen.docx")
    assert exc_info.value.status_code == 400


def test_parse_office_empty_text():
    doc = docx.Document()
    buf = io.BytesIO()
    doc.save(buf)
    with pytest.raises(HTTPException) as exc_info:
        DocumentParserService.parse_bytes(buf.getvalue(), "kosong.docx")
    assert exc_info.value.status_code == 400
    assert "tidak ada konten teks" in exc_info.value.detail.lower()
