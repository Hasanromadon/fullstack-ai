import hashlib
import time
import logging
from collections import defaultdict
from typing import Dict, List
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from app.core.auth import resolve_key
from app.core.config import settings

logger = logging.getLogger(__name__)

class InMemorySlidingWindowLimiter:
    """In-memory sliding window rate limiter dengan pembersihan histori otomatis."""
    def __init__(self):
        # key: (client_ip, bucket) -> list of timestamps
        self._hits: Dict[str, List[float]] = defaultdict(list)

    def is_rate_limited(self, key: str, max_requests: int, window_seconds: int = 60) -> tuple[bool, int]:
        now = time.time()
        window_start = now - window_seconds
        
        # Bersihkan hit di luar window
        hits = [t for t in self._hits[key] if t > window_start]
        if hits:
            self._hits[key] = hits
        else:
            self._hits.pop(key, None)  # cegah pertumbuhan memori tanpa batas oleh identitas yang sudah diam

        if len(hits) >= max_requests:
            # Hitung waktu tunggu hingga request tertua keluar dari window
            retry_after = max(1, int(hits[0] + window_seconds - now))
            return True, retry_after

        self._hits[key].append(now)
        return False, 0

class RateLimitMiddleware(BaseHTTPMiddleware):
    """Middleware pembatas laju permintaan.
    
    Melindungi server AI dari kelelahan resource (GPU/CPU exhaustion) akibat DoS
    atau request banjir yang tidak terkendali.
    """
    def __init__(self, app):
        super().__init__(app)
        self.in_memory_limiter = InMemorySlidingWindowLimiter()
        self.whitelist_prefixes = {
            "/docs", "/redoc", "/openapi.json", "/api/v1/health", "/assets"
        }

    def _get_client_ip(self, request: Request) -> str:
        # X-Forwarded-For mudah dipalsukan; hanya dipercaya bila server memang di belakang proxy tepercaya.
        forwarded = request.headers.get("X-Forwarded-For") if settings.TRUST_PROXY_HEADERS else None
        if forwarded:
            return forwarded.split(",")[0].strip()
        return request.client.host if request.client else "127.0.0.1"

    def _identity(self, request: Request) -> str:
        """Identitas kuota: tenant (untuk kunci terikat tenant) atau kunci admin; selain itu IP.

        Hanya kunci yang valid yang membentuk bucket sendiri, sehingga header acak tidak bisa menghindari batas IP.
        """
        principal = resolve_key(request.headers.get(settings.API_KEY_NAME))
        if principal is not None:
            if principal.tenant_id:
                return f"tenant:{principal.tenant_id}"
            return "admin:" + hashlib.sha256((request.headers.get(settings.API_KEY_NAME) or "").encode()).hexdigest()[:12]
        return f"ip:{self._get_client_ip(request)}"

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not settings.RATE_LIMIT_ENABLED:
            return await call_next(request)

        path = request.url.path

        # Whitelist path root & docs & health check
        if path == "/" or any(path.startswith(w) for w in self.whitelist_prefixes):
            return await call_next(request)

        # Pisahkan kuota endpoint AI berat vs endpoint biasa
        client_ip = self._identity(request)
        is_heavy_ai = any(path.startswith(prefix) for prefix in [
            "/api/v1/rag/query", "/api/v1/ai/agent", "/api/v1/ai/extract", "/api/v1/rag/ingest"
        ])
        
        limit = settings.RATE_LIMIT_AI_PER_MINUTE if is_heavy_ai else settings.RATE_LIMIT_PER_MINUTE
        bucket_key = f"{client_ip}:{'ai' if is_heavy_ai else 'gen'}"

        is_limited, retry_after = self.in_memory_limiter.is_rate_limited(
            key=bucket_key,
            max_requests=limit,
            window_seconds=60
        )

        if is_limited:
            logger.warning(f"Rate limit exceeded for {client_ip} on path {path}. Retry after {retry_after}s.")
            return JSONResponse(
                status_code=429,
                content={
                    "success": False,
                    "message": f"Terlalu banyak permintaan (Rate limit exceeded). Kuota: {limit} req/menit.",
                    "detail": "Too Many Requests",
                    "retry_after_seconds": retry_after
                },
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0"
                }
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        return response
