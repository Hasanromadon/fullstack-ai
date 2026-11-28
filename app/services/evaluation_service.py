import logging
import threading
import re
from typing import List, Dict, Any, Optional
from app.core.config import settings
from app.schemas.rag import SourceDocument, RAGQualityMetrics
from libs.enterprise_guardrails.nlp.stopwords import INDONESIAN_STOPWORDS

logger = logging.getLogger(__name__)

class RAGEvaluationService:
    """Evaluasi kualitas jawaban RAG.
    
    Metrik yang dihitung (terinspirasi Ragas, TruLens, dan DeepEval):
    1. Context Precision @ K (Rasio sinyal-ke-derau retrieval)
    2. Faithfulness / Groundedness (Kesesuaian faktual jawaban terhadap konteks)
    3. Answer Relevancy (Kepadatan jawaban terhadap kueri pengguna)
    4. Citation Coverage (Integritas referensi dokumen resmi)
    5. Zero-LLM Shield Rate (Efisiensi komputasi & token)
    
    Dirancang ultra-ringan (~1-2 ms) tanpa overhead LLM-as-a-judge di jalur produksi.
    """

    def __init__(self, redis_url: Optional[str] = None):
        self.redis_url = redis_url or settings.REDIS_URL
        self.redis_client = None
        self._lock = threading.Lock()
        
        # In-Memory Rolling Counters
        self._total_queries = 0
        self._cache_hits = 0
        self._zero_llm_shields = 0
        self._sum_groundedness = 0.0
        self._sum_precision = 0.0
        self._sum_latency_ms = 0.0
        self._refusals = 0
        self._sum_retrieval_ms = 0.0
        self._sum_rerank_ms = 0.0
        self._sum_llm_ms = 0.0
        self._llm_turns = 0
        self._stream_queries = 0
        self._audit_corrections = 0

        try:
            import redis
            self.redis_client = redis.Redis.from_url(self.redis_url, decode_responses=True)
        except Exception as e:
            logger.warning(f"Redis tidak tersedia untuk RAGEvaluationService, menggunakan fallback In-Memory: {e}")

    def compute_context_precision(
        self,
        sources: List[SourceDocument],
        relevance_threshold: float = 0.35
    ) -> float:
        """Menghitung Context Precision@K (Ragas / TruLens Standard).
        
        Rumus:
        Context Precision@K = sum_{k=1}^K (Precision@k * v_k) / Total Relevant Chunks
        di mana v_k = 1 jika score >= threshold, 0 jika tidak.
        """
        if not sources:
            return 1.0

        k_max = len(sources)
        relevant_flags = [1 if (s.relevance_score or 0.0) >= relevance_threshold else 0 for s in sources]
        total_relevant = sum(relevant_flags)

        if total_relevant == 0:
            return 0.0

        precision_at_k_sum = 0.0
        running_relevant = 0
        for i, flag in enumerate(relevant_flags, start=1):
            if flag == 1:
                running_relevant += 1
                precision_at_k = running_relevant / i
                precision_at_k_sum += precision_at_k

        return round(min(1.0, precision_at_k_sum / total_relevant), 4)

    def compute_groundedness(
        self,
        answer: str,
        sources: List[SourceDocument]
    ) -> float:
        """Menghitung skor Faithfulness / Groundedness (Ragas Triad).
        
        Mengevaluasi apakah klaim/kata konten dalam jawaban bersumber langsung dari dokumen.
        Jika jawaban adalah penolakan faktual ('Informasi tidak ditemukan...'), skor = 1.0.
        """
        if "tidak ditemukan dalam dokumen resmi" in answer.lower():
            return 1.0

        if not sources:
            return 0.0

        # Ekstrak kata konten jawaban tanpa stopwords (regex agar tanda baca terpisah)
        ans_tokens = re.findall(r'\b[a-zA-Z0-9]{3,}\b', answer.lower())
        ans_content = {w for w in ans_tokens if w not in INDONESIAN_STOPWORDS}

        if not ans_content:
            return 1.0

        # Gabungkan seluruh konteks dokumen sumber
        context_text = " ".join([s.content for s in sources]).lower()
        context_words = set(re.findall(r'\b[a-zA-Z0-9]{3,}\b', context_text))

        # Hitung rasio token jawaban yang didukung oleh konteks
        grounded_tokens = ans_content & context_words
        score = len(grounded_tokens) / len(ans_content)
        return round(min(1.0, score), 4)

    def compute_answer_relevance(
        self,
        question: str,
        answer: str
    ) -> float:
        """Menghitung Answer Relevancy (Kepadatan jawaban terhadap kueri pengguna)."""
        q_tokens = re.findall(r'\b[a-zA-Z0-9]{3,}\b', question.lower())
        q_content = {w for w in q_tokens if w not in INDONESIAN_STOPWORDS}

        if not q_content:
            return 1.0

        if "tidak ditemukan dalam dokumen resmi" in answer.lower():
            return 1.0

        ans_tokens = re.findall(r'\b[a-zA-Z0-9]{3,}\b', answer.lower())
        ans_content = {w for w in ans_tokens if w not in INDONESIAN_STOPWORDS}

        overlap = q_content & ans_content
        # Skor relevansi proporsional murni (0.0 - 1.0) tanpa batas bawah buatan (no artificial floor)
        score = len(overlap) / len(q_content) if q_content else 1.0
        return round(min(1.0, max(0.0, score)), 4)

    def compute_citation_coverage(self, sources: List[SourceDocument]) -> float:
        """Mengukur proporsi kutipan retrieval yang memiliki metadata sumber."""
        if not sources:
            return 1.0
        valid_citations = sum(1 for s in sources if s.metadata and s.metadata.get("source"))
        return round(valid_citations / len(sources), 4)

    def evaluate(
        self,
        question: str,
        answer: str,
        sources: List[SourceDocument],
        cache_hit: bool = False,
        llm_ms: Optional[float] = None,
        total_ms: Optional[float] = None,
        refused: bool = False,
        retrieval_ms: Optional[float] = None,
        rerank_ms: Optional[float] = None,
        stream: bool = False,
        corrected: bool = False,
    ) -> RAGQualityMetrics:
        """Mengevaluasi kueri RAG secara end-to-end dan mencatat telemetri."""
        zero_llm = cache_hit or (llm_ms is not None and llm_ms == 0.0)

        if cache_hit:
            precision = 1.0
            groundedness = 1.0
            relevance = 1.0
            citation = 1.0
        else:
            precision = self.compute_context_precision(sources)
            groundedness = self.compute_groundedness(answer, sources)
            relevance = self.compute_answer_relevance(question, answer)
            citation = self.compute_citation_coverage(sources)

        metrics = RAGQualityMetrics(
            context_precision=precision,
            groundedness_score=groundedness,
            answer_relevance=relevance,
            citation_coverage=citation,
            zero_llm_shield=zero_llm
        )

        # Catat statistik agregat secara non-blocking
        self._record_telemetry(metrics, total_ms or 0.0, cache_hit, zero_llm)
        self._record_stage_stats(
            refused=refused, retrieval_ms=retrieval_ms, rerank_ms=rerank_ms,
            llm_ms=llm_ms if (llm_ms and not cache_hit) else None, stream=stream, corrected=corrected,
        )

        return metrics

    def _record_telemetry(
        self,
        metrics: RAGQualityMetrics,
        latency_ms: float,
        cache_hit: bool,
        zero_llm: bool
    ) -> None:
        """Mencatat metrik produksi ke Redis (atau fallback memori)."""
        with self._lock:
            self._total_queries += 1
            if cache_hit:
                self._cache_hits += 1
            if zero_llm:
                self._zero_llm_shields += 1
            self._sum_groundedness += metrics.groundedness_score
            self._sum_precision += metrics.context_precision
            self._sum_latency_ms += latency_ms

        if self.redis_client:
            try:
                pipe = self.redis_client.pipeline()
                pipe.incr("rag:telemetry:total_queries")
                if cache_hit:
                    pipe.incr("rag:telemetry:cache_hits")
                if zero_llm:
                    pipe.incr("rag:telemetry:zero_llm_shields")
                pipe.incrbyfloat("rag:telemetry:sum_groundedness", metrics.groundedness_score)
                pipe.incrbyfloat("rag:telemetry:sum_precision", metrics.context_precision)
                pipe.incrbyfloat("rag:telemetry:sum_latency_ms", latency_ms)
                pipe.execute()
            except Exception as e:
                logger.debug(f"Gagal mencatat telemetri ke Redis: {e}")

    def _record_stage_stats(
        self, *, refused: bool, retrieval_ms: Optional[float], rerank_ms: Optional[float],
        llm_ms: Optional[float], stream: bool, corrected: bool,
    ) -> None:
        """Penolakan, latensi per tahap, dan koreksi audit: sinyal utama untuk menyetel ambang secara reaktif."""
        with self._lock:
            self._refusals += int(refused)
            self._sum_retrieval_ms += retrieval_ms or 0.0
            self._sum_rerank_ms += rerank_ms or 0.0
            if llm_ms:
                self._sum_llm_ms += llm_ms
                self._llm_turns += 1
            self._stream_queries += int(stream)
            self._audit_corrections += int(corrected)
        if self.redis_client:
            try:
                pipe = self.redis_client.pipeline()
                if refused:
                    pipe.incr("rag:telemetry:refusals")
                pipe.incrbyfloat("rag:telemetry:sum_retrieval_ms", retrieval_ms or 0.0)
                pipe.incrbyfloat("rag:telemetry:sum_rerank_ms", rerank_ms or 0.0)
                if llm_ms:
                    pipe.incrbyfloat("rag:telemetry:sum_llm_ms", llm_ms)
                    pipe.incr("rag:telemetry:llm_turns")
                if stream:
                    pipe.incr("rag:telemetry:stream_queries")
                if corrected:
                    pipe.incr("rag:telemetry:audit_corrections")
                pipe.execute()
            except Exception as e:
                logger.debug(f"Gagal mencatat statistik tahap ke Redis: {e}")

    def _stage_aggregate(self, total: int) -> Dict[str, Any]:
        """Ringkasan tambahan (penolakan, latensi per tahap, stream, koreksi audit)."""
        if self.redis_client:
            try:
                v = self.redis_client.mget(
                    "rag:telemetry:refusals", "rag:telemetry:sum_retrieval_ms", "rag:telemetry:sum_rerank_ms",
                    "rag:telemetry:sum_llm_ms", "rag:telemetry:llm_turns", "rag:telemetry:stream_queries",
                    "rag:telemetry:audit_corrections",
                )
                refusals, s_ret, s_rer, s_llm, llm_turns, streams, corr = (
                    int(v[0] or 0), float(v[1] or 0), float(v[2] or 0), float(v[3] or 0),
                    int(v[4] or 0), int(v[5] or 0), int(v[6] or 0),
                )
            except Exception:
                refusals, s_ret, s_rer, s_llm, llm_turns, streams, corr = self._local_stage()
        else:
            refusals, s_ret, s_rer, s_llm, llm_turns, streams, corr = self._local_stage()
        return {
            "refusal_rate": round(refusals / total, 4) if total else 0.0,
            "avg_retrieval_ms": round(s_ret / total, 2) if total else 0.0,
            "avg_rerank_ms": round(s_rer / total, 2) if total else 0.0,
            "avg_llm_ms": round(s_llm / llm_turns, 2) if llm_turns else 0.0,
            "stream_queries": streams,
            "audit_corrections": corr,
        }

    def _local_stage(self):
        with self._lock:
            return (self._refusals, self._sum_retrieval_ms, self._sum_rerank_ms, self._sum_llm_ms,
                    self._llm_turns, self._stream_queries, self._audit_corrections)

    def get_aggregate_metrics(self) -> Dict[str, Any]:
        """Ringkasan performa dan kualitas sistem RAG produksi (dasar + penolakan, latensi per tahap)."""
        base = self._base_aggregate()
        return {**base, **self._stage_aggregate(base.get("total_queries", 0))}

    def _base_aggregate(self) -> Dict[str, Any]:
        """Mengambil ringkasan performa dan kualitas sistem RAG produksi."""
        if self.redis_client:
            try:
                vals = self.redis_client.mget(
                    "rag:telemetry:total_queries",
                    "rag:telemetry:cache_hits",
                    "rag:telemetry:zero_llm_shields",
                    "rag:telemetry:sum_groundedness",
                    "rag:telemetry:sum_precision",
                    "rag:telemetry:sum_latency_ms"
                )
                total = int(vals[0] or 0)
                if total > 0:
                    cache_hits = int(vals[1] or 0)
                    zero_llm = int(vals[2] or 0)
                    sum_ground = float(vals[3] or 0.0)
                    sum_prec = float(vals[4] or 0.0)
                    sum_lat = float(vals[5] or 0.0)
                    return {
                        "total_queries": total,
                        "cache_hit_rate": round(cache_hits / total, 4),
                        "zero_llm_shield_rate": round(zero_llm / total, 4),
                        "avg_groundedness": round(sum_ground / total, 4),
                        "avg_context_precision": round(sum_prec / total, 4),
                        "avg_latency_ms": round(sum_lat / total, 2)
                    }
            except Exception as e:
                logger.debug(f"Redis telemetry read error: {e}")

        # Fallback ke in-memory
        with self._lock:
            total = self._total_queries
            if total == 0:
                return {
                    "total_queries": 0,
                    "cache_hit_rate": 0.0,
                    "zero_llm_shield_rate": 0.0,
                    "avg_groundedness": 1.0,
                    "avg_context_precision": 1.0,
                    "avg_latency_ms": 0.0
                }
            return {
                "total_queries": total,
                "cache_hit_rate": round(self._cache_hits / total, 4),
                "zero_llm_shield_rate": round(self._zero_llm_shields / total, 4),
                "avg_groundedness": round(self._sum_groundedness / total, 4),
                "avg_context_precision": round(self._sum_precision / total, 4),
                "avg_latency_ms": round(self._sum_latency_ms / total, 2)
            }
