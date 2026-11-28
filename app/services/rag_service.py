"""Backward compatibility facade for RAGService.

Re-exports from modular package app.services.rag.
"""

from app.services.rag import (
    RAGService,
    DEFAULT_CORPUS,
    load_default_corpus,
    is_broad_query,
    evaluate_compound_confidence,
    HybridRetriever,
    ScoreFusionEngine,
    RAGPromptBuilder,
    DocumentIngestionEngine,
)

__all__ = [
    "RAGService",
    "DEFAULT_CORPUS",
    "load_default_corpus",
    "is_broad_query",
    "evaluate_compound_confidence",
    "HybridRetriever",
    "ScoreFusionEngine",
    "RAGPromptBuilder",
    "DocumentIngestionEngine",
]
