import uuid
import logging
from contextvars import ContextVar
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

# Context variable untuk menyimpan trace/request ID unik per coroutine request
correlation_id_ctx: ContextVar[str] = ContextVar("correlation_id", default="-")

def get_correlation_id() -> str:
    """Mengambil Correlation / Request ID yang sedang aktif pada konteks saat ini."""
    return correlation_id_ctx.get()

class CorrelationIdLogFilter(logging.Filter):
    """Logging filter yang menginjeksi request_id ke setiap LogRecord."""
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_correlation_id()
        return True

class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Middleware ID korelasi permintaan.
    
    1. Membaca header 'X-Request-ID' atau 'X-Correlation-ID' jika dikirim oleh upstream proxy (Nginx/Cloudflare).
    2. Jika tidak ada, membuat UUIDv4 unik.
    3. Menyimpannya di context variable dan request.state.
    4. Mengembalikannya di HTTP response header 'X-Request-ID'.
    """
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        req_id = (
            request.headers.get("X-Request-ID") or 
            request.headers.get("X-Correlation-ID") or 
            str(uuid.uuid4())
        )
        token = correlation_id_ctx.set(req_id)
        request.state.request_id = req_id

        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            return response
        finally:
            correlation_id_ctx.reset(token)
