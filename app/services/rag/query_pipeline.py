"""Pipeline query RAG TUNGGAL: satu implementasi tahap untuk jalur non-stream (query_rag / query_rag_graph) dan stream.

Tahap (urut): prepare_turn (sesi, guardrail, fast-path, rewrite, embedding, semantic cache) -> retrieve_and_gate
(retrieve + sub-query + rerank + CRAG gate + satu kali retry) -> build_prompt (filter injeksi, kompresi, konteks) ->
generate (non-stream: terstruktur + audit grounding; stream: token SSE) -> persist (sumber, memori, cache).

Jalur non-stream dan stream hanya berbeda pada tahap generate. Perubahan gerbang, cache, atau penyusunan sumber
dilakukan SEKALI di sini.
"""

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, AsyncGenerator, Dict, List, Optional, Tuple

from langchain_core.output_parsers import StrOutputParser
from opentelemetry import trace

from app.core.config import settings
from app.core.tenant_scope import scope_key
from app.schemas.common import LatencyBreakdown
from app.schemas.rag import RAGQueryRequest, RAGQueryResponse, SourceDocument
from app.services.llm_provider import get_chat_model, resolve_fallback_model
from app.services.rag.answer_generation import finalize_answer, generate_raw_answer
from app.services.rag.answer_policy import is_cacheable_answer, is_refusal, normalize_not_found, not_found_message
from app.services.rag.context_compressor import compress_context
from app.services.rag.graph_nodes import (
    make_confidence_node,
    make_rerank_node,
    make_retrieve_node,
    make_retry_expand_node,
)
from app.services.rag.intent_router import (
    ConversationalIntentRouter,
    QueryComplexityTier,
    classify_query_complexity,
)
from app.services.rag.pipeline_state import detect_sub_queries
from app.services.rag.ragas_evaluator import schedule_ragas_eval
from app.services.rag.turn_responses import ZERO_LLM_METRICS, finish_turn

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)

INJECTION_MESSAGE = (
    "Informasi tidak dapat ditampilkan karena dokumen sumber terindikasi memuat anomali keamanan "
    "(Indirect Prompt Injection)."
)


# struktur data
@dataclass
class Terminal:
    """Giliran yang selesai sebelum retrieval (ditolak guardrail, fast-path, atau cache hit)."""

    answer: str
    sources: List[SourceDocument] = field(default_factory=list)
    remember_question: Optional[str] = None
    cache_hit: bool = False
    cache_lookup_ms: Optional[float] = None
    confidence_score: Optional[float] = None
    metrics: Any = None


@dataclass
class Prepared:
    start_total: float
    session_id: str
    history_msgs: List[Any]
    user_id: str            # id pengguna mentah (untuk respons)
    user_scope: Optional[str]  # id pengguna ber-namespace tenant (untuk memori profil)
    sanitized_question: str = ""
    effective_query: str = ""
    query_vector: Optional[List[float]] = None
    terminal: Optional[Terminal] = None


@dataclass
class Gate:
    state: Dict[str, Any]
    retrieval_ms: float
    rerank_ms: float

    @property
    def is_confident(self) -> bool:
        return bool(self.state.get("is_confident"))

    @property
    def confidence(self) -> float:
        return round(float(self.state.get("top_confidence", 0.0)), 4)

    @property
    def ranked(self) -> List[Dict[str, Any]]:
        return self.state.get("top_ranked", [])


@dataclass
class PromptBundle:
    safe_ranked: List[Dict[str, Any]]
    context_str: str
    history_str: str
    prompt: Any
    inputs: Dict[str, str]


