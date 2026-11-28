import os
import uuid
import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.schemas.rag import IngestJobStatus
from app.services.job_service import IngestionJobService
from app.workers.ingestion_worker import process_document_job
from app.api.deps import get_rag_service

@pytest.mark.asyncio
async def test_async_job_service_lifecycle_in_memory_and_redis():
    """Memastikan IngestionJobService dapat membuat, memperbarui, dan membaca status job."""
    job_service = IngestionJobService()
    test_job_id = f"test-job-{uuid.uuid4().hex[:8]}"
    
    # 1. Create Job (QUEUED)
    job = job_service.create_job(test_job_id, "kebijakan_keuangan.pdf")
    assert job.job_id == test_job_id
    assert job.status == IngestJobStatus.QUEUED
    assert job.filename == "kebijakan_keuangan.pdf"

    # 2. Update Job (PROCESSING)
    updated = job_service.update_job(test_job_id, status=IngestJobStatus.PROCESSING)
    assert updated.status == IngestJobStatus.PROCESSING

    # 3. Complete Job
    completed = job_service.update_job(
        test_job_id,
        status=IngestJobStatus.COMPLETED,
        total_chunks=15,
        rejected_chunks=0
    )
    assert completed.status == IngestJobStatus.COMPLETED
    assert completed.total_chunks == 15

    # 4. Read back
    retrieved = job_service.get_job(test_job_id)
    assert retrieved is not None
    assert retrieved.job_id == test_job_id
    assert retrieved.status == IngestJobStatus.COMPLETED

@pytest.mark.asyncio
async def test_job_status_endpoint_returns_404_for_unknown_job():
    """Memastikan endpoint /ingest/jobs/{job_id} mengembalikan 404 jika job tidak ditemukan."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/api/v1/rag/ingest/jobs/job-unknown-999999")
        assert res.status_code == 404
        assert "tidak ditemukan" in res.json()["detail"]

@pytest.mark.asyncio
async def test_worker_process_document_job_execution():
    """Memastikan fungsi worker background mengekstrak, mengindeks dokumen, dan memperbarui status job."""
    job_service = IngestionJobService()
    rag_service = get_rag_service()
    await rag_service.ensure_initialized()

    test_job_id = f"job-worker-{uuid.uuid4().hex[:8]}"
    job_service.create_job(test_job_id, "aturan_cuti_spesial.md")

    # Buat file staging sementara
    staging_dir = "data/staging"
    os.makedirs(staging_dir, exist_ok=True)
    file_path = os.path.join(staging_dir, f"{test_job_id}_aturan_cuti_spesial.md")
    
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(
            "# Kebijakan Cuti Spesial\n\n"
            "Karyawan yang menikah berhak atas cuti berbayar selama 3 hari kerja berturut-turut."
        )

    ctx = {"job_service": job_service, "rag_service": rag_service}
    res = await process_document_job(
        ctx=ctx,
        job_id=test_job_id,
        file_path=file_path,
        filename="aturan_cuti_spesial.md",
        metadata={"source": "aturan_cuti_spesial.md"}
    )

    assert res["success"] is True
    assert res["total_ingested"] >= 1

    # Verifikasi status job di JobService menjadi COMPLETED
    job = job_service.get_job(test_job_id)
    assert job.status == IngestJobStatus.COMPLETED
    assert job.total_chunks >= 1

    # Verifikasi bahwa file staging telah dibersihkan
    assert not os.path.exists(file_path)
