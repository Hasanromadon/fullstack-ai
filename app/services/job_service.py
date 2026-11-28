import json
import logging
from datetime import datetime, timezone
from typing import Optional, Dict, Any
import redis
from arq import create_pool
from arq.connections import RedisSettings
from app.core.config import settings
from app.schemas.rag import IngestJobResponse, IngestJobStatus

logger = logging.getLogger(__name__)

class IngestionJobService:
    """Manajemen job ingest asinkron dan pengirim tugas ARQ."""

    def __init__(self, redis_url: Optional[str] = None):
        self.redis_url = redis_url or settings.REDIS_URL or "redis://localhost:6379/0"
        self.prefix = "ingest_job:"
        self.ttl = settings.INGESTION_JOB_TTL_SECONDS
        self._in_memory_jobs: Dict[str, IngestJobResponse] = {}
        self._redis_client: Optional[redis.Redis] = None
        self._arq_pool = None

        try:
            self._redis_client = redis.Redis.from_url(self.redis_url, decode_responses=True)
            self._redis_client.ping()
        except Exception as e:
            logger.warning(f"Redis tidak dapat dihubungi untuk JobService: {e}. Menggunakan in-memory fallback.")
            self._redis_client = None

    def _get_key(self, job_id: str) -> str:
        return f"{self.prefix}{job_id}"

    async def get_arq_pool(self):
        """Membuat atau menggunakan ulang ARQ Redis Pool."""
        if self._arq_pool is None:
            redis_settings = RedisSettings.from_dsn(self.redis_url)
            self._arq_pool = await create_pool(redis_settings)
        return self._arq_pool

    def create_job(self, job_id: str, filename: str) -> IngestJobResponse:
        """Membuat record job baru dengan status QUEUED."""
        now_iso = datetime.now(timezone.utc).isoformat()
        job = IngestJobResponse(
            job_id=job_id,
            filename=filename,
            status=IngestJobStatus.QUEUED,
            submitted_at=now_iso
        )

        self._in_memory_jobs[job_id] = job
        if self._redis_client:
            try:
                key = self._get_key(job_id)
                self._redis_client.set(key, job.model_dump_json(), ex=self.ttl)
            except Exception as e:
                logger.warning(f"Gagal menyimpan job di Redis: {e}")

        return job

    def update_job(self, job_id: str, **kwargs) -> Optional[IngestJobResponse]:
        """Memperbarui status atau metrik progress job."""
        job = self.get_job(job_id)
        if not job:
            return None

        job_dict = job.model_dump()
        job_dict.update(kwargs)
        updated_job = IngestJobResponse(**job_dict)

        self._in_memory_jobs[job_id] = updated_job
        if self._redis_client:
            try:
                key = self._get_key(job_id)
                self._redis_client.set(key, updated_job.model_dump_json(), ex=self.ttl)
            except Exception as e:
                logger.warning(f"Gagal memperbarui job di Redis: {e}")

        return updated_job

    def get_job(self, job_id: str) -> Optional[IngestJobResponse]:
        """Mengambil data status job dari Redis atau fallback memori."""
        if self._redis_client:
            try:
                key = self._get_key(job_id)
                raw = self._redis_client.get(key)
                if raw:
                    data = json.loads(raw)
                    return IngestJobResponse(**data)
            except Exception as e:
                logger.warning(f"Gagal membaca job dari Redis: {e}")

        return self._in_memory_jobs.get(job_id)

    async def dispatch_ingestion_task(
        self,
        job_id: str,
        file_path: str,
        filename: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> bool:
        """Mendaftarkan tugas pemrosesan dokumen ke antrean ARQ Redis."""
        try:
            pool = await self.get_arq_pool()
            await pool.enqueue_job(
                "process_document_job",
                job_id=job_id,
                file_path=file_path,
                filename=filename,
                metadata=metadata or {},
                _job_id=job_id
            )
            logger.info(f"Job {job_id} ({filename}) berhasil didaftarkan ke ARQ Queue.")
            return True
        except Exception as e:
            logger.error(f"Gagal mendispatch job ke ARQ: {e}. Mengalihkan ke fallback pemrosesan lokal.")
            return False
