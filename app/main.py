import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from app.core.config import settings
from app.api.v1.router import api_router
from app.middleware.correlation import CorrelationIdMiddleware
from app.middleware.rate_limit import RateLimitMiddleware


def setup_otel() -> None:
    """Inisialisasi OpenTelemetry tracer — export ke OTLP (Jaeger/Grafana Tempo) jika tersedia."""
    resource = Resource.create({"service.name": settings.PROJECT_NAME, "service.version": settings.VERSION})
    provider = TracerProvider(resource=resource)
    otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if otlp_endpoint:
        exporter = OTLPSpanExporter(endpoint=otlp_endpoint, insecure=True)
        provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)

BASE_DIR = Path(__file__).resolve().parent

@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_otel()
    # Startup actions
    print(f"🚀 {settings.PROJECT_NAME} v{settings.VERSION} starting up...")
    print(f"⚡ Default Model: {settings.DEFAULT_MODEL} (Ollama keep_alive: {settings.OLLAMA_KEEP_ALIVE})")
    
    # LangSmith Tracing Activation
    if settings.LANGCHAIN_TRACING_V2 and settings.LANGCHAIN_API_KEY:
        os.environ["LANGCHAIN_TRACING_V2"] = "true"
        os.environ["LANGCHAIN_API_KEY"] = settings.LANGCHAIN_API_KEY
        os.environ["LANGCHAIN_PROJECT"] = settings.LANGCHAIN_PROJECT
        os.environ["LANGCHAIN_ENDPOINT"] = settings.LANGCHAIN_ENDPOINT
        print("📡 LangSmith Observability: ACTIVE (Tracing to Cloud Dashboard)")
    else:
        print("ℹ️  LangSmith Observability: Standby (Set LANGCHAIN_API_KEY in .env to activate)")

    # Pre-initialize Qdrant Vector Store & Cache asynchronously
    try:
        from app.api.deps import get_rag_service, get_cache_service
        rag_svc = get_rag_service()
        cache_svc = get_cache_service()
        await rag_svc.ensure_initialized()
        await cache_svc.ensure_initialized()
        print("🔴 Qdrant Vector Store & Semantic Cache: INITIALIZED & READY")
    except Exception as e:
        print(f"⚠️  Qdrant initialization warning during startup: {e}")

    yield
    # Shutdown actions
    print(f"🛑 {settings.PROJECT_NAME} shutting down gracefully...")

def create_application() -> FastAPI:
    application = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        description="RAG lokal berbahasa Indonesia: API tanya jawab dokumen dengan ingest berbagai format, retrieval hibrida, gerbang kepercayaan, dan sitasi halaman.",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan
    )

    # Middleware keamanan dan keandalan
    application.add_middleware(RateLimitMiddleware)
    application.add_middleware(CorrelationIdMiddleware)

    # CORS configuration
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Mount versioned API router
    application.include_router(api_router, prefix=settings.API_V1_PREFIX)

    # Production SPA Serving (jika frontend/dist dibuild) atau Pure JSON Gateway Fallback
    frontend_dist = BASE_DIR.parent / "frontend" / "dist"
    frontend_assets = frontend_dist / "assets"

    if frontend_assets.exists():
        application.mount("/assets", StaticFiles(directory=str(frontend_assets)), name="assets")

    @application.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa_frontend(request: Request, full_path: str):
        # Abaikan rute API docs dan openapi agar tidak tertimpa
        if full_path.startswith(("api/", "docs", "redoc", "openapi.json")):
            return JSONResponse(status_code=404, content={"detail": "Not Found"})

        # Jika build React Vite tersedia di frontend/dist, sajikan SPA
        if (frontend_dist / "index.html").exists():
            resolved_dist = frontend_dist.resolve()
            clean_subpath = full_path.lstrip("/")
            try:
                target_file = (resolved_dist / clean_subpath).resolve()
                if clean_subpath and target_file.is_relative_to(resolved_dist) and target_file.exists() and target_file.is_file():
                    return FileResponse(target_file)
            except Exception:
                pass

            return FileResponse(
                frontend_dist / "index.html",
                headers={
                    "Cache-Control": "no-cache, no-store, must-revalidate",
                    "Pragma": "no-cache",
                    "Expires": "0"
                }
            )

        # Fallback API Gateway Root: Pure JSON (Frontend terpisah di port 3000)
        return JSONResponse(
            content={
                "status": "online",
                "service": "Local RAG ID",
                "version": settings.VERSION,
                "docs": "/docs",
                "frontend": "http://localhost:3000"
            }
        )

    return application

app = create_application()
