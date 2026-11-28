"""Pengujian integrasi pipeline SOP Swimlane Table Parser pada gambar dan berkas riil."""

import os
import pytest
from app.services.document_parser import DocumentParserService
from app.services.table_records import _Carry, rows_to_records


def test_sop_swimlane_hierarchical_and_shape_pipeline():
    """Memastikan alur ekstraksi SOP swimlane menghasilkan catatan yang memetakan aktivitas ke peran pelaksana."""
    rows = [
        ["PELAKSANA", None, None, "MUTU BAKU", None],
        ["No", "AKTIVITAS", "Petugas", "Kadis", "Persyaratan", "Waktu", "Output"],
        ["1", "Membuat Surat Edaran Ijin Cuti ASN", "[Aktif]", None, "Surat edaran BKD", "30 Menit", "Surat Edaran"],
        ["2", "Persetujuan permohonan cuti oleh pimpinan", None, "[Persetujuan/Keputusan]", "Berkas Cuti", "15 Menit", "SK Cuti"],
    ]

    records = rows_to_records(rows, _Carry())

    assert len(records) == 2
    # Rekord baris 1
    assert "AKTIVITAS: Membuat Surat Edaran Ijin Cuti ASN" in records[0]
    assert "Petugas: [Aktif]" in records[0]
    assert "Waktu: 30 Menit" in records[0]
    assert "Output: Surat Edaran" in records[0]

    # Rekord baris 2
    assert "AKTIVITAS: Persetujuan permohonan cuti oleh pimpinan" in records[1]
    assert "Kadis: [Persetujuan/Keputusan]" in records[1]
    assert "Waktu: 15 Menit" in records[1]


def test_real_user_uploaded_sop_image_parsing():
    """Memastikan gambar asli SOP pengguna berhasil diparsing dan memuat peran pelaksana serta waktu."""
    img_path = os.environ.get("SOP_SAMPLE_IMAGE", "")
    if not img_path or not os.path.exists(img_path):
        pytest.skip("Atur SOP_SAMPLE_IMAGE ke gambar SOP untuk menjalankan uji ini.")

    with open(img_path, "rb") as f:
        img_bytes = f.read()

    parser = DocumentParserService()
    docs, _ = parser.parse_bytes(img_bytes, filename="sop_cuti_user.png")

    assert len(docs) >= 1
    content = docs[0].content

    # Memastikan terdeteksi mode tabel OCR
    assert docs[0].metadata["contains_table"] is True
    assert docs[0].metadata["extraction_mode"] == "ocr_table_records"

    # Memastikan teks aktivitas utama terpetakan
    assert "Membuat Surat Edaran" in content
    assert "Waktu: 30 Menit" in content

    # Memastikan simbol visual pelaksana aktif terpetakan
    assert "[Aktif]" in content or "[Persetujuan/Keputusan]" in content
