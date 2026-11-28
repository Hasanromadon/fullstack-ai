"""Pengujian unit ContextualPrefixGenerator (Anthropic Contextual Retrieval Pattern)."""

import pytest
import asyncio
from unittest.mock import AsyncMock, patch

from app.core.config import settings
from app.services.rag.contextual_generator import (
    ContextualPrefixGenerator,
    ANTHROPIC_CONTEXTUAL_SYSTEM_PROMPT,
)


def test_should_apply_contextual_prefix_narrative():
    """Memastikan teks naratif panjang diizinkan untuk contextual enrichment."""
    generator = ContextualPrefixGenerator()
    long_narrative = (
        "Setiap karyawan yang telah bekerja selama 12 bulan berhak atas cuti tahunan "
        "sebanyak 12 hari kerja dengan persetujuan atasan langsung dan departemen HR."
    )
    metadata = {"source": "SOP_HR.pdf", "page": 4}
    assert generator.should_apply_contextual_prefix(metadata, long_narrative) is True


def test_should_apply_contextual_prefix_table_bypass():
    """Memastikan data tabel, record tabular, dan ekstrak tabel otomatis dibypass."""
    generator = ContextualPrefixGenerator()
    table_text = "| Karyawan | Departemen | Plafon |\n|---|---|---|\n| Budi | IT | 2.500.000 |"

    # Kasus 1: Flag contains_table
    assert generator.should_apply_contextual_prefix({"contains_table": True}, "Teks apapun") is False

    # Kasus 2: Flag is_table_record
    assert generator.should_apply_contextual_prefix({"is_table_record": True}, "Teks apapun") is False

    # Kasus 3: Extraction mode xlsx_records
    assert generator.should_apply_contextual_prefix({"extraction_mode": "xlsx_records"}, "Teks apapun") is False

    # Kasus 4: Teks terdeteksi markdown table syntax
    assert generator.should_apply_contextual_prefix({}, table_text) is False

    # Kasus 5: Ringkasan makro dokumen
    assert generator.should_apply_contextual_prefix({"doc_scope": "macro_summary"}, "Teks makro...") is False


def test_should_apply_contextual_prefix_short_text():
    """Memastikan teks terlalu pendek (< 50 karakter) tidak diproses untuk hemat latency."""
    generator = ContextualPrefixGenerator()
    short_text = "Hanya satu kalimat pendek."
    assert generator.should_apply_contextual_prefix({}, short_text) is False


@pytest.mark.asyncio
async def test_generate_chunk_prefix_disabled(monkeypatch: pytest.MonkeyPatch):
    """Memastikan jika fitur dinonaktifkan (default), langsung return None tanpa memanggil LLM."""
    monkeypatch.setattr(settings, "CONTEXTUAL_PREFIX_ENABLED", False)
    generator = ContextualPrefixGenerator()

    result = await generator.generate_chunk_prefix(
        document_context="Dokumen SOP HRD 2026",
        chunk_text="Pengajuan cuti harus diajukan H-7 sebelum tanggal cuti.",
    )
    assert result is None


@pytest.mark.asyncio
async def test_generate_chunk_prefix_success(monkeypatch: pytest.MonkeyPatch):
    """Memastikan prefix berhasil diekstrak, dibersihkan dari label, dan dipotong sesuai batas token."""
    monkeypatch.setattr(settings, "CONTEXTUAL_PREFIX_ENABLED", True)
    monkeypatch.setattr(settings, "CONTEXTUAL_MAX_PREFIX_TOKENS", 10)

    generator = ContextualPrefixGenerator()

    mock_llm_response = "Konteks: Ini adalah klausul persyaratan cuti tahunan bagi karyawan tetap di kantor pusat Jakarta yang masih aktif bekerja."

    with patch("app.services.rag.contextual_generator.get_chat_model") as mock_get_chat:
        mock_chain = AsyncMock()
        mock_chain.ainvoke.return_value = mock_llm_response
        mock_get_chat.return_value.__or__.return_value = mock_chain

        prefix = await generator.generate_chunk_prefix(
            document_context="Buku Panduan Karyawan 2026",
            chunk_text="Karyawan berhak atas cuti 12 hari setelah 1 tahun masa kerja.",
        )

        assert prefix is not None
        assert "Konteks:" not in prefix
        # Memastikan dipotong tidak melebihi 10 kata + "..."
        words = prefix.replace("...", "").split()
        assert len(words) <= 10


@pytest.mark.asyncio
async def test_generate_chunk_prefix_timeout_fallback(monkeypatch: pytest.MonkeyPatch):
    """Memastikan timeout tertangani dengan fallback None (tanpa crash ingestion)."""
    monkeypatch.setattr(settings, "CONTEXTUAL_PREFIX_ENABLED", True)
    generator = ContextualPrefixGenerator(timeout_seconds=0.01)

    with patch("app.services.rag.contextual_generator.get_chat_model") as mock_get_chat:
        async def slow_invoke(*args, **kwargs):
            await asyncio.sleep(0.1)
            return "Prefix lambat"

        mock_chain = AsyncMock()
        mock_chain.ainvoke.side_effect = slow_invoke
        mock_get_chat.return_value.__or__.return_value = mock_chain

        prefix = await generator.generate_chunk_prefix(
            document_context="Dokumen Lambat",
            chunk_text="Isi chunk yang relevan tapi proses LLM terlalu lama.",
            timeout=0.01,
        )
        assert prefix is None


@pytest.mark.asyncio
async def test_generate_chunk_prefix_error_fallback(monkeypatch: pytest.MonkeyPatch):
    """Memastikan error exception dari LLM tertangani dengan fallback None."""
    monkeypatch.setattr(settings, "CONTEXTUAL_PREFIX_ENABLED", True)
    generator = ContextualPrefixGenerator()

    with patch("app.services.rag.contextual_generator.get_chat_model") as mock_get_chat:
        mock_chain = AsyncMock()
        mock_chain.ainvoke.side_effect = RuntimeError("Ollama connection failed")
        mock_get_chat.return_value.__or__.return_value = mock_chain

        prefix = await generator.generate_chunk_prefix(
            document_context="Dokumen Rusak",
            chunk_text="Isi chunk pengujian kegagalan koneksi LLM provider.",
        )
        assert prefix is None
