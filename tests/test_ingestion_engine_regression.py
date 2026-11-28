import pytest
from app.core.config import settings
from app.schemas.rag import IngestRequest, DocumentItem
from app.services.guardrail_service import EnterpriseGuardrailService
from app.services.taxonomy_service import TaxonomyService
from app.services.rag.ingestion_engine import DocumentIngestionEngine

@pytest.mark.asyncio
async def test_ingestion_engine_with_source_metadata_no_nameerror(monkeypatch):
    """Memastikan dokumen dengan metadata 'source' tidak crash dengan NameError pada re.findall."""
    guardrail = EnterpriseGuardrailService()
    taxonomy = TaxonomyService()
    monkeypatch.setattr(settings, "CONTEXTUAL_PREFIX_ENABLED", False)
    monkeypatch.setattr(settings, "KNOWN_REGIONS", ["JAWA BARAT", "JAWA TENGAH"])
    engine = DocumentIngestionEngine(guardrail, taxonomy)

    sample_doc = DocumentItem(
        content="BAB I KETENTUAN UMUM\nPedoman penetapan upah minimum di wilayah JAWA BARAT dan JAWA TENGAH tahun 2026.",
        metadata={"source": "pedoman_upah.pdf", "page": 1}
    )
    req = IngestRequest(documents=[sample_doc])

    # Harus berjalan sukses tanpa NameError
    chunks, rejected, warnings, source_names = await engine.process_and_enrich_chunks_async(req)

    assert rejected == 0
    assert len(warnings) == 0
    assert "pedoman_upah.pdf" in source_names
    assert len(chunks) >= 2  # 1 chunk reguler + 1 chunk macro summary

    # Periksa chunk macro summary
    macro_chunks = [c for c in chunks if c.metadata.get("doc_scope") == "macro_summary"]
    assert len(macro_chunks) == 1
    assert "JAWA BARAT" in macro_chunks[0].page_content
    assert "JAWA TENGAH" in macro_chunks[0].page_content
    assert "BAB I" in macro_chunks[0].page_content
