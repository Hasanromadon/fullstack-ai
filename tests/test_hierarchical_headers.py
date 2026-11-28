"""Pengujian unit Multi-Tier Hierarchical Header Fusion & Row Continuation di table_records.py."""

import pytest
from app.services.table_records import _Carry, rows_to_records


def test_single_tier_normal_header_unchanged():
    """Memastikan tabel 1 header konvensional tidak terpengaruh (backward compatibility)."""
    rows = [
        ["No", "Kota", "Gaji"],
        ["1", "Bandung", "4.000.000"],
        ["2", "Jakarta", "5.000.000"],
    ]
    records = rows_to_records(rows, _Carry())
    assert len(records) == 2
    assert records[0] == "No: 1; Kota: Bandung; Gaji: 4.000.000"
    assert records[1] == "No: 2; Kota: Jakarta; Gaji: 5.000.000"


def test_multi_tier_hierarchical_header_fusion():
    """Memastikan dua baris header bertingkat (SOP Pelaksana & Mutu Baku) digabung secara cerdas."""
    rows = [
        # Baris Header 1 (Parent)
        ["No", "AKTIVITAS", "PELAKSANA", None, None, "MUTU BAKU", None],
        # Baris Header 2 (Children sub-columns)
        [None, None, "Petugas", "Ka. Subag", "Kadis", "Waktu", "Output"],
        # Baris Data
        ["1", "Membuat draft SK", "[Aktif]", None, None, "30 Menit", "Draft SK"],
        ["2", "Pemeriksaan berkas", None, "[Aktif]", None, "15 Menit", "Paraf"],
        ["3", "Persetujuan final", None, None, "[Persetujuan]", "10 Menit", "SK Final"],
    ]
    carry = _Carry()
    records = rows_to_records(rows, carry)

    assert len(records) == 3

    # Verifikasi header komposit terbentuk sempurna
    assert "No: 1" in records[0]
    assert "AKTIVITAS: Membuat draft SK" in records[0]
    assert "PELAKSANA - Petugas: [Aktif]" in records[0]
    assert "MUTU BAKU - Waktu: 30 Menit" in records[0]
    assert "MUTU BAKU - Output: Draft SK" in records[0]

    assert "PELAKSANA - Ka. Subag: [Aktif]" in records[1]
    assert "PELAKSANA - Kadis: [Persetujuan]" in records[2]


def test_row_continuation_wrapped_lines_merger():
    """Memastikan baris pembungkus (multi-line text wrap) otomatis digabungkan ke aktivitas baris sebelumnya."""
    rows = [
        ["No", "Aktivitas", "Waktu", "Output"],
        ["1", "Menerima surat permohonan PNS dari instansi", "15 Menit", "Surat Masuk"],
        [None, "yang mengajukan cuti tahunan dan mencatat agenda", None, None],
        ["2", "Memeriksa sisa kuota cuti", "10 Menit", "Data Kuota"],
    ]
    records = rows_to_records(rows, _Carry())

    # Harus digabung menjadi 2 records, bukan 3 records
    assert len(records) == 2

    # Baris 1 memuat teks sambungannya
    assert "Menerima surat permohonan PNS dari instansi" in records[0]
    assert "yang mengajukan cuti tahunan dan mencatat agenda" in records[0]
    assert "Waktu: 15 Menit" in records[0]

    # Baris 2 tetap utuh
    assert "No: 2" in records[1]
    assert "Memeriksa sisa kuota cuti" in records[1]
