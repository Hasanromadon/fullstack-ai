from typing import Generic, TypeVar, Optional
from pydantic import BaseModel, Field
from datetime import datetime, timezone

T = TypeVar("T")

class LatencyBreakdown(BaseModel):
    cache_hit: bool = False
    cache_lookup_ms: Optional[float] = None
    retrieval_ms: Optional[float] = None
    rerank_ms: Optional[float] = None
    llm_ms: Optional[float] = None
    ttft_ms: Optional[float] = None
    total_ms: float
    confidence_score: Optional[float] = Field(default=None, description="Skor keyakinan bukti relevansi dokumen teratas (0.0 - 1.0)")

class StandardResponse(BaseModel, Generic[T]):
    success: bool = True
    message: str = "Success"
    data: Optional[T] = None
    latency: Optional[LatencyBreakdown] = None
    fallback_used: bool = False
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class HealthStatus(BaseModel):
    status: str
    environment: str
    version: str
    ollama_connected: bool
    qdrant_connected: bool = True
    redis_connected: bool = True
    worker_connected: bool = False  # informasi saja: tidak memengaruhi status layanan
