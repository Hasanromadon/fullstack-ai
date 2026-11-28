"""Factory functions untuk node-node dalam LangGraph RAG Pipeline."""

import asyncio
import inspect
import logging
import time

from app.core.config import settings
from app.services.rag.answer_generation import finalize_answer, generate_raw_answer
from app.services.rag.answer_policy import is_refusal, not_found_message
from app.services.rag.pipeline_state import RAGPipelineState, detect_sub_queries
from app.core.tenant_scope import retrieval_scope

logger = logging.getLogger(__name__)


def make_rewrite_node(query_rewriter):
    async def rewrite(state: RAGPipelineState) -> RAGPipelineState:
        q = state["question"]
        history = state["history_msgs"]
        effective = state["effective_query"] if state.get("pre_rewritten") else await query_rewriter.rewrite_if_needed(q, history)
        from app.services.rag.intent_router import classify_query_complexity, QueryComplexityTier
        tier = classify_query_complexity(effective, history_len=len(history))
        sub_queries = detect_sub_queries(effective) if tier == QueryComplexityTier.TIER_2_COMPLEX_MULTI_HOP else [effective]
        return {**state, "effective_query": effective, "complexity_tier": tier.value, "sub_queries": sub_queries, "retry_count": 0}
    return rewrite


def make_embed_node(embeddings):
    async def embed(state: RAGPipelineState) -> RAGPipelineState:
        if state.get("query_vector"):
            return state
        vec = await asyncio.to_thread(embeddings.embed_query, state["effective_query"])
        return {**state, "query_vector": vec}
    return embed


def make_retrieve_node(retriever, embeddings=None, query_rewriter=None):
    async def retrieve(state: RAGPipelineState) -> RAGPipelineState:
        from types import SimpleNamespace
        from app.services.rag.confidence_gate import is_broad_query
        from app.services.rag.retrieval_enhancer import enhance_candidate_pool

        broad = is_broad_query(state["effective_query"])

        docs, points = await retriever.retrieve_candidates(
            query_vector=state["query_vector"],
            effective_query=state["effective_query"],
            is_broad=broad,
            candidate_k=state["candidate_k"],
            **retrieval_scope(state),
        )

        hypo_doc = None
        if embeddings is not None:
            svc = SimpleNamespace(retriever=retriever, embeddings=embeddings, query_rewriter=query_rewriter)
            docs, points, hypo_doc = await enhance_candidate_pool(
                service=svc,
                candidate_docs=docs,
                dense_points=points,
                effective_query=state["effective_query"],
                candidate_k=state["candidate_k"],
                source=state.get("source"),
                tenant_id=state.get("tenant_id"),
                filters=state.get("filters"),
                profile_name=state.get("industry_profile"),
                sub_queries=state.get("sub_queries"),
                use_hyde=bool(state.get("use_hyde")),
            )
        return {**state, "candidate_docs": docs, "dense_points": points, "is_broad": broad, "hyde_doc": hypo_doc}
    return retrieve


def make_rerank_node(score_fusion):
    async def rerank(state: RAGPipelineState) -> RAGPipelineState:
        prof_name = state.get("industry_profile")
        kwargs = {"profile_name": prof_name} if prof_name else {}
        rerank_query = f"{state['effective_query']} {state['hyde_doc']}" if state.get("hyde_doc") else state["effective_query"]
        common = {"candidate_docs": state["candidate_docs"], "dense_points": state["dense_points"], **kwargs}
        ranked = await score_fusion.rerank_and_fuse(
            effective_query=rerank_query, is_broad=state["is_broad"], top_k=state["top_k"], **common
        )
        subs = state.get("sub_queries") or []
        if len(subs) > 1:
            bests = await asyncio.gather(*[
                score_fusion.rerank_and_fuse(effective_query=sq, is_broad=False, top_k=1, **common) for sq in subs
            ])
            present = {r["text"] for r in ranked}
            for best in bests:
                if best and best[0]["text"] not in present:
                    present.add(best[0]["text"])
                    ranked.append(best[0])
        return {**state, "top_ranked": ranked}
    return rerank


def make_confidence_node():
    def check_confidence(state: RAGPipelineState) -> RAGPipelineState:
        from app.services.rag.confidence_gate import assess_retrieval
        is_confident, top_conf, ranked = assess_retrieval(
            state["top_ranked"], settings.MIN_RAG_CONFIDENCE_THRESHOLD, query=state["effective_query"]
        )
        return {**state, "is_confident": is_confident, "top_confidence": top_conf, "top_ranked": ranked}
    return check_confidence