# tahap bersama
async def prepare_turn(service: Any, req: RAGQueryRequest, start_total: float) -> Prepared:
    await service.ensure_initialized()
    tenant = req.tenant_id
    user_id = getattr(req, "user_id", None) or "default_user"
    session_id = await asyncio.to_thread(service.memory_service.get_or_create_session, req.session_id, tenant_id=tenant)
    history_msgs = await asyncio.to_thread(service.memory_service.get_history_messages, session_id, tenant_id=tenant)
    prep = Prepared(
        start_total=start_total, session_id=session_id, history_msgs=history_msgs,
        user_id=user_id, user_scope=scope_key(tenant, user_id),
    )

    is_safe, sanitized, reason = service.guardrail_service.validate_and_sanitize(req.question, history=history_msgs)
    prep.sanitized_question = sanitized
    if not is_safe:
        prep.terminal = Terminal(answer=f"Permintaan ditolak oleh Enterprise AI Security Guardrail: {reason}")
        return prep

    fast_path = ConversationalIntentRouter.check_fast_path(sanitized)
    if fast_path is not None:
        prep.terminal = Terminal(
            answer=fast_path[0], remember_question=sanitized, cache_hit=True,
            metrics=ZERO_LLM_METRICS, confidence_score=1.0,
        )
        return prep

    prep.effective_query = await service.query_rewriter.rewrite_if_needed(sanitized, history_msgs)
    prep.query_vector = await asyncio.to_thread(service.embeddings.embed_query, prep.effective_query)
    cache_res = await service.cache_service.lookup(
        prep.effective_query, query_vector=prep.query_vector, source=req.source, tenant_id=tenant,
    )
    if cache_res is not None:
        cached_answer, cached_sources_raw, _score, lookup_ms = cache_res
        prep.terminal = Terminal(
            answer=normalize_not_found(cached_answer),
            sources=[SourceDocument(**s) for s in cached_sources_raw],
            remember_question=sanitized, cache_hit=True, cache_lookup_ms=lookup_ms, confidence_score=1.0,
        )
    return prep


def _initial_state(req: RAGQueryRequest, prep: Prepared) -> Dict[str, Any]:
    tier = classify_query_complexity(prep.effective_query, history_len=len(prep.history_msgs))
    sub_queries = (
        detect_sub_queries(prep.effective_query) if tier == QueryComplexityTier.TIER_2_COMPLEX_MULTI_HOP
        else [prep.effective_query]
    )
    return {
        "question": prep.sanitized_question, "session_id": prep.session_id, "user_id": prep.user_scope,
        "pre_rewritten": True, "top_k": req.top_k, "candidate_k": req.candidate_k,
        "history_msgs": prep.history_msgs, "source": req.source, "tenant_id": req.tenant_id,
        "industry_profile": req.industry_profile, "filters": req.filters,
        "use_hyde": getattr(req, "use_hyde", False),
        "effective_query": prep.effective_query, "complexity_tier": tier.value, "sub_queries": sub_queries,
        "query_vector": prep.query_vector, "candidate_docs": [], "dense_points": [], "top_ranked": [],
        "is_broad": False, "is_confident": False, "top_confidence": 0.0, "retry_count": 0,
        "raw_answer": "", "structured": None, "answer": "", "not_found": False, "timings": {},
    }


async def expand_with_neighbors(retriever: Any, ranked: List[Dict[str, Any]], top_n: int) -> List[Dict[str, Any]]:
    """Sisipkan potongan berurutan di sekitar `top_n` hasil teratas, tepat di samping asalnya (urutan baca terjaga).
    Dilakukan setelah gerbang keyakinan: skor dan keputusan jawab/tolak tidak berubah. Tetangga memakai skor induknya."""
    heads = ranked[:top_n]
    found = await asyncio.gather(*[retriever.fetch_adjacent(r.get("meta") or {}) for r in heads])
    seen = {r["text"].strip() for r in ranked}
    out: List[Dict[str, Any]] = []
    for pos, r in enumerate(ranked):
        before, after = [], []
        for doc in (found[pos] if pos < len(heads) else []):
            if doc.page_content.strip() in seen:
                continue
            seen.add(doc.page_content.strip())
            idx, own = doc.metadata.get("chunk_index"), (r.get("meta") or {}).get("chunk_index")
            item = {**r, "text": doc.page_content, "meta": {**doc.metadata, "neighbor_of": own}}
            (before if idx < own else after).append(item)
        out.extend(before + [r] + after)
    return out


def _stages(service: Any) -> Dict[str, Any]:
    stages = getattr(service, "_pipeline_stages", None)
    if stages is None:
        stages = {
            "retrieve": make_retrieve_node(service.retriever, service.embeddings, service.query_rewriter),
            "rerank": make_rerank_node(service.score_fusion),
            "confidence": make_confidence_node(),
            "retry": make_retry_expand_node(
                service.embeddings, service.retriever, service.score_fusion, service.query_rewriter
            ),
        }
        service._pipeline_stages = stages
    return stages


