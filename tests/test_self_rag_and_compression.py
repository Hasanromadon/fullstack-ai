"""Test suite untuk Context Compressor dan Self-RAG Reflection Loop."""

import pytest
from unittest.mock import AsyncMock, patch

from app.services.rag.context_compressor import ContextCompressor, compress_context
from app.services.rag.self_rag import SelfRAGReflector, apply_self_rag_reflection


def test_context_compressor_table_pruning():
    """Menguji kompresi tabel markdown: header dipertahankan, baris relevan dipilih, baris noise dipangkas."""
    sample_table = (
        "| No | Kota / Kabupaten | UMK 2026 |\n"
        "|---|---|---|\n"
        "| 1 | Kota Bekasi | Rp 5.999.443 |\n"
        "| 2 | Kabupaten Karawang | Rp 5.800.000 |\n"
        "| 3 | Kabupaten Purwakarta | Rp 4.500.000 |\n"
        "| 4 | Kota Bandung | Rp 4.200.000 |\n"
        "| 5 | Kabupaten Cianjur | Rp 3.100.000 |\n"
        "| 6 | Kabupaten Sukabumi | Rp 3.300.000 |\n"
        "| 7 | Kabupaten Cirebon | Rp 2.500.000 |\n"
        "| 8 | Kabupaten Majalengka | Rp 2.400.000 |\n"
        "| 9 | Kabupaten Banjarnegara | Rp 2.327.813 |\n"
        "| 10 | Kabupaten Wonosobo | Rp 2.350.000 |\n"
    )

    compressor = ContextCompressor(min_length_to_compress=50, max_table_rows=3)
    compressed, ratio = compressor.compress_chunk(sample_table, "Berapa UMK Kota Bekasi?")

    # Header harus ada
    assert "| No | Kota / Kabupaten | UMK 2026 |" in compressed
    assert "|---|---|---|" in compressed
    # Baris Kota Bekasi harus ada
    assert "Kota Bekasi" in compressed
    assert "5.999.443" in compressed
    # Rasio kompresi harus lebih kecil dari 1.0 (noise dipangkas)
    assert ratio < 0.8
    assert "baris lainnya dipangkas" in compressed


def test_context_compressor_narrative_pruning():
    """Menguji kompresi narasi: kalimat inti dengan query tokens dan angka diprioritaskan."""
    sample_narrative = (
        "Bappeda Provinsi Jawa Barat menyelenggarakan rapat koordinasi pembangunan tahunan. "
        "Pertemuan ini dihadiri oleh seluruh pimpinan daerah dan perwakilan instansi terkait. "
        "Berdasarkan laporan keuangan auditan tahun 2024, Total Aset tercatat sebesar Rp 15.034.250.000. "
        "Acara kemudian dilanjutkan dengan sesi tanya jawab dan ramah tamah antar peserta rapat. "
        "Belanja operasi yang terealisasi sepanjang tahun tersebut mencapai Rp 76.220.100.000. "
        "Semua peserta menyepakati komitmen bersama untuk meningkatkan akuntabilitas publik di masa mendatang."
    )

    compressor = ContextCompressor(min_length_to_compress=100)
    compressed, ratio = compressor.compress_chunk(sample_narrative, "Berapa Total Aset dan Belanja Operasi?")

    # Harus memuat angka aset dan belanja operasi
    assert "15.034.250.000" in compressed
    assert "76.220.100.000" in compressed
    # Kalimat tidak relevan (ramah tamah, tanya jawab) harus tereliminasi
    assert "ramah tamah" not in compressed
    assert ratio < 0.8


def test_context_compressor_documents_helper():
    """Menguji helper global compress_context pada daftar dokumen."""
    docs = [
        {"id": "doc1", "text": "Singkat saja.", "score": 0.9},
        {
            "id": "doc2",
            "text": (
                "| Header A | Header B |\n|---|---|\n"
                "| Alpha | 100 |\n| Beta | 200 |\n| Gamma | 300 |\n"
                "| Delta | 400 |\n| Epsilon | 500 |\n| Zeta | 600 |\n"
            ),
            "score": 0.85,
        },
    ]
    res = compress_context(docs, "Alpha")
    assert len(res) == 2
    assert res[0]["text"] == "Singkat saja."
    assert "Alpha" in res[1]["text"]


def test_self_rag_audit_evaluation():
    """Menguji evaluasi grounding pada SelfRAGReflector."""
    reflector = SelfRAGReflector()
    context = ["UMK Kota Bekasi tahun 2026 adalah Rp 5.999.443."]

    # 1. Jawaban valid
    valid_ans = "Berdasarkan dokumen resmi, UMK Kota Bekasi ditetapkan sebesar Rp 5.999.443."
    u, m, warn = reflector.evaluate_and_format_audit(valid_ans, context)
    assert len(u) == 0
    assert len(m) == 0
    assert warn == ""

    # 2. Jawaban berhalusinasi angka (misal angka 9.999.999 tidak ada di dokumen)
    hallucinated_ans = "UMK Kota Bekasi ditetapkan sebesar Rp 9.999.999."
    u2, m2, warn2 = reflector.evaluate_and_format_audit(hallucinated_ans, context)
    assert "9999999" in u2
    assert "tidak ditemukan" in warn2


@pytest.mark.asyncio
async def test_self_rag_reflection_auto_correction():
    """Menguji eksekusi active reflection loop yang berhasil mengoreksi draft jawaban yang salah."""
    from langchain_core.language_models.fake_chat_models import FakeListChatModel

    reflector = SelfRAGReflector()
    context_str = "Tabel Resmi: UMK Kota Bekasi adalah Rp 5.999.443. UMK Banjarnegara adalah Rp 2.327.813."
    contexts = [context_str]

    # Draft jawaban awal salah (angka halusinasi 8.500.000)
    draft_bad = "UMK Kota Bekasi adalah Rp 8.500.000 per bulan."

    # Model mengoreksi dengan angka resmi dari konteks
    fake_llm = FakeListChatModel(responses=["UMK Kota Bekasi yang resmi ditetapkan adalah Rp 5.999.443."])

    with patch("app.services.rag.self_rag.get_chat_model", return_value=fake_llm):
        final_ans, was_corrected = await reflector.reflect_and_correct(
            draft_answer=draft_bad,
            context_str=context_str,
            contexts=contexts,
            question="Berapa UMK Kota Bekasi?",
        )

        assert was_corrected is True
        assert "5.999.443" in final_ans
        assert "8.500.000" not in final_ans


@pytest.mark.asyncio
async def test_self_rag_reflection_fallback_on_unresolvable_hallucination():
    """Menguji bahwa jika model tetap berhalusinasi setelah loop refleksi, jawaban ditolak secara aman."""
    from langchain_core.language_models.fake_chat_models import FakeListChatModel

    reflector = SelfRAGReflector()
    context_str = "Aset Bappeda adalah Rp 15.034.250.000."
    contexts = [context_str]

    # Draft awal salah
    draft_bad = "Nilai aset Bappeda adalah Rp 99.999.999.000."
    # Hasil refleksi tetap salah (masih angka halusinasi)
    fake_llm = FakeListChatModel(responses=["Nilai aset Bappeda adalah Rp 88.888.888.000."])

    with patch("app.services.rag.self_rag.get_chat_model", return_value=fake_llm):
        final_ans, was_corrected = await reflector.reflect_and_correct(
            draft_answer=draft_bad,
            context_str=context_str,
            contexts=contexts,
            question="Berapa aset Bappeda?",
            max_attempts=1,
        )

        assert was_corrected is False
        assert "Informasi tidak ditemukan" in final_ans
