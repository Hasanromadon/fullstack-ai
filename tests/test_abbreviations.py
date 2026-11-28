"""Singkatan otomatis: definisi diambil dari dokumen sendiri, lalu bentuk panjang/pendek ditempel ke potongan lain."""
import pytest

from app.services.rag.abbreviations import extract_abbreviations


def test_extracts_long_form_followed_by_abbreviation_in_parentheses():
    got = extract_abbreviations("Peserta didik wajib mengikuti Belajar Dari Rumah (BDR) pada waktu yang dijadwalkan.")
    assert got == {"BDR": "Belajar Dari Rumah"}


def test_extracts_abbreviation_followed_by_long_form_in_parentheses():
    assert extract_abbreviations("Sesuai BDR (Belajar Dari Rumah) selama pandemi.") == {"BDR": "Belajar Dari Rumah"}


def test_extracts_selanjutnya_disingkat_form_with_comma():
    text = "Pernyataan Umum Kapal, yang selanjutnya disingkat PUK, adalah dokumen yang diterbitkan Badan Usaha."
    assert extract_abbreviations(text) == {"PUK": "Pernyataan Umum Kapal"}


def test_slash_in_long_form_and_skipped_words():
    got = extract_abbreviations("Upah Minimum Kabupaten/Kota (UMK) ditetapkan gubernur; Badan Pengusahaan Kawasan Perdagangan Bebas (BP Batam).")
    assert got.get("UMK") == "Upah Minimum Kabupaten/Kota"


def test_parenthesis_that_is_not_an_abbreviation_is_ignored():
    text = "Tarif dasar (lihat lampiran) berlaku. Kota Bandung (KBX) dan tahun 2022 (TA) serta Rapat Kerja (BPS)."
    assert extract_abbreviations(text) == {}


def test_all_caps_selanjutnya_disebut_requires_acronym_shape():
    assert extract_abbreviations("Badan Pengusahaan Batam, untuk selanjutnya disebut Badan Pengusahaan Batam, adalah lembaga.") == {}


@pytest.mark.asyncio
async def test_chunks_using_only_abbreviation_get_long_form_in_header():
    from app.api.deps import get_guardrail_service, get_taxonomy_service
    from app.schemas.rag import DocumentItem, IngestRequest
    from app.services.rag.ingestion_engine import DocumentIngestionEngine
    eng = DocumentIngestionEngine(get_guardrail_service(), get_taxonomy_service())
    docs = [
        DocumentItem(content="Tata tertib\nPeserta didik wajib mengikuti Belajar Dari Rumah (BDR) pada waktu yang sudah dijadwalkan.", metadata={"source": "t.pptx", "page": 1}),
        DocumentItem(content="BDR tahun pelajaran 2021/2022 mulai tanggal 12 Juli 2021. Guru memastikan kehadiran.", metadata={"source": "t.pptx", "page": 2}),
        DocumentItem(content="Dalam pelaksanaan belajar dari rumah siswa wajib mengisi absensi setiap hari.", metadata={"source": "t.pptx", "page": 3}),
        DocumentItem(content="BDR dihentikan. Lain-lain.", metadata={"source": "lain.pptx", "page": 1}),
    ]
    chunks, *_ = await eng.process_and_enrich_chunks_async(IngestRequest(documents=docs))
    body = {c.metadata["source"] + str(c.metadata.get("page")): c.page_content for c in chunks if c.metadata.get("doc_scope") != "macro_summary"}
    assert "Singkatan: BDR = Belajar Dari Rumah" in body["t.pptx2"]
    assert "Singkatan: BDR = Belajar Dari Rumah" in body["t.pptx3"]          # hanya bentuk panjang, singkatan ditambahkan
    assert "Singkatan:" not in body["t.pptx1"]                               # definisi sudah memuat keduanya
    assert "Singkatan:" not in body["lain.pptx1"]                            # tidak bocor lintas dokumen