async def retrieve_and_gate(service: Any, req: RAGQueryRequest, prep: Prepared) -> Gate:
    """Retrieve -> rerank -> CRAG gate; satu kali retry dengan pool diperluas bila bukti belum meyakinkan."""
    stages = _stages(service)
    state = _initial_state(req, prep)
    span = trace.get_current_span()

    t0 = time.perf_counter()
    with tracer.start_as_current_span("rag.retrieval") as sp:
        sp.set_attribute("rag.candidate_k", req.candidate_k)
        state = await stages["retrieve"](state)
        sp.set_attribute("rag.candidates_retrieved", len(state.get("candidate_docs", [])))
    retrieval_ms = (time.perf_counter() - t0) * 1000

    t1 = time.perf_counter()
    with tracer.start_as_current_span("rag.rerank"):
        state = await stages["rerank"](state)
    rerank_ms = (time.perf_counter() - t1) * 1000

    state = stages["confidence"](state)
    if not state["is_confident"] and state["retry_count"] < 1:
        t2 = time.perf_counter()
        state = await stages["retry"](state)
        retrieval_ms += (time.perf_counter() - t2) * 1000

    span.set_attribute("rag.top_confidence", float(state.get("top_confidence", 0.0)))
    if state.get("is_confident") and settings.NEIGHBOR_EXPAND_TOP > 0:
        state = {**state, "top_ranked": await expand_with_neighbors(
            service.retriever, state["top_ranked"], settings.NEIGHBOR_EXPAND_TOP
        )}
    return Gate(state=state, retrieval_ms=round(retrieval_ms, 2), rerank_ms=round(rerank_ms, 2))


def build_prompt(service: Any, req: RAGQueryRequest, prep: Prepared, gate: Gate) -> Optional[PromptBundle]:
    """Filter injeksi tidak langsung, kompresi konteks, dan perakitan prompt. None bila semua chunk dieliminasi."""
    safe_ranked = []
    for r in gate.ranked:
        is_inj, reason = service.guardrail_service.detect_prompt_injection(r["text"])
        if is_inj:
            logger.warning(f"RAG Security Alert: Indirect Injection terdeteksi: {reason}. Chunk dieliminasi.")
            continue
        safe_ranked.append(r)
    if not safe_ranked:
        return None

    compressed = compress_context(safe_ranked, prep.effective_query)
    context_str = service.prompt_builder.build_context_string(
        compressed, profile_name=req.industry_profile, query=prep.effective_query,
        user_id=prep.user_scope, candidates=gate.state.get("candidate_docs", []),
    )
    history_str = service.prompt_builder.build_history_string(prep.history_msgs)
    return PromptBundle(
        safe_ranked=safe_ranked, context_str=context_str, history_str=history_str,
        prompt=service.prompt_builder.get_prompt_template(),
        inputs={"context": context_str, "history": history_str, "question": prep.effective_query},
    )


def _sources(ranked: List[Dict[str, Any]]) -> List[SourceDocument]:
    return [
        SourceDocument(content=r["text"], metadata=r.get("meta", {}), relevance_score=round(float(r["score"]), 4))
        for r in ranked
    ]


async def _remember_profile(prep: Prepared) -> None:
    """Ekstraksi fakta profil pengguna dari pertanyaan (di thread terpisah; gagal tidak boleh menggagalkan jawaban)."""
    try:
        from app.api.deps import get_user_profile_memory_service

        svc = get_user_profile_memory_service()
        await asyncio.to_thread(
            svc.extract_and_remember, user_id=prep.user_scope, text=prep.sanitized_question,
            source_session=prep.session_id,
        )
    except Exception as exc:
        logger.debug(f"Memory extraction skipped: {exc}")


async def _store_in_cache(
    service: Any, req: RAGQueryRequest, prep: Prepared, answer: str, sources: List[SourceDocument], *, evaluate: bool
) -> None:
    if not is_cacheable_answer(answer, sources, query=prep.effective_query):
        return
    await service.cache_service.store(
        query=prep.effective_query, answer=answer, sources=[s.model_dump() for s in sources],
        query_vector=prep.query_vector, tenant_id=req.tenant_id,
    )
    if evaluate:
        schedule_ragas_eval(
            question=prep.sanitized_question, answer=answer, contexts=[s.content for s in sources],
            redis_client=service.evaluation_service.redis_client, session_id=prep.session_id,
        )


