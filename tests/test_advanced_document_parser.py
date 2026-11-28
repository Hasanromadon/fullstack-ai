import io
import pytest
from pypdf import PdfWriter
from app.services.document_parser import (
    DocumentParserService,
    TableExtractor,
    MultiModalVisionParser
)

def test_table_detection_and_markdown_conversion():
    raw_text = """
Daftar Plafon Asuransi Kesehatan Karyawan 2026:
No    Kategori Fasilitas    Batas Maksimal    Syarat Klaim
1     Rawat Jalan           Rp 5.000.000      Kuitansi Asli
2     Kacamata              Rp 1.500.000      Resep Dokter
3     Gigi & Mulut          Rp 2.000.000      Klinik Terdaftar

Catatan: Penggantian diproses maksimal 14 hari kerja.
"""
    formatted, has_table, count = TableExtractor.detect_and_format_tables(raw_text)
    assert has_table is True
    assert count == 1
    assert "| No | Kategori Fasilitas | Batas Maksimal | Syarat Klaim |" in formatted
    assert "| :--- | :--- | :--- | :--- |" in formatted
    assert "| 1 | Rawat Jalan | Rp 5.000.000 | Kuitansi Asli |" in formatted
    assert "| 2 | Kacamata | Rp 1.500.000 | Resep Dokter |" in formatted

def test_document_parser_txt_with_table():
    content = b"""
Jadwal Shift Operasional IT Support:
Shift    Jam Mulai    Jam Selesai    Kompensasi
Pagi     07:00        15:30          Uang Makan
Siang    15:00        23:30          Transport Malam
Malam    23:00        07:30          Uang Shift Penuh
"""
    docs, filename = DocumentParserService.parse_bytes(content, "jadwal_shift.txt")
    assert len(docs) == 1
    assert docs[0].metadata["contains_table"] is True
    assert docs[0].metadata["table_count"] == 1
    assert docs[0].metadata["extraction_mode"] == "table_markdown"
    assert "| Shift | Jam Mulai | Jam Selesai | Kompensasi |" in docs[0].content

def test_scanned_image_transcription_metadata():
    fake_img_bytes = b"GIF89a" + b"\x00" * 100
    res = MultiModalVisionParser.transcribe_scanned_image(fake_img_bytes, "receipt_123.png", page_idx=2)
    assert "DOKUMEN SCAN / GAMBAR RESMI TERDETEKSI - Halaman 2" in res
    assert "receipt_123.png" in res
    assert "Fingerprint:" in res

def test_pdf_with_table_layout_extraction():
    # Buat PDF sintetis sederhana dalam memori
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    
    # Simpan ke buffer byte
    pdf_buffer = io.BytesIO()
    writer.write(pdf_buffer)
    pdf_bytes = pdf_buffer.getvalue()

    # Halaman kosong tanpa teks atau gambar harus ditolak sesuai validasi keamanan
    with pytest.raises(Exception) as exc_info:
        DocumentParserService.parse_bytes(pdf_bytes, "empty.pdf")
    assert "Tidak ada konten teks" in str(exc_info.value.detail)
