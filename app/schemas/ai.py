from enum import Enum
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

class SentimentType(str, Enum):
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"

class PriorityLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

class TicketAnalysis(BaseModel):
    summary: str = Field(..., description="Ringkasan singkat masalah dalam 1 kalimat")
    category: str = Field(..., description="Kategori isu (misal: Billing, Tech Support, Security, Bug)")
    sentiment: SentimentType = Field(..., description="Sentimen dari pengguna")
    priority: PriorityLevel = Field(..., description="Prioritas penanganan tiket")
    action_items: List[str] = Field(..., description="Langkah-langkah konkrit tindakan yang harus diambil")

class ExtractRequest(BaseModel):
    text: str = Field(..., min_length=10, description="Teks pesan/email/laporan mentah yang akan dianalisis")
    model: Optional[str] = Field(default=None, description="Model Ollama (default: qwen3.5:4b)")

class GenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=1, description="Prompt pesan atau instruksi untuk LLM")
    model: Optional[str] = Field(default=None, description="Model LLM (default: qwen3.5:4b)")
    system_prompt: Optional[str] = Field(default=None, description="System persona context")
    temperature: float = Field(default=0.7, ge=0.0, le=2.0, description="Kreativitas respon")

class GenerateResponseData(BaseModel):
    model: str
    reply: str
    total_duration_ms: Optional[float] = None
    prompt_eval_count: Optional[int] = None
    eval_count: Optional[int] = None

class StreamChunk(BaseModel):
    token: Optional[str] = None
    thinking: Optional[str] = None
    done: bool = False
    ttft_ms: Optional[float] = None
    total_ms: Optional[float] = None

# --- AGENT & TOOL CALLING SCHEMAS ---
class ToolExecutionLog(BaseModel):
    iteration: int = Field(default=1, description="Nomor iterasi ReAct loop saat tool dieksekusi")
    tool_name: str
    arguments: Dict[str, Any]
    output: str
    status: str = Field(default="success", description="Status eksekusi: 'success' atau 'error'")

class AgentRequest(BaseModel):
    question: str = Field(..., min_length=2, description="Pertanyaan user yang membutuhkan eksekusi tool")
    model: Optional[str] = Field(default=None, description="Model Ollama")
    session_id: Optional[str] = Field(default=None, description="ID sesi percakapan untuk multi-turn agent memory")

class AgentResponseData(BaseModel):
    query: str
    session_id: str = Field(..., description="ID sesi percakapan aktif")
    iterations: int = Field(default=1, description="Total iterasi ReAct yang dijalankan")
    tools_used: List[ToolExecutionLog] = []
    final_reply: str
