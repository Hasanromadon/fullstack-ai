"""Corrective RAG (CRAG) Evaluator & Knowledge Refinement Engine.

Mengimplementasikan arsitektur Corrective Retrieval-Augmented Generation (Yan et al., 2024):
1. Tri-State Retrieval Evaluator: CORRECT, AMBIGUOUS, INCORRECT.
2. Decompose-and-Recompose: Sentence-level Knowledge Stripping pada status AMBIGUOUS.
3. Disambiguation / Clarification fallback ketika retrieval INCORRECT.
"""

import enum
import logging
import re
from typing import Any, Dict, List, Set, Tuple

from app.services.rag.sparse import GLOBAL_STOPWORDS

logger = logging.getLogger(__name__)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")
_TOKEN_RE = re.compile(r"[a-z0-9_]+", re.IGNORECASE)


class CRAGAction(str, enum.Enum):
    CORRECT = "correct"        # Dokumen relevan, langsung lolos ke generator
    AMBIGUOUS = "ambiguous"    # Dokumen ambigu/parsial, perlu Knowledge Refinement
    INCORRECT = "incorrect"    # Dokumen tidak relevan, perlu retry/klarifikasi


def _tokenize(text: str) -> Set[str]:
    return set(_TOKEN_RE.findall(text.lower())) - GLOBAL_STOPWORDS


