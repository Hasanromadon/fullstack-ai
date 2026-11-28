from fastapi import APIRouter, Depends, Response
from fastapi.responses import StreamingResponse
from app.schemas.common import StandardResponse
from app.schemas.ai import (
    GenerateRequest, 
    GenerateResponseData, 
    ExtractRequest, 
    TicketAnalysis,
    AgentRequest,
    AgentResponseData
)
from app.services.ollama_service import OllamaService
from app.services.agent_service import AgentService
from app.api.deps import get_ollama_service, get_agent_service, require_admin

router = APIRouter()

@router.post(
    "/generate",
    response_model=StandardResponse[GenerateResponseData],
    summary="Generate full AI completion with latency tracking"
)
async def generate_text(
    request: GenerateRequest,
    http_response: Response,
    ollama_service: OllamaService = Depends(get_ollama_service)
):
    """Menghasilkan respon lengkap dari LLM lokal dengan auto-fallback dan SLA tracking."""
    result, latency, fallback = await ollama_service.generate_completion(request)
    
    # Injeksi W3C Server-Timing header
    http_response.headers["Server-Timing"] = f"total;dur={latency.total_ms}, llm;dur={latency.llm_ms}"
    
    return StandardResponse(
        success=True,
        message="Text generation completed",
        data=result,
        latency=latency,
        fallback_used=fallback
    )

@router.post(
    "/generate/stream",
    summary="Stream AI completion token by token (SSE with TTFT metric)"
)
async def generate_stream(
    request: GenerateRequest,
    ollama_service: OllamaService = Depends(get_ollama_service)
):
    """Streaming response teks secara real-time via Server-Sent Events (SSE) dengan tracking TTFT."""
    generator = ollama_service.stream_completion(request)
    return StreamingResponse(
        generator,
        media_type="text/event-stream"
    )

@router.post(
    "/extract",
    response_model=StandardResponse[TicketAnalysis],
    summary="Extract unstructured text into validated Pydantic v2 schema"
)
async def extract_ticket(
    request: ExtractRequest,
    http_response: Response,
    ollama_service: OllamaService = Depends(get_ollama_service)
):
    """Mengekstraksi teks tidak terstruktur menjadi skema JSON tervalidasi dengan audit durasi."""
    analysis, latency, fallback = await ollama_service.extract_structured_ticket(request)
    http_response.headers["Server-Timing"] = f"total;dur={latency.total_ms}, llm;dur={latency.llm_ms}"
    
    return StandardResponse(
        success=True,
        message="Successfully extracted and validated structured ticket data",
        data=analysis,
        latency=latency,
        fallback_used=fallback
    )

@router.post(
    "/agent",
    response_model=StandardResponse[AgentResponseData],
    summary="Execute Agentic reasoning with LangChain Tool Calling"
)
async def run_agent_workflow(
    request: AgentRequest,
    http_response: Response,
    agent_service: AgentService = Depends(get_agent_service),
    _admin=Depends(require_admin),  # agent belum tenant-aware: hanya kunci admin
):
    """Menjalankan workflow Agent dengan LangChain Tool Calling dan audit latensi."""
    result, latency = await agent_service.run_agent(request)
    http_response.headers["Server-Timing"] = f"total;dur={latency.total_ms}, agent_loop;dur={latency.llm_ms}"
    
    return StandardResponse(
        success=True,
        message="Agent workflow executed successfully",
        data=result,
        latency=latency
    )
