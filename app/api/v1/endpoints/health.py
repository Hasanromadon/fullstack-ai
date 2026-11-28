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

@router.get("/health", response_model=StandardResponse[HealthStatus], summary="Health and readiness probe")
async def health_check(
    http_response: Response,
    ollama_service: OllamaService = Depends(get_ollama_service),
    rag_service: RAGService = Depends(get_rag_service)
):
    """Liveness & Readiness probe untuk Podman / K8s yang memeriksa konektivitas Ollama, Qdrant, dan Redis."""
    ollama_ok = await ollama_service.is_healthy()
    
    qdrant_ok = False
    try:
        await rag_service.async_client.get_collections()
        qdrant_ok = True
    except Exception:
        qdrant_ok = False

    redis_ok = await asyncio.to_thread(_redis_reachable) if settings.REDIS_URL else True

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
            redis_connected=redis_ok
        )
    )
