import asyncio
import os
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from arq.connections import RedisSettings
from app.core.config import settings
from app.schemas.rag import IngestRequest, IngestJobStatus
from app.services.document_parser import DocumentParserService
from app.services.job_service import IngestionJobService
from app.api.deps import get_rag_service

logger = logging.getLogger("ingestion_worker")

async def process_document_job(
    ctx: Dict[str, Any],
    job_id: str,
    file_path: str,
    filename: str,
    metadata: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Tugas asinkron ARQ untuk mengekstrak, memvalidasi keamanan, dan mengindeks dokumen ke Qdrant."""
    logger.info(f"🚀 [Worker] Memulai pemrosesan dokumen: job_id={job_id}, file={filename}")
    job_service: IngestionJobService = ctx.get("job_service") or IngestionJobService()
    rag_service = ctx.get("rag_service") or get_rag_service()

    # 1. Update status job ke PROCESSING
    await asyncio.to_thread(job_service.update_job, job_id, status=IngestJobStatus.PROCESSING)

    try:
        # 2. Ekstraksi teks dari file staging lokal
        # Parsing (OCR/tata letak) intensif CPU: jalankan di thread agar event loop tetap responsif
        doc_items, safe_name = await asyncio.to_thread(DocumentParserService.parse_local_file, file_path, filename)
        if metadata:
            for item in doc_items:
                item.metadata.update(metadata)

        # 3. Proses Ingest melalui RAG Pipeline (Chunking, Indirect Injection Guard, Qdrant Embedding)
        ingest_res = await rag_service.ingest_documents(IngestRequest(documents=doc_items))

        now_iso = datetime.now(timezone.utc).isoformat()
        await asyncio.to_thread(job_service.update_job, 
            job_id,
            status=IngestJobStatus.COMPLETED,
            completed_at=now_iso,
            total_chunks=ingest_res.total_ingested,
            rejected_chunks=ingest_res.rejected_chunks,
            security_warnings=ingest_res.security_warnings
        )
        logger.info(f"✅ [Worker] Selesai: {filename} diindeks ({ingest_res.total_ingested} chunk)")
        return {
            "success": True,
            "total_ingested": ingest_res.total_ingested,
            "rejected_chunks": ingest_res.rejected_chunks
        }

    except Exception as e:
        logger.error(f"❌ [Worker] Gagal memproses {filename}: {str(e)}", exc_info=True)
        now_iso = datetime.now(timezone.utc).isoformat()
        await asyncio.to_thread(job_service.update_job, 
            job_id,
            status=IngestJobStatus.FAILED,
            completed_at=now_iso,
            error_message=str(e)
        )
        return {"success": False, "error": str(e)}

    finally:
        # Hapus file staging untuk mencegah penumpukan disk
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
                logger.debug(f"File staging {file_path} berhasil dihapus.")
            except Exception as err:
                logger.warning(f"Gagal menghapus file staging {file_path}: {err}")


async def startup(ctx: Dict[str, Any]):
    """Hook inisialisasi worker saat container/proses dinyalakan."""
    logger.info("Initializing ARQ Ingestion Worker services...")
    ctx["job_service"] = IngestionJobService()
    ctx["rag_service"] = get_rag_service()
    await ctx["rag_service"].ensure_initialized()
    logger.info("ARQ Ingestion Worker READY to process queues.")


async def shutdown(ctx: Dict[str, Any]):
    """Hook pembersihan worker saat shutdown gracefully."""
    logger.info("Shutting down ARQ Ingestion Worker...")


class WorkerSettings:
    """Konfigurasi ARQ Worker CLI."""
    functions = [process_document_job]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL or "redis://localhost:6379/0")
    max_jobs = 10
    job_timeout = 300  # 5 menit per batch dokumen
    health_check_interval = 20  # detik; dibaca oleh `arq --check` pada healthcheck container
