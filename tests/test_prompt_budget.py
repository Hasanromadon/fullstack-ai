"""Konteks dan riwayat prompt dibatasi agar tidak melebihi jendela konteks model."""
from langchain_core.messages import AIMessage, HumanMessage

from app.core.config import settings
from app.services.rag.prompt_builder import RAGPromptBuilder


def _doc(i: int, n: int):
    return {"text": f"DOK{i} " + "x" * n, "meta": {"source": f"s{i}.pdf"}, "score": 1.0 - i / 100}


def test_context_drops_lowest_ranked_over_budget():
    docs = [_doc(i, 2000) for i in range(6)]
    ctx = RAGPromptBuilder.build_context_string(docs)
    assert "DOK0" in ctx and "DOK5" not in ctx
    body = ctx.split("</reference_documents>")[0]
    assert len(body) < settings.RAG_CONTEXT_MAX_CHARS + 1500


def test_first_document_always_kept_even_if_oversized():
    ctx = RAGPromptBuilder.build_context_string([_doc(0, settings.RAG_CONTEXT_MAX_CHARS * 2)])
    assert "DOK0" in ctx


def test_small_context_unchanged():
    ctx = RAGPromptBuilder.build_context_string([_doc(0, 100), _doc(1, 100)])
    assert "DOK0" in ctx and "DOK1" in ctx


def test_history_keeps_latest_within_budget():
    msgs = []
    for i in range(30):
        msgs += [HumanMessage(content=f"tanya{i} " + "a" * 200), AIMessage(content=f"jawab{i} " + "b" * 200)]
    h = RAGPromptBuilder.build_history_string(msgs)
    assert "tanya29" in h and "tanya0 " not in h
    assert len(h) < settings.RAG_HISTORY_MAX_CHARS + 600