# jalur non-stream
async def execute_query(service: Any, req: RAGQueryRequest) -> Tuple[RAGQueryResponse, LatencyBreakdown]:
    """Satu-satunya implementasi query non-stream (dipakai query_rag dan query_rag_graph)."""
    start_total = time.perf_counter()
    trace.get_current_span().set_attribute("rag.question_length", len(req.question))
    trace.get_current_span().set_attribute("rag.top_k", req.top_k)
    prep = await prepare_turn(service, req, start_total)
    turn = {"session_id": prep.session_id, "start_total": start_total, "user_id": prep.user_id}

    if prep.terminal is not None:
        t = prep.terminal
        extra = {"cache_lookup_ms": t.cache_lookup_ms} if t.cache_lookup_ms is not None else {}
        return await finish_turn(
            service, req, answer=t.answer, sources=t.sources, remember_question=t.remember_question,
            cache_hit=t.cache_hit, metrics=t.metrics, confidence_score=t.confidence_score, **extra, **turn,
        )

    gate = await retrieve_and_gate(service, req, prep)
    timing = {"retrieval_ms": gate.retrieval_ms, "rerank_ms": gate.rerank_ms}
    if not gate.is_confident:
        return await finish_turn(
            service, req, answer=not_found_message(), remember_question=prep.sanitized_question,
            confidence_score=gate.confidence, **timing, **turn,
        )

    bundle = build_prompt(service, req, prep, gate)
    if bundle is None:
        return await finish_turn(
            service, req, answer=INJECTION_MESSAGE, remember_question=prep.sanitized_question,
            confidence_score=0.0, **timing, **turn,
        )

    t_llm = time.perf_counter()
    with tracer.start_as_current_span("rag.llm_generate") as sp:
        sp.set_attribute("rag.model", settings.DEFAULT_MODEL or "")
        raw_answer, structured = await generate_raw_answer(bundle.prompt, bundle.inputs)
    llm_ms = round((time.perf_counter() - t_llm) * 1000, 2)

    clean = await finalize_answer(
        service.guardrail_service, raw_answer, context_str=bundle.context_str,
        contexts=[r["text"] for r in bundle.safe_ranked], question=prep.effective_query,
        history_str=bundle.history_str,
    )
    refused = is_refusal(clean) or (structured is not None and structured.not_found)
    if refused:
        sources: List[SourceDocument] = []
    else:
        sources = _sources(bundle.safe_ranked)
        clean += service.prompt_builder.build_source_references(bundle.safe_ranked, clean)

    await _remember_profile(prep)
    await _store_in_cache(service, req, prep, clean, sources, evaluate=True)

    return await finish_turn(
        service, req, answer=clean, sources=sources, remember_question=prep.sanitized_question,
        llm_ms=llm_ms, cache_lookup_ms=0.0, confidence_score=gate.confidence, **timing, **turn,
    )


# jalur stream (SSE)
def _sse(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(payload)}\n\n"


