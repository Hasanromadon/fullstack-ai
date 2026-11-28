"""Ingest: chunking sadar struktur, dedup, ikhtisar generik, dan tenant pada unggahan file."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_job_service, get_rag_service, verify_api_key
from app.core.config import settings
from app.main import app
from app.schemas.rag import DocumentItem, IngestRequest
from app.services.guardrail_service import EnterpriseGuardrailService
from app.services.rag.ingestion_engine import DocumentIngestionEngine
from app.services.rag.section_chunker import collect_outline, split_into_sections
from app.services.taxonomy_service import TaxonomyService


def _engine(monkeypatch):
    monkeypatch.setattr(settings, "CONTEXTUAL_PREFIX_ENABLED", False)
    return DocumentIngestionEngine(EnterpriseGuardrailService(), TaxonomyService())


async def _chunks(engine, *items):
    req = IngestRequest(documents=[DocumentItem(content=c, metadata=m) for c, m in items])
    chunks, *_ = await engine.process_and_enrich_chunks_async(req)
    return chunks


def test_sections_carry_heading_path():
    text = "Intro.\n# Cuti\nIsi cuti.\n## Cuti Tahunan\n12 hari.\n# Bonus\nIsi bonus"
    paths = [p for p, _ in split_into_sections(text)]
    assert paths == ["", "Cuti", "Cuti > Cuti Tahunan", "Bonus"]
    assert collect_outline(text) == ["Cuti", "Cuti Tahunan", "Bonus"]


@pytest.mark.asyncio
async def test_chunks_do_not_cross_sections_and_carry_path(monkeypatch):
    body_a = "Karyawan berhak atas cuti tahunan dua belas hari kerja setelah satu tahun masa kerja. " * 3
    body_b = "Bonus kinerja dibayarkan setiap akhir tahun berdasarkan pencapaian target individu. " * 3
    doc = f"# Cuti\n{body_a}\n# Bonus\n{body_b}"
    chunks = await _chunks(_engine(monkeypatch), (doc, {"source": "p.md"}))
    body_chunks = [c for c in chunks if c.metadata.get("doc_scope") != "macro_summary"]
    assert len(body_chunks) == 2
    cuti = next(c for c in body_chunks if "cuti tahunan" in c.page_content)
    assert "bonus kinerja" not in cuti.page_content
    assert cuti.metadata["heading_path"] == "Cuti"
    assert "> Cuti]" in cuti.page_content.splitlines()[0]


@pytest.mark.asyncio
async def test_identical_chunks_are_deduplicated_per_source_and_tenant(monkeypatch):
    text = "Kebijakan kerja jarak jauh maksimal dua hari dalam seminggu dengan izin atasan langsung."
    engine = _engine(monkeypatch)
    same = await _chunks(engine, (text, {"source": "a.md"}), (text, {"source": "a.md"}))
    assert len([c for c in same if c.metadata.get("doc_scope") != "macro_summary"]) == 1
    other_tenant = await _chunks(
        engine, (text, {"source": "a.md", "tenant_id": "acme"}), (text, {"source": "a.md", "tenant_id": "globex"})
    )
    assert len([c for c in other_tenant if c.metadata.get("doc_scope") != "macro_summary"]) == 2


@pytest.mark.asyncio
async def test_overview_lists_generic_outline(monkeypatch):
    doc = "# Cuti\n" + "Isi cuti. " * 30 + "\n# Bonus\n" + "Isi bonus. " * 30
    chunks = await _chunks(_engine(monkeypatch), (doc, {"source": "p.md"}))
    overview = next(c for c in chunks if c.metadata.get("doc_scope") == "macro_summary")
    assert "Struktur Dokumen" in overview.page_content
    assert "Cuti" in overview.page_content and "Bonus" in overview.page_content


class _FakeJobs:
    def __init__(self):
        self.metadata = None

    def create_job(self, job_id, filename):
        return {"job_id": job_id, "filename": filename, "status": "QUEUED", "submitted_at": "2026-11-24T00:00:00+00:00"}

    async def dispatch_ingestion_task(self, job_id, file_path, filename, metadata=None):
        self.metadata = metadata
        import os
        os.remove(file_path)
        return True


@pytest.mark.asyncio
async def test_file_upload_passes_tenant_and_validates_it(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "INGESTION_STAGING_DIR", str(tmp_path))
    jobs = _FakeJobs()
    app.dependency_overrides[get_job_service] = lambda: jobs
    app.dependency_overrides[get_rag_service] = lambda: object()
    app.dependency_overrides[verify_api_key] = lambda: None
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            ok = await client.post(
                "/api/v1/rag/ingest/file",
                files={"file": ("a.md", b"# Judul\nIsi dokumen yang cukup panjang.", "text/markdown")},
                data={"tenant_id": "acme"},
            )
            assert ok.status_code == 202
            assert jobs.metadata["tenant_id"] == "acme"

            bad = await client.post(
                "/api/v1/rag/ingest/file",
                files={"file": ("a.md", b"# Judul\nIsi.", "text/markdown")},
                data={"tenant_id": "../x y"},
            )
            assert bad.status_code == 400

            big = await client.post(
                "/api/v1/rag/ingest/file",
                files={"file": ("big.md", b"x" * (10 * 1024 * 1024 + 1), "text/markdown")},
            )
            assert big.status_code == 413
    finally:
        app.dependency_overrides.clear()


def test_table_chunks_carry_leading_caption():
    """Judul tabel di awal halaman harus ikut ke setiap chunk baris tabel, bukan hanya chunk pertama."""
    import asyncio

    from app.schemas.rag import DocumentItem, IngestRequest
    from app.services.rag.ingestion_engine import DocumentIngestionEngine

    rows = "\n".join(f"No: {i}; Lapisan: {i}000001; Batas: {i}500000; Tarif: {i}{i},00%" for i in range(1, 40))
    content = f"TER C = PTKP : K/3 (72 juta)\n12\nwww.pajak.go.id\n\n{rows}"
    item = DocumentItem(content=content, metadata={"source": "pmk.pdf", "page": 12, "contains_table": True})

    class _Guard:
        def detect_prompt_injection(self, _text):
            return False, ""

    engine = DocumentIngestionEngine(_Guard(), taxonomy_service=None)
    chunks, _, _, _ = asyncio.run(engine.process_and_enrich_chunks_async(IngestRequest(documents=[item])))
    body = [c for c in chunks if c.metadata.get("doc_scope") != "macro_summary"]
    assert len(body) > 2
    assert all("TER C = PTKP : K/3 (72 juta)" in c.page_content for c in body)
    assert DocumentIngestionEngine._leading_caption("Paragraf biasa " * 30) == ""
    assert DocumentIngestionEngine._leading_caption("Judul Tabel\n1: a; b: c") == "Judul Tabel"