class CRAGEvaluator:
    """Evaluator tri-state dan mesin pemurnian pengetahuan (Knowledge Refinement)."""

    def __init__(
        self,
        upper_threshold: float = 0.45,
        lower_threshold: float = 0.25,
        strip_min_overlap: int = 1,
    ):
        self.upper_threshold = upper_threshold
        self.lower_threshold = lower_threshold
        self.strip_min_overlap = strip_min_overlap

    def evaluate_retrieval(
        self, top_ranked: List[Dict[str, Any]], query: str = ""
    ) -> Tuple[CRAGAction, float]:
        """
        Mengevaluasi hasil retrieval menjadi salah satu dari 3 status CRAG:
        - CORRECT: Bukti kuat (score >= upper_threshold atau compound score >= 0.70).
        - AMBIGUOUS: Bukti moderat/meragukan (lower_threshold <= score < upper_threshold).
        - INCORRECT: Bukti sangat lemah atau kosong (score < lower_threshold).
        """
        if not top_ranked:
            return CRAGAction.INCORRECT, 0.0

        top_score = float(top_ranked[0].get("score", 0.0))

        # 1. Ambang batas atas: Langsung CORRECT
        if top_score >= self.upper_threshold:
            return CRAGAction.CORRECT, top_score

        # 2. Compound Evidence: Jika 2 dokumen teratas saling melengkapi
        if len(top_ranked) >= 2:
            s1 = float(top_ranked[0].get("score", 0.0))
            s2 = float(top_ranked[1].get("score", 0.0))
            if s1 >= 0.38 and (s1 + s2) >= 0.70:
                return CRAGAction.CORRECT, top_score

        # 3. Ambang batas moderat: AMBIGUOUS
        if top_score >= self.lower_threshold:
            return CRAGAction.AMBIGUOUS, top_score

        # 4. Ambang batas bawah: INCORRECT
        return CRAGAction.INCORRECT, top_score

    def refine_knowledge_strips(
        self, documents: List[Dict[str, Any]], query: str
    ) -> Tuple[List[Dict[str, Any]], bool]:
        """
        Decompose-and-Recompose (Knowledge Refinement):
        Memecah dokumen menjadi strip kalimat/baris terpisah, membuang strip yang tidak relevan,
        dan merekomposisi kembali strip yang relevan menjadi dokumen internal yang murni.
        
        Returns:
            (refined_documents, has_valid_knowledge)
        """
        query_tokens = _tokenize(query)
        if not query_tokens:
            return documents, bool(documents)
        # Kueri panjang butuh overlap lebih dari satu kata agar strip dianggap relevan.
        min_overlap = max(self.strip_min_overlap, 2) if len(query_tokens) >= 5 else self.strip_min_overlap

        refined_docs: List[Dict[str, Any]] = []
        total_kept_strips = 0

        for doc in documents:
            text = doc.get("text", "")
            is_table = "|" in text and text.count("\n") >= 2

            if is_table:
                # Untuk tabel, strip per baris
                lines = text.strip().splitlines()
                header = [lines[0]] if lines else []
                if len(lines) > 1 and re.match(r"^\s*\|?\s*[-:]+", lines[1]):
                    header.append(lines[1])
                    data_lines = lines[2:]
                else:
                    data_lines = lines[1:]

                matching_rows = []
                for row in data_lines:
                    row_tokens = _tokenize(row)
                    if len(row_tokens & query_tokens) >= min_overlap:
                        matching_rows.append(row)

                if matching_rows:
                    recomposed_table = "\n".join(header + matching_rows)
                    new_doc = dict(doc)
                    new_doc["text"] = recomposed_table
                    new_doc["crag_refined"] = True
                    refined_docs.append(new_doc)
                    total_kept_strips += len(matching_rows)
            else:
                # Untuk teks naratif, strip per kalimat
                sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(text) if s.strip()]
                matching_sentences = []
                for s_idx, sent in enumerate(sentences):
                    sent_tokens = _tokenize(sent)
                    overlap = len(sent_tokens & query_tokens)
                    # Kalimat pertama tetap disimpan jika ada overlap parsial (hanya untuk kueri pendek; pada kueri panjang
                    # satu kata yang kebetulan sama bukan bukti relevansi)
                    if overlap >= min_overlap or (s_idx == 0 and overlap > 0 and len(query_tokens) <= 3):
                        matching_sentences.append(sent)

                if matching_sentences:
                    recomposed_text = " ".join(matching_sentences)
                    new_doc = dict(doc)
                    new_doc["text"] = recomposed_text
                    new_doc["crag_refined"] = True
                    refined_docs.append(new_doc)
                    total_kept_strips += len(matching_sentences)

        has_valid = total_kept_strips > 0 and len(refined_docs) > 0
        logger.info(
            f"CRAG Refinement: {len(documents)} docs didekomposisi -> "
            f"{len(refined_docs)} docs murni ({total_kept_strips} strip dipertahankan, valid={has_valid})"
        )
        return (refined_docs if has_valid else documents), has_valid

    @staticmethod
    def generate_clarification_message(
        question: str, available_sources: List[str]
    ) -> str:
        """Membuat pesan klarifikasi / panduan terarah jika retrieval berstatus INCORRECT."""
        if not available_sources:
            return "Informasi tidak ditemukan dalam dokumen resmi perusahaan."

        unique_sources = sorted(set(available_sources))[:3]
        sources_list = ", ".join(unique_sources)
        return (
            f"Informasi spesifik mengenai pertanyaan Anda tidak ditemukan secara meyakinkan "
            f"pada dokumen acuan. Dokumen resmi yang saat ini tersedia mencakup: {sources_list}. "
            f"Silakan sesuaikan pertanyaan Anda agar merujuk pada topik atau dokumen tersebut."
        )


_default_crag = CRAGEvaluator()


def evaluate_crag_retrieval(
    top_ranked: List[Dict[str, Any]], query: str = ""
) -> Tuple[CRAGAction, float]:
    """Helper global untuk evaluasi tri-state CRAG."""
    return _default_crag.evaluate_retrieval(top_ranked, query=query)


def refine_crag_knowledge(
    documents: List[Dict[str, Any]], query: str
) -> Tuple[List[Dict[str, Any]], bool]:
    """Helper global untuk dekomposisi dan pemurnian pengetahuan CRAG."""
    return _default_crag.refine_knowledge_strips(documents, query)
