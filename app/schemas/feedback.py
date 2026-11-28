from enum import Enum
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone
from pydantic import BaseModel, Field

class FeedbackRating(str, Enum):
    THUMBS_UP = "thumbs_up"
    THUMBS_DOWN = "thumbs_down"

class FeedbackRequest(BaseModel):
    query: str = Field(..., description="Pertanyaan yang diajukan oleh pengguna")
    response: str = Field(..., description="Jawaban yang dihasilkan oleh AI")
    rating: FeedbackRating = Field(..., description="Penilaian pengguna (thumbs_up atau thumbs_down)")
    session_id: Optional[str] = Field(default=None, description="ID sesi percakapan terkait")
    comment: Optional[str] = Field(default=None, description="Umpan balik atau saran tambahan dari pengguna")
    sources: Optional[List[Dict[str, Any]]] = Field(default=None, description="Sumber dokumen RAG yang digunakan")
    latency_ms: Optional[float] = Field(default=None, description="Total durasi generasi respon dalam milidetik")
    tags: Optional[List[str]] = Field(default_factory=list, description="Kategori atau tag evaluasi (misal: RAG, Agent, Guardrail)")

class FeedbackRecord(FeedbackRequest):
    id: str = Field(..., description="ID unik feedback (UUID)")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class FeedbackStats(BaseModel):
    total_feedback: int
    thumbs_up: int
    thumbs_down: int
    satisfaction_rate_percent: float
