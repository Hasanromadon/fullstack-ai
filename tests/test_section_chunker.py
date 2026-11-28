"""Unit test untuk pemotongan seksi dokumen dan proteksi judul yatim (orphan header protection)."""

import pytest
from app.services.rag.section_chunker import (
    is_header_line,
    protect_orphan_headers,
    extract_document_macro_identity,
)


def test_is_header_line():
    assert is_header_line("Pasal 14B") is True
    assert is_header_line("Pasal 1") is True
    assert is_header_line("BAB IIIA") is True
    assert is_header_line("Lampiran I") is True
    assert is_header_line("# Judul Utama") is True
    assert is_header_line("Dalam hal jasa pelayanan tidak diberikan") is False
    assert is_header_line("") is False


def test_protect_orphan_headers_rolls_over_header_to_next_split():
    splits = [
        "Bagian awal pasal 14A.\nPelayanan kepelabuhanan dilaksanakan secara digital.\n\nPasal 14B",
        "Dalam hal jasa pelayanan tidak diberikan, maka biaya dikembalikan dalam 7 hari.",
    ]

    fixed = protect_orphan_headers(splits)
    assert len(fixed) == 2

    # Split 0 tidak boleh lagi berakhir dengan Pasal 14B
    assert not fixed[0].endswith("Pasal 14B")
    assert fixed[0].endswith("Pelayanan kepelabuhanan dilaksanakan secara digital.")

    # Split 1 harus diawali dengan Pasal 14B
    assert fixed[1].startswith("Pasal 14B")
    assert "Dalam hal jasa pelayanan tidak diberikan" in fixed[1]


def test_protect_orphan_headers_no_op_when_not_orphaned():
    splits = [
        "Pasal 14A\nPelayanan kepelabuhanan dilaksanakan secara digital.",
        "Pasal 14B\nDalam hal jasa pelayanan tidak diberikan, maka pengembalian biaya...",
    ]
    fixed = protect_orphan_headers(splits)
    assert fixed == splits


def test_extract_document_macro_identity():
    sample_text = """
    PERATURAN KEPALA BADAN PENGUSAHAAN KAWASAN PERDAGANGAN BEBAS
    DAN PELABUHAN BEBAS BATAM NOMOR 16 TAHUN 2022
    TENTANG
    PERUBAHAN KEDUA ATAS SISTEM HOST-TO-HOST PEMBAYARAN JASA KEPELABUHANAN
    DENGAN RAHMAT TUHAN YANG MAHA ESA
    BAB I KETENTUAN UMUM
    Pasal 1
    BAB IIIA KETENTUAN LAIN-LAIN
    Pasal 14A
    Pasal 14B
    LAMPIRAN I
    """

    ident = extract_document_macro_identity(sample_text, "contoh.pdf")
    assert "PERATURAN KEPALA" in ident["judul"]
    assert "NOMOR 16 TAHUN 2022" in ident["judul"]
    assert "PERUBAHAN KEDUA ATAS SISTEM HOST-TO-HOST" in ident["tentang"]
    assert "BAB I" in ident["babs"]
    assert "BAB IIIA" in ident["babs"]
    assert "Pasal 1" in ident["pasals"]
    assert "Pasal 14B" in ident["pasals"]
    assert ident["has_lampiran"] is True


def test_tentang_mid_sentence_does_not_swallow_document():
    from app.services.rag.section_chunker import extract_document_macro_identity
    text = ("Pendahuluan. Undang-Undang menyatakan tentang urusan air limbah. " + "isi panjang. " * 3000
            + "\nMenimbang bahwa sesuatu.")
    assert len(extract_document_macro_identity(text, "x.pdf")["tentang"]) <= 400


def test_tentang_regulation_header_still_extracted():
    from app.services.rag.section_chunker import extract_document_macro_identity
    text = "PERATURAN MENTERI NOMOR 5 TAHUN 2020\nTENTANG\nPENGELOLAAN AIR LIMBAH DOMESTIK\nDENGAN RAHMAT TUHAN\nMenimbang: a"
    ident = extract_document_macro_identity(text, "x.pdf")
    assert ident["tentang"] == "PENGELOLAAN AIR LIMBAH DOMESTIK"
    assert "NOMOR 5 TAHUN 2020" in ident["judul"]