async def execute_stream(service: Any, req: RAGQueryRequest) -> AsyncGenerator[str, None]:
    """Stream SSE: tahap bersama identik dengan execute_query; hanya tahap generate yang berupa token-demi-token."""
    start_total = time.perf_counter()
    prep = await prepare_turn(service, req, start_total)
    tenant = req.tenant_id

    def total_ms() -> float:
        return round((time.perf_counter() - start_total) * 1000, 2)

    async def observe(answer: str, sources_: List[SourceDocument], *, cache_hit: bool = False, llm_ms: Optional[float] = None,
                      corrected: bool = False, retrieval_ms: Optional[float] = None, rerank_ms: Optional[float] = None) -> None:
        """Telemetri jalur stream: definisi metrik yang sama dengan jalur non-stream (finish_turn)."""
        try:
            await asyncio.to_thread(
                service.evaluation_service.evaluate, question=req.question, answer=answer, sources=sources_,
                cache_hit=cache_hit, llm_ms=llm_ms, total_ms=total_ms(), refused=is_refusal(answer),
                retrieval_ms=retrieval_ms, rerank_ms=rerank_ms, stream=True, corrected=corrected,
            )
        except Exception as exc:  # telemetri tidak boleh memutus jawaban
            logger.debug(f"Telemetri stream gagal: {exc}")

    async def remember(answer: str) -> None:
        if prep.sanitized_question:
            await asyncio.to_thread(
                service.memory_service.add_interaction, prep.session_id, prep.sanitized_question, answer, tenant_id=tenant
            )

    if prep.terminal is not None:
        t = prep.terminal
        if t.remember_question is not None:
            await remember(t.answer)
        await observe(t.answer, t.sources or [], cache_hit=t.cache_hit)
        if t.cache_hit:
            yield _sse({"stage": "sources", "sources": [s.model_dump() for s in t.sources], "cache_hit": True})
            yield _sse({"stage": "token", "token": t.answer, "ttft_ms": t.cache_lookup_ms if t.cache_lookup_ms is not None else 1.0})
            yield _sse({"stage": "done", "session_id": prep.session_id, "total_ms": total_ms(), "cache_hit": True})
        else:
            yield _sse({"stage": "token", "token": t.answer, "done": True})
            yield _sse({"stage": "done", "session_id": prep.session_id, "total_ms": total_ms()})
        return

    yield _sse({"stage": "status", "message": "Mencari dokumen referensi di Qdrant & FlashRank..."})
    gate = await retrieve_and_gate(service, req, prep)
    if not gate.is_confident:
        refusal = not_found_message()
        await remember(refusal)
        await observe(refusal, [], retrieval_ms=gate.retrieval_ms, rerank_ms=gate.rerank_ms)
        yield _sse({"stage": "token", "token": refusal, "done": True})
        yield _sse({"stage": "done", "session_id": prep.session_id, "total_ms": total_ms()})
        return

    bundle = build_prompt(service, req, prep, gate)
    if bundle is None:
        yield _sse({"stage": "token", "token": INJECTION_MESSAGE, "done": True})
        yield _sse({"stage": "done", "session_id": prep.session_id, "total_ms": total_ms()})
        return

    sources = _sources(bundle.safe_ranked)
    yield _sse({"stage": "sources", "sources": [s.model_dump() for s in sources], "cache_hit": False})

    t_llm = time.perf_counter()
    # Fallback ke model cadangan hanya bila model utama gagal sebelum token pertama terkirim.
    first_token_sent = False
    stream_failed = False
    complete_answer = ""
    fallback = resolve_fallback_model()
    attempts = [settings.DEFAULT_MODEL or "qwen3.5:4b"] + ([fallback] if fallback else [])
    for attempt_no, model_name in enumerate(attempts):
        try:
            chain = bundle.prompt | get_chat_model(model=model_name, temperature=0.0, max_tokens=settings.LLM_MAX_OUTPUT_TOKENS) | StrOutputParser()
            async for chunk in chain.astream(bundle.inputs):
                if not chunk:
                    continue
                payload: Dict[str, Any] = {"stage": "token", "token": chunk}
                if not first_token_sent:
                    payload["ttft_ms"] = total_ms()
                    first_token_sent = True
                complete_answer += chunk
                yield _sse(payload)
            break
        except Exception as exc:
            logger.warning(f"RAG stream model '{model_name}' failed: {exc}")
            if first_token_sent or attempt_no == len(attempts) - 1:
                stream_failed = True
                yield _sse({"stage": "error", "message": "Generasi jawaban terhenti."})
                break

    # Audit grounding pasca-generate (setara jalur non-stream). Token sudah terkirim, jadi bila jawaban
    # perlu dikoreksi/ditolak, klien menerima event "replace" berisi jawaban final dan sumber yang berlaku.
    corrected = False
    if complete_answer.strip() and not stream_failed:
        clean = await finalize_answer(
            service.guardrail_service, complete_answer, context_str=bundle.context_str,
            contexts=[r["text"] for r in bundle.safe_ranked], question=prep.effective_query,
            history_str=bundle.history_str,
        )
        if clean.strip() != complete_answer.strip():
            corrected = True
            complete_answer = clean
            if is_refusal(clean):
                sources = []
            references = "" if is_refusal(clean) else service.prompt_builder.build_source_references(bundle.safe_ranked, clean)
            complete_answer += references
            yield _sse({"stage": "replace", "answer": complete_answer, "sources": [s.model_dump() for s in sources]})

    if not corrected:
        references = service.prompt_builder.build_source_references(bundle.safe_ranked, complete_answer)
        complete_answer += references
        if references:
            yield _sse({"stage": "token", "token": references})
    await remember(complete_answer)
    await observe(
        complete_answer, sources, llm_ms=round((time.perf_counter() - t_llm) * 1000, 2), corrected=corrected,
        retrieval_ms=gate.retrieval_ms, rerank_ms=gate.rerank_ms,
    )
    await _remember_profile(prep)
    await _store_in_cache(service, req, prep, complete_answer, sources, evaluate=False)
    yield _sse({"stage": "done", "session_id": prep.session_id, "total_ms": total_ms()})
