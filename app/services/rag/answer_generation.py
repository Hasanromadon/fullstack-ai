"""Generasi dan finalisasi jawaban RAG yang dipakai bersama oleh jalur linear dan graph."""

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.output_parsers import StrOutputParser

from app.core.config import settings
from app.services.llm_provider import get_chat_model, resolve_fallback_model
from app.services.rag.answer_policy import normalize_not_found, not_found_message
from app.services.rag.self_rag import apply_self_rag_reflection
from app.services.rag.structured_output import StructuredRAGAnswer, generate_structured_answer

logger = logging.getLogger(__name__)

_DANGLING_CITATION = re.compile(r"[\s;,\.]*\[[^\]]*$")


def _models_to_try() -> List[str]:
    primary = settings.DEFAULT_MODEL or "qwen3.5:4b"
    fallback = resolve_fallback_model()
    return [primary] + ([fallback] if fallback else [])


async def generate_raw_answer(prompt: Any, inputs: Dict[str, str]) -> Tuple[str, Optional[StructuredRAGAnswer]]:
    """Jawaban mentah: output terstruktur dulu, lalu chain teks (dengan model cadangan bila dikonfigurasi)."""
    models = _models_to_try()
    prompt_messages = [
        {"role": "user", "content": m.content} for m in await prompt.aformat_messages(**inputs)
    ]
    structured = await generate_structured_answer(models[0], prompt_messages)
    if structured is not None:
        if structured.not_found:
            return not_found_message(), structured
        note = " *(dari konteks dokumen)*" if structured.confidence == "inferred" else ""
        return structured.answer.strip() + note, structured

    last_exc: Optional[Exception] = None
    for model in models:
        try:
            chain = prompt | get_chat_model(model=model, temperature=0.0, max_tokens=settings.LLM_MAX_OUTPUT_TOKENS) | StrOutputParser()
            return await chain.ainvoke(inputs), None
        except Exception as exc:
            last_exc = exc
            logger.warning(f"Generasi dengan model '{model}' gagal: {exc}")
    raise RuntimeError("Semua model generasi gagal") from last_exc


async def finalize_answer(
    guardrail_service: Any,
    raw_answer: str,
    *,
    context_str: str,
    contexts: List[str],
    question: str,
    history_str: str,
) -> str:
    """Sanitasi output, normalisasi penolakan, lalu audit grounding (Self-RAG)."""
    _, clean, _ = guardrail_service.validate_and_sanitize(raw_answer.strip())
    clean = normalize_not_found(_DANGLING_CITATION.sub("", clean).strip())
    clean, _ = await apply_self_rag_reflection(
        draft_answer=clean, context_str=context_str, contexts=contexts, question=question, history_str=history_str,
    )
    return clean
