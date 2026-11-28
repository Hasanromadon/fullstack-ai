"""Pengujian komprehensif ekstraktor CSV (app/services/office_extractors.py & document_parser.py)."""

import pytest
from fastapi import HTTPException
from app.services.office_extractors import extract_csv, _decode_csv_bytes, _detect_csv_delimiter
from app.services.document_parser import DocumentParserService


def test_extract_csv_standard_comma():
    """Menguji ekstraksi berkas CSV standar dengan pemisah koma."""
    raw = (
        "NIP,Nama,Jabatan,Gaji\n"
        "1001,Budi Santoso,Analis Kepegawaian,8500000\n"
        "1002,Siti Aminah,Pranata Komputer,9200000\n"
    ).encode("utf-8")

    parts = extract_csv(raw)
    assert len(parts) == 1
    part = parts[0]
    assert part.table_count == 1
    assert not part.truncated
    assert "NIP: 1001; Nama: Budi Santoso; Jabatan: Analis Kepegawaian; Gaji: 8500000" in part.text
    assert "NIP: 1002; Nama: Siti Aminah; Jabatan: Pranata Komputer; Gaji: 9200000" in part.text


def test_extract_csv_semicolon_excel_format():
    """Menguji CSV format regional Excel (pemisah titik koma ';')."""
    raw = (
        "Kode;Kategori;Kuota;Keterangan\n"
        "CT-01;Cuti Tahunan;12;Hak dasar pegawai\n"
        "CB-02;Cuti Besar;90;Masa kerja 5 tahun\n"
    ).encode("utf-8")

    parts = extract_csv(raw)
    assert len(parts) == 1
    part = parts[0]
    assert "Kode: CT-01; Kategori: Cuti Tahunan; Kuota: 12" in part.text
    assert "Kode: CB-02; Kategori: Cuti Besar; Kuota: 90" in part.text


def test_extract_csv_tab_separated():
    """Menguji TSV / tab-delimited data."""
    raw = (
        "ID\tWilayah\tUMK 2024\n"
        "1\tKota Bekasi\t5343430\n"
        "2\tKabupaten Karawang\t5257834\n"
    ).encode("utf-8")

    parts = extract_csv(raw)
    assert len(parts) == 1
    assert "ID: 1; Wilayah: Kota Bekasi; UMK 2024: 5343430" in parts[0].text
    assert "ID: 2; Wilayah: Kabupaten Karawang; UMK 2024: 5257834" in parts[0].text


def test_extract_csv_utf8_with_bom():
    """Menguji berkas CSV dengan header UTF-8 Byte Order Mark (BOM)."""
    raw = (
        "Provinsi,Status,UMR\n"
        "Jawa Barat,Aktif,5000000\n"
    ).encode("utf-8-sig")

    parts = extract_csv(raw)
    assert len(parts) == 1
    # BOM tidak boleh mengotori nama kolom pertama
    assert "Provinsi: Jawa Barat; Status: Aktif; UMR: 5000000" in parts[0].text
    assert "\ufeff" not in parts[0].text


def test_extract_csv_windows_1252_latin1():
    """Menguji berkas CSV dengan encoding Windows-1252/Latin-1 (karakter aksen)."""
    text = "Nama Karyawan,Departemen,Catatan\nJosé Arcadio,R&D,Performa istimewa: naïve bayes\n"
    raw = text.encode("windows-1252")

    decoded = _decode_csv_bytes(raw)
    assert "José" in decoded

    parts = extract_csv(raw)
    assert len(parts) == 1
    assert "José Arcadio" in parts[0].text


def test_extract_csv_empty_or_whitespace():
    """Menguji perlakuan terhadap CSV kosong atau hanya spasi."""
    assert extract_csv(b"") == []
    assert extract_csv(b"   \n\n  \t ") == []


def test_extract_csv_truncation_limit(monkeypatch):
    """Menguji proteksi batasan jumlah baris maksimum MAX_CSV_ROWS."""
    import app.services.office_extractors as oe

    monkeypatch.setattr(oe, "MAX_CSV_ROWS", 3)
    raw = (
        "No,Item\n"
        "1,Alpha\n"
        "2,Beta\n"
        "3,Gamma\n"
        "4,Delta\n"
    ).encode("utf-8")

    parts = extract_csv(raw)
    assert len(parts) == 1
    assert parts[0].truncated is True
    # Hanya baris 1 dan 2 yang diproses karena baris 0 adalah header dan limit = 3
    assert "No: 1; Item: Alpha" in parts[0].text
    assert "No: 2; Item: Beta" in parts[0].text
    assert "No: 4" not in parts[0].text


def test_document_parser_csv_integration():
    """Menguji integrasi penuh DocumentParserService.parse_bytes dengan berkas .csv."""
    csv_bytes = (
        "Jenis Izin,Durasi Hari,Dokumen Pendukung\n"
        "Cuti Sakit,3,Surat Dokter\n"
        "Cuti Melahirkan,90,Surat Keterangan Bidan\n"
    ).encode("utf-8")

    docs, filename = DocumentParserService.parse_bytes(csv_bytes, "data_cuti_asn.csv")
    assert filename == "data_cuti_asn.csv"
    assert len(docs) == 1

    doc = docs[0]
    assert doc.metadata["file_type"] == "csv"
    assert doc.metadata["contains_table"] is True
    assert doc.metadata["table_count"] == 1
    assert doc.metadata["extraction_mode"] == "csv_records"
    assert doc.metadata["section_label"] == "CSV Data"
    assert "Jenis Izin: Cuti Sakit; Durasi Hari: 3; Dokumen Pendukung: Surat Dokter" in doc.content


def test_document_parser_csv_empty_raises_400():
    """Menguji bahwa CSV tanpa konten yang dapat diekstrak memicu HTTPException 400."""
    with pytest.raises(HTTPException) as exc_info:
        DocumentParserService.parse_bytes(b",,,,\n,,,,\n", "empty.csv")
    assert exc_info.value.status_code == 400
