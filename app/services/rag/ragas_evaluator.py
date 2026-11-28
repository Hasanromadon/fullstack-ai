"""Background ragas evaluator — LLM-as-judge, dijalankan async setelah response dikirim ke user."""
import asyncio
import logging
from typing import List, Optional

logger = logging.getLogger(__name__)


async def run_ragas_evaluation(
    question: str,
    answer: str,
    contexts: List[str],
    redis_client=None,
    session_id: Optional[str] = None,
) -> None:
    """
    Jalankan ragas faithfulness + answer_relevancy di background.
    Hasilnya disimpan ke Redis; tidak memblokir response ke user.

    Dipanggil via asyncio.create_task() setelah response dikirim.
    """
    if not contexts:
        return

    try:
        from ragas.metrics.collections import Faithfulness, AnswerRelevancy
        from ragas.llms import llm_factory
        from ragas.embeddings import embedding_factory
        from ragas import SingleTurnSample
        from app.core.config import settings
        from app.services.llm_provider import get_openai_client

        openai_client = get_openai_client()
        ragas_llm = llm_factory(model=settings.DEFAULT_MODEL, provider="openai", client=openai_client)
        ragas_embeddings = embedding_factory(
            model=settings.EMBEDDING_MODEL,
            provider="openai",
            client=openai_client,
        )

        sample = SingleTurnSample(
            user_input=question,
            response=answer,
            retrieved_contexts=contexts,
        )

        faithfulness_metric = Faithfulness(llm=ragas_llm)
        relevancy_metric = AnswerRelevancy(llm=ragas_llm, embeddings=ragas_embeddings)

        if hasattr(faithfulness_metric, "single_turn_ascore"):
            faith_score = await faithfulness_metric.single_turn_ascore(sample)
        else:
            try:
                faith_score = await faithfulness_metric.ascore(sample)
            except TypeError:
                faith_score = await faithfulness_metric.ascore(user_input=question, response=answer, retrieved_contexts=contexts)

        if hasattr(relevancy_metric, "single_turn_ascore"):
            rel_score = await relevancy_metric.single_turn_ascore(sample)
        else:
            try:
                rel_score = await relevancy_metric.ascore(sample)
            except TypeError:
                rel_score = await relevancy_metric.ascore(user_input=question, response=answer, retrieved_contexts=contexts)

        logger.info(
            f"[ragas] session={session_id} faithfulness={faith_score:.3f} answer_relevancy={rel_score:.3f}"
        )

        if redis_client:
            try:
                pipe = redis_client.pipeline()
                pipe.incr("rag:ragas:eval_count")
                pipe.incrbyfloat("rag:ragas:sum_faithfulness", faith_score)
                pipe.incrbyfloat("rag:ragas:sum_relevancy", rel_score)
                pipe.execute()
            except Exception as e:
                logger.debug(f"Gagal simpan ragas score ke Redis: {e}")

    except Exception as e:
        logger.warning(f"ragas background evaluation gagal: {e}")


def schedule_ragas_eval(
    question: str,
    answer: str,
    contexts: List[str],
    redis_client=None,
    session_id: Optional[str] = None,
) -> None:
    """Fire-and-forget: jadwalkan ragas eval tanpa memblokir caller."""
    try:
        from app.core.config import settings
        if not getattr(settings, "RAGAS_EVAL_ENABLED", False):
            return
        loop = asyncio.get_event_loop()
        if loop.is_running():
            asyncio.create_task(run_ragas_evaluation(
                question=question,
                answer=answer,
                contexts=contexts,
                redis_client=redis_client,
                session_id=session_id,
            ))
    except Exception as e:
        logger.debug(f"Gagal jadwalkan ragas eval: {e}")
