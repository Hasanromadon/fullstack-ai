"""Penguatan ingest: tolak data biner berekstensi teks, dan pertahankan hierarki heading docx."""
import io

import docx
import pytest
from fastapi import HTTPException

from app.services.document_parser import DocumentParserService
from app.services.rag.section_chunker import split_into_sections


def test_binary_data_with_text_extension_is_rejected():
    with pytest.raises(HTTPException) as exc:
        DocumentParserService.parse_bytes(bytes(range(256)) * 20, "bin.txt")
    assert exc.value.status_code == 400 and "biner" in exc.value.detail


def test_nul_bytes_in_markdown_are_rejected():
    with pytest.raises(HTTPException):
        DocumentParserService.parse_bytes(b"# Judul\n\x00\x00isi dokumen yang cukup panjang", "x.md")


def test_utf8_and_latin1_text_still_accepted():
    utf8, _ = DocumentParserService.parse_bytes("Kebijakan cuti: 12 hari — berlaku sejak 2026.".encode("utf-8"), "a.txt")
    latin, _ = DocumentParserService.parse_bytes("Kebijakan cuti: 12 hari, café résumé.".encode("latin-1"), "b.txt")
    assert "12 hari" in utf8[0].content and "12 hari" in latin[0].content


def _docx_bytes() -> bytes:
    d = docx.Document()
    d.add_heading("Kebijakan Perjalanan Dinas", 1)
    d.add_paragraph("Perjalanan dinas luar kota wajib disetujui atasan langsung minimal 5 hari kerja sebelum berangkat. " * 2)
    d.add_heading("Tarif Uang Harian", 2)
    d.add_paragraph("Staf menerima Rp 350.000 per hari untuk perjalanan luar kota dan manajer menerima Rp 550.000 per hari. " * 2)
    d.add_paragraph("Catatan biasa tanpa gaya heading.")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_docx_heading_styles_become_markdown_headings():
    items, _ = DocumentParserService.parse_bytes(_docx_bytes(), "perjalanan.docx")
    text = items[0].content
    assert "# Kebijakan Perjalanan Dinas" in text
    assert "## Tarif Uang Harian" in text
    assert "# Catatan biasa" not in text and "Catatan biasa tanpa gaya heading." in text


def test_docx_sections_carry_heading_path():
    items, _ = DocumentParserService.parse_bytes(_docx_bytes(), "perjalanan.docx")
    sections = split_into_sections(items[0].content)
    by_path = {path: body for path, body in sections}
    paths = list(by_path)
    assert any("Tarif Uang Harian" in p and "Kebijakan Perjalanan Dinas" in p for p in paths)
    tarif = next(body for p, body in sections if "Tarif Uang Harian" in p)
    assert "Rp 550.000" in tarif and "5 hari kerja" not in tarif


@pytest.mark.asyncio
async def test_short_deck_chunks_carry_cover_title():
    from app.api.deps import get_guardrail_service, get_taxonomy_service
    from app.schemas.rag import IngestRequest, DocumentItem
    from app.services.rag.ingestion_engine import DocumentIngestionEngine
    eng = DocumentIngestionEngine(get_guardrail_service(), get_taxonomy_service())
    docs = [
        DocumentItem(content="TWINING PROGRAM\nKABUPATEN GRESIK DENGAN KABUPATEN LUMAJANG\n\nSOP", metadata={"source": "dek.pdf", "page": 1}),
        DocumentItem(content="Kenapa SOP harus ada?\nSOP dibuat sebagai pedoman dan landasan hukum.", metadata={"source": "dek.pdf", "page": 2}),
    ]
    chunks, *_ = await eng.process_and_enrich_chunks_async(IngestRequest(documents=docs))
    body = [c for c in chunks if c.metadata.get("doc_scope") != "macro_summary"]
    p2 = [c for c in body if c.metadata.get("page") == 2][0]
    p1 = [c for c in body if c.metadata.get("page") == 1][0]
    assert "TWINING PROGRAM KABUPATEN GRESIK" in p2.page_content
    assert "Judul:" not in p1.page_content


@pytest.mark.asyncio
async def test_long_document_does_not_get_cover_title():
    from app.api.deps import get_guardrail_service, get_taxonomy_service
    from app.schemas.rag import IngestRequest, DocumentItem
    from app.services.rag.ingestion_engine import DocumentIngestionEngine
    eng = DocumentIngestionEngine(get_guardrail_service(), get_taxonomy_service())
    docs = [DocumentItem(content=("BUKU DUA\nPEDOMAN" if i == 1 else f"Isi halaman {i} tentang prosedur."), metadata={"source": "buku.pdf", "page": i}) for i in range(1, 40)]
    chunks, *_ = await eng.process_and_enrich_chunks_async(IngestRequest(documents=docs))
    assert not any("Judul:" in c.page_content for c in chunks)


def test_rotated_margin_chars_are_filtered():
    from app.services.table_extractor import _is_upright
    assert _is_upright({"object_type": "char", "upright": True})
    assert _is_upright({"object_type": "rect"})
    assert not _is_upright({"object_type": "char", "upright": False})


@pytest.mark.asyncio
async def test_sentence_like_first_page_is_not_a_cover_title():
    from app.api.deps import get_guardrail_service, get_taxonomy_service
    from app.schemas.rag import IngestRequest, DocumentItem
    from app.services.rag.ingestion_engine import DocumentIngestionEngine
    eng = DocumentIngestionEngine(get_guardrail_service(), get_taxonomy_service())
    docs = [
        DocumentItem(content="Pasal 12 Ketentuan Cuti Khusus: Karyawan berhak atas cuti menikah selama 3 hari kerja.", metadata={"source": "p.pdf", "page": 1}),
        DocumentItem(content="Pasal 13 Lembur dibayar sesuai ketentuan yang berlaku di perusahaan.", metadata={"source": "p.pdf", "page": 2}),
    ]
    chunks, *_ = await eng.process_and_enrich_chunks_async(IngestRequest(documents=docs))
    assert not any("Judul:" in c.page_content for c in chunks)
