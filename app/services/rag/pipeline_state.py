"""Definisi skema state dan routing untuk RAG pipeline graph."""

import logging
import re
from typing import Any, Dict, List, Optional, TypedDict
from langchain_core.messages import BaseMessage

logger = logging.getLogger(__name__)


class RAGPipelineState(TypedDict):
    # Input
    question: str
    session_id: Optional[str]
    user_id: Optional[str]
    top_k: int
    candidate_k: int
    history_msgs: List[BaseMessage]
    source: Optional[str]
    tenant_id: Optional[str]
    industry_profile: Optional[str]
    filters: Optional[Dict[str, Any]]
    use_hyde: Optional[bool]
    pre_rewritten: Optional[bool]   # True bila rewrite & embedding sudah dikerjakan sebelum graph

    # Intermediate
    effective_query: str
    complexity_tier: Optional[str]  # Adaptive RAG tier
    sub_queries: List[str]          # untuk multi-intent
    hyde_doc: Optional[str]
    query_vector: Optional[List[float]]
    candidate_docs: List[Any]
    dense_points: List[Any]
    top_ranked: List[Dict[str, Any]]
    is_broad: bool
    is_confident: bool
    top_confidence: float
    retry_count: int

    # Output
    raw_answer: str
    structured: Optional[Any]       # StructuredRAGAnswer | None
    answer: str
    not_found: bool
    timings: Dict[str, float]


_INTERROGATIVES = r"(?:apa|berapa|bagaimana|siapa|kapan|di\s*mana|kenapa|mengapa|what|how|who|when|where|which)"


def detect_sub_queries(question: str) -> List[str]:
    """
    Pecah pertanyaan multi-intent atau pertanyaan komparasi menjadi sub-queries mandiri (Sub-Question Decomposition).
    Mencegah pemecahan destruktif pada klausa dengan satu subjek entitas (misal: 'Berapa X dan Y dari Z').
    """
    q = question.strip()

    # 1. Penanganan kueri komparatif (Sub-Question Decomposition)
    if re.search(r'\b(bandingkan|perbedaan|komparasi|dibandingkan)\b', q, re.IGNORECASE):
        stripped = re.sub(r'^\s*(?:bandingkan|perbedaan|komparasi)\s+', '', q, flags=re.IGNORECASE)
        parts = re.split(r'\b(?:dengan|dan|terhadap|vs)\b', stripped, flags=re.IGNORECASE)
        cleaned = [p.strip().rstrip('?') for p in parts if p.strip()]
        if len(cleaned) >= 2:
            sub_q = [c if re.match(rf'^{_INTERROGATIVES}\b', c, re.IGNORECASE) else f"{c}?" for c in cleaned]
            logger.info(f"Sub-Question Decomposition: '{q}' -> {sub_q}")
            return sub_q

    # 2. Dua tanda tanya terpisah eksplisit (? ... ?)
    if q.count('?') >= 2:
        parts = [p.strip() + '?' for p in q.split('?') if p.strip()]
        if len(parts) >= 2:
            logger.info(f"Multi-intent detected via explicit question marks: {parts}")
            return parts

    # 3. Kueri multi-predikat terpisah di mana SETIAP klausa memiliki kata tanya sendiri
    sub_clauses = re.split(r'\b(?:dan|serta|;)\b', q, flags=re.IGNORECASE)
    if len(sub_clauses) >= 2:
        has_interrogative_in_all = all(re.search(rf'\b{_INTERROGATIVES}\b', sc, re.IGNORECASE) for sc in sub_clauses)
        if has_interrogative_in_all:
            cleaned = [sc.strip() for sc in sub_clauses if sc.strip()]
            logger.info(f"Multi-intent detected: {len(cleaned)} sub-queries dari '{q}'")
            return cleaned

    # Jika hanya memiliki satu subjek entitas dengan kata penghubung compound, pertahankan sebagai satu kueri utuh
    return [q]


def route_after_confidence(state: RAGPipelineState) -> str:
    """Conditional edge routing berdasarkan tingkat keyakinan retrieval."""
    if state["is_confident"]:
        return "generate"
    if state["retry_count"] < 1:
        return "retry_expand"
    return "not_found"
