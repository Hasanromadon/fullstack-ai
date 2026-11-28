"""Pengujian integrasi E2E Ingestion Engine dengan Contextual Retrieval Pattern."""

import pytest
from unittest.mock import AsyncMock, patch

from app.core.config import settings
from app.schemas.rag import IngestRequest, DocumentItem
from app.services.guardrail_service import EnterpriseGuardrailService
from app.services.taxonomy_service import TaxonomyService
from app.services.rag.ingestion_engine import DocumentIngestionEngine
from app.services.rag.contextual_generator import ContextualPrefixGenerator


@pytest.fixture
def mock_engine():
    guardrail = EnterpriseGuardrailService()
    taxonomy = TaxonomyService()
    return DocumentIngestionEngine(guardrail, taxonomy)


@pytest.mark.asyncio
async def test_contextual_ingestion_enabled_flow(mock_engine, monkeypatch: pytest.MonkeyPatch):
    """Memastikan alur ingestion menerapkan prefiks kontekstual pada teks naratif saat fitur aktif."""
    monkeypatch.setattr(settings, "CONTEXTUAL_PREFIX_ENABLED", True)

    narrative_doc = DocumentItem(
        content=(
            "Karyawan tetap berhak mengajukan reimbursement kacamata satu kali dalam setahun "
            "dengan melampirkan resep dokter spesialis mata dan struk pembayaran asli."
        ),
        metadata={"source": "kebijakan_kesehatan.pdf", "page": 3, "bab": "BAB III MANFAAT MEDIS"}
    )
    table_doc = DocumentItem(
        content="| Jenjang Jabatan | Plafon Lensa | Plafon Bingkai |\n|---|---|---|\n| Staff | 500.000 | 500.000 |",
        metadata={"source": "kebijakan_kesehatan.pdf", "page": 4, "contains_table": True}
    )

    req = IngestRequest(documents=[narrative_doc, table_doc])

    mock_prefix = "Klausul manfaat klaim kacamata tahunan karyawan tetap pada Kebijakan Kesehatan."
    with patch.object(
        mock_engine.contextual_generator,
        "generate_chunk_prefix",
        new_callable=AsyncMock
    ) as mock_gen:
        mock_gen.return_value = mock_prefix

        chunks, rejected, warnings, sources = await mock_engine.process_and_enrich_chunks_async(req)

        assert rejected == 0
        assert len(warnings) == 0
        assert "kebijakan_kesehatan.pdf" in sources

        # Cari chunk naratif
        narrative_chunks = [
            c for c in chunks
            if c.metadata.get("source") == "kebijakan_kesehatan.pdf"
            and not c.metadata.get("contains_table")
            and not c.metadata.get("is_document_summary")
        ]
        assert len(narrative_chunks) >= 1
        first_narrative = narrative_chunks[0]
        assert mock_prefix in first_narrative.page_content
        assert first_narrative.metadata.get("contextual_prefix_applied") is True
        assert first_narrative.metadata.get("contextual_prefix") == mock_prefix

        # Cari chunk tabel
        table_chunks = [
            c for c in chunks
            if c.metadata.get("contains_table") is True
        ]
        assert len(table_chunks) >= 1
        first_table = table_chunks[0]
        # Pastikan chunk tabel TIDAK disusupi narasi contextual prefix
        assert mock_prefix not in first_table.page_content
        assert first_table.metadata.get("contextual_prefix_applied") is False


@pytest.mark.asyncio
async def test_contextual_ingestion_disabled_flow(mock_engine, monkeypatch: pytest.MonkeyPatch):
    """Memastikan alur ingestion default (disabled) bekerja cepat tanpa menyentuh contextual generator."""
    monkeypatch.setattr(settings, "CONTEXTUAL_PREFIX_ENABLED", False)

    doc = DocumentItem(
        content="Kebijakan cuti tahunan diatur sesuai Undang-Undang Ketenagakerjaan yang berlaku di Indonesia.",
        metadata={"source": "sop_cuti.pdf", "page": 1}
    )
    req = IngestRequest(documents=[doc])

    with patch.object(
        mock_engine.contextual_generator,
        "generate_chunk_prefix",
        new_callable=AsyncMock
    ) as mock_gen:
        chunks, rejected, warnings, sources = await mock_engine.process_and_enrich_chunks_async(req)

        assert mock_gen.call_count == 0
        assert rejected == 0
        narrative_chunks = [c for c in chunks if not c.metadata.get("is_document_summary")]
        assert len(narrative_chunks) >= 1
        assert narrative_chunks[0].metadata.get("contextual_prefix_applied") is False


@pytest.mark.asyncio
async def test_contextual_ingestion_llm_failure_graceful_fallback(mock_engine, monkeypatch: pytest.MonkeyPatch):
    """Memastikan bila SLM/LLM gagal saat pembuatan prefix, proses ingestion tetap sukses dengan fallback statis."""
    monkeypatch.setattr(settings, "CONTEXTUAL_PREFIX_ENABLED", True)

    doc = DocumentItem(
        content="Prosedur penanganan insiden keamanan siber wajib dilaporkan ke tim IT Security dalam waktu 1 jam.",
        metadata={"source": "sop_cybersecurity.pdf", "page": 2}
    )
    req = IngestRequest(documents=[doc])

    with patch.object(
        mock_engine.contextual_generator,
        "generate_chunk_prefix",
        new_callable=AsyncMock
    ) as mock_gen:
        # Simulasikan kegagalan LLM (misal timeout atau error koneksi)
        mock_gen.return_value = None

        chunks, rejected, warnings, sources = await mock_engine.process_and_enrich_chunks_async(req)

        assert rejected == 0
        narrative_chunks = [c for c in chunks if not c.metadata.get("is_document_summary")]
        assert len(narrative_chunks) >= 1
        # Chunk tetap tersimpan rapi dengan header dasar
        assert "[sop_cybersecurity.pdf | Halaman 2]" in narrative_chunks[0].page_content
        assert narrative_chunks[0].metadata.get("contextual_prefix_applied") is False
