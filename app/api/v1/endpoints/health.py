import asyncio
from fastapi import APIRouter, Depends, Response, status
from app.core.config import settings
from app.schemas.common import StandardResponse, HealthStatus
from app.services.ollama_service import OllamaService
from app.services.rag_service import RAGService
from app.api.deps import get_ollama_service, get_rag_service

router = APIRouter()


def _redis_reachable() -> bool:
    try:
        import redis
        redis.Redis.from_url(settings.REDIS_URL).ping()
        return True
    except Exception:
        return False

def _worker_alive() -> bool:
    """Worker ARQ menulis kunci denyut ke Redis tiap `health_check_interval` detik (20 dtk); kunci ada berarti worker hidup."""
    try:
        import redis
        return bool(redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2).exists("arq:queue:health-check"))
    except Exception:
        return False


@router.get("/health", response_model=StandardResponse[HealthStatus], summary="Health and readiness probe")
async def health_check(
    http_response: Response,
    ollama_service: OllamaService = Depends(get_ollama_service),
    rag_service: RAGService = Depends(get_rag_service)
):
    """Liveness & Readiness probe: konektivitas Ollama, Qdrant, dan Redis menentukan status; worker ingest hanya dilaporkan."""
    ollama_ok = await ollama_service.is_healthy()
    
    qdrant_ok = False
    try:
        await rag_service.async_client.get_collections()
        qdrant_ok = True
    except Exception:
        qdrant_ok = False

    redis_ok = await asyncio.to_thread(_redis_reachable) if settings.REDIS_URL else True
    worker_ok = await asyncio.to_thread(_worker_alive) if settings.REDIS_URL else False

    is_healthy = ollama_ok and qdrant_ok and redis_ok
    if not is_healthy:
        http_response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return StandardResponse(
        success=is_healthy,
        message="Service is running healthy" if is_healthy else "Degraded dependencies detected",
        data=HealthStatus(
            status="healthy" if is_healthy else "degraded",
            environment=settings.ENVIRONMENT,
            version=settings.VERSION,
            ollama_connected=ollama_ok,
            qdrant_connected=qdrant_ok,
            redis_connected=redis_ok,
            worker_connected=worker_ok,
        )
    )