def make_generate_node(guardrail_service):
    async def generate(state: RAGPipelineState) -> RAGPipelineState:
        from app.services.rag.prompt_builder import RAGPromptBuilder

        safe_ranked = []
        for r in state["top_ranked"]:
            is_inj, reason = guardrail_service.detect_prompt_injection(r["text"])
            if is_inj:
                logger.warning(f"RAG Security Alert: Indirect Injection terdeteksi: {reason}. Chunk dieliminasi.")
                continue
            safe_ranked.append(r)
        if not safe_ranked:
            return {
                **state, "top_ranked": [], "structured": None,
                "answer": "Informasi tidak dapat ditampilkan karena dokumen sumber terindikasi memuat anomali keamanan (Indirect Prompt Injection).",
            }

        builder = RAGPromptBuilder()
        combined_directive = builder.assemble_auxiliary_directives(
            state.get("user_id"), state["effective_query"], safe_ranked, state.get("candidates", [])
        )

        from app.services.rag.context_compressor import compress_context
        compressed_ranked = compress_context(safe_ranked, state["effective_query"])
        context_str = builder.build_context_string(
            compressed_ranked, profile_name=state.get("industry_profile"), user_profile_directive=combined_directive
        )
        history_str = builder.build_history_string(state["history_msgs"])
        prompt = builder.get_prompt_template()

        raw_answer, structured = await generate_raw_answer(
            prompt, {"context": context_str, "history": history_str, "question": state["effective_query"]}
        )
        clean_answer = await finalize_answer(
            guardrail_service, raw_answer, context_str=context_str,
            contexts=[r["text"] for r in safe_ranked], question=state["effective_query"], history_str=history_str,
        )
        refused = is_refusal(clean_answer) or (structured is not None and structured.not_found)
        if refused:
            final_ranked = []
        else:
            final_ranked = safe_ranked
            clean_answer += builder.build_source_references(safe_ranked, clean_answer)

        try:
            from app.api.deps import get_user_profile_memory_service
            get_user_profile_memory_service().extract_and_remember(
                user_id=state.get("user_id"), text=state["question"], source_session=state.get("session_id")
            )
        except Exception as exc:
            logger.debug(f"Memory extraction skipped: {exc}")

        return {**state, "answer": clean_answer, "structured": structured, "top_ranked": final_ranked}
    return generate


def make_retry_expand_node(embeddings, retriever, score_fusion, query_rewriter=None):
    async def retry_expand(state: RAGPipelineState) -> RAGPipelineState:
        """Perluas candidate pool dan retrieve ulang jika confidence gagal pertama kali."""
        # Tidak pernah mengecilkan kolam: pada candidate_k >= 30 (mis. bawaan 50) tidak ada ruang untuk diperluas.
        expanded_k = min(state["candidate_k"] * 2, max(30, state["candidate_k"]))
        if expanded_k <= state["candidate_k"]:
            return {**state, "retry_count": state["retry_count"] + 1}
        logger.info(f"Confidence gate gagal — retry dengan candidate_k={expanded_k}")
        from app.services.rag.confidence_gate import is_broad_query, assess_retrieval
        broad = is_broad_query(state["effective_query"])
        scope = retrieval_scope(state)
        docs, points = await retriever.retrieve_candidates(
            query_vector=state["query_vector"], effective_query=state["effective_query"],
            is_broad=broad, candidate_k=expanded_k, **scope,
        )
        rerank_kwargs = {"profile_name": scope["profile_name"]} if "profile_name" in scope else {}
        ranked = await score_fusion.rerank_and_fuse(
            candidate_docs=docs, dense_points=points,
            effective_query=state["effective_query"], is_broad=broad, top_k=state["top_k"],
            **rerank_kwargs,
        )
        is_confident, top_conf, ranked = assess_retrieval(
            ranked, settings.MIN_RAG_CONFIDENCE_THRESHOLD, query=state["effective_query"]
        )
        return {
            **state,
            "candidate_docs": docs, "dense_points": points, "top_ranked": ranked,
            "is_confident": is_confident, "top_confidence": top_conf,
            "retry_count": state["retry_count"] + 1,
        }
    return retry_expand


def make_not_found_node():
    def not_found(state: RAGPipelineState) -> RAGPipelineState:
        return {**state, "answer": not_found_message(), "not_found": True}
    return not_found


def _timed(key: str, node):
    async def wrapper(state: RAGPipelineState) -> RAGPipelineState:
        t0 = time.perf_counter()
        out = node(state)
        if inspect.isawaitable(out):
            out = await out
        timings = dict(out.get("timings") or {})
        timings[key] = round(timings.get(key, 0.0) + (time.perf_counter() - t0) * 1000, 2)
        return {**out, "timings": timings}
    return wrapper
