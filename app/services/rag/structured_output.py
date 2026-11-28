"""Structured LLM output via instructor — memastikan jawaban RAG selalu berformat konsisten."""
from typing import List, Optional, Any
from pydantic import BaseModel, Field, field_validator
import instructor
import logging

logger = logging.getLogger(__name__)


class StructuredRAGAnswer(BaseModel):
    answer: str = Field(
        description=(
            "Jawaban langsung dalam Bahasa Indonesia. "
            "DILARANG membuka dengan parafrase pertanyaan. "
            "Pertanyaan faktual singkat: maks 2 kalimat. "
            "Pertanyaan komparasi/analisis: paragraf pendek atau poin."
        )
    )
    citations: List[str] = Field(
        default_factory=list,
        description="Kosongkan field ini. Rujukan dokumen akan ditambahkan otomatis dari metadata sistem."
    )
    confidence: str = Field(
        default="explicit",
        description="'explicit' jika fakta tertera langsung, 'inferred' jika inferensi dari konteks"
    )
    not_found: bool = Field(
        default=False,
        description=(
            "true HANYA jika konteks sama sekali tidak memuat aturan atau fakta yang relevan dengan topik pertanyaan. "
            "Jika konteks memuat aturan terkait (misalnya batas maksimal atau syarat) walau angka dalam pertanyaan "
            "tidak tertulis persis, isi false dan jawab berdasarkan aturan itu (termasuk ya/tidak)."
        )
    )

    @field_validator("not_found", mode="before")
    @classmethod
    def coerce_not_found(cls, v: Any) -> bool:
        if isinstance(v, str):
            return v.strip().lower() in ("true", "1", "yes")
        return bool(v)

    @field_validator("citations", mode="before")
    @classmethod
    def coerce_citations(cls, v: Any) -> List[str]:
        """Toleran terhadap model yang mengembalikan citations sebagai JSON string."""
        import json
        if isinstance(v, str):
            try:
                parsed = json.loads(v)
                if isinstance(parsed, list):
                    return [
                        (item.get("source", str(item)) if isinstance(item, dict) else str(item))
                        for item in parsed
                    ]
            except Exception:
                pass
            return [v] if v.strip() else []
        if isinstance(v, list):
            result = []
            for item in v:
                if isinstance(item, dict):
                    src = item.get("source", "")
                    page = item.get("page")
                    ref = src
                    if page and str(page).isdigit():
                        ref = f"{src}, Hal. {page}"
                    result.append(ref)
                else:
                    result.append(str(item))
            return result
        return []


def _make_instructor_client() -> instructor.AsyncInstructor:
    """Buat AsyncInstructor yang terhubung ke provider LLM via OpenAI-compatible client."""
    from app.services.llm_provider import get_openai_client
    return instructor.from_openai(get_openai_client())


async def generate_structured_answer(
    model: str,
    prompt_messages: list,
    max_retries: int = 2,
) -> Optional[StructuredRAGAnswer]:
    """
    Panggil LLM via instructor dan kembalikan StructuredRAGAnswer.
    Fallback ke None jika gagal (orchestrator akan pakai raw string fallback).
    """
    client = _make_instructor_client()
    # Ollama: tanpa ini model qwen3.5 menghasilkan ribuan token "thinking" tersembunyi lewat endpoint /v1
    # (±17-40 dtk per jawaban, vs <1 dtk bila dimatikan).
    from app.core.config import settings
    extra_body = {"reasoning_effort": "none"} if (settings.LLM_PROVIDER or "").lower().strip() == "ollama" else None
    try:
        result = await client.chat.completions.create(
            model=model,
            response_model=StructuredRAGAnswer,
            messages=prompt_messages,
            max_retries=max_retries,
            temperature=0.0,
            max_tokens=settings.LLM_MAX_OUTPUT_TOKENS,
            **({"extra_body": extra_body} if extra_body else {}),
        )
        return result
    except Exception as e:
        logger.warning(f"instructor structured output gagal (model={model}): {e}")
        return None
