"""Selective Context Compressor — Extractive Pruning untuk mereduksi noise token pada RAG."""

import re
from typing import List, Tuple, Set, Dict, Any, Optional
from app.services.rag.sparse import GLOBAL_STOPWORDS

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")
_NUM_WORD_RE = re.compile(r"\b\d+(?:[.,]\d+)*\b")
_TOKEN_RE = re.compile(r"[a-z0-9_]+", re.IGNORECASE)


def _tokenize(text: str) -> Set[str]:
    tokens = set(_TOKEN_RE.findall(text.lower()))
    return tokens - GLOBAL_STOPWORDS


class ContextCompressor:
    """Kompresor konteks selektif untuk memangkas baris/kalimat non-relevan dari chunk dokumen."""

    def __init__(self, min_length_to_compress: int = 300, max_table_rows: int = 8):
        self.min_length = min_length_to_compress
        self.max_table_rows = max_table_rows

    def compress_table(self, text: str, query_tokens: Set[str]) -> Tuple[str, float]:
        """Kompresi baris tabel markdown: pertahankan header dan baris dengan skor relevansi tertinggi."""
        lines = text.strip().splitlines()
        if len(lines) <= 4:
            return text, 1.0

        header_lines: List[str] = []
        data_rows: List[Tuple[int, str, float]] = []

        # Pisahkan header & separator
        idx = 0
        while idx < len(lines) and ("|" in lines[idx]):
            line = lines[idx]
            if re.match(r"^\s*\|?\s*[-:]+[-| :]*\|?\s*$", line):
                header_lines.append(line)
                idx += 1
                break
            header_lines.append(line)
            idx += 1

        # Jika bukan tabel standar ber-separator, kembalikan teks asli
        if not header_lines or idx >= len(lines):
            return text, 1.0

        # Skor setiap baris data terhadap query
        for row_idx, line in enumerate(lines[idx:]):
            if not line.strip() or "|" not in line:
                continue
            row_tokens = _tokenize(line)
            overlap = len(query_tokens & row_tokens)
            # Boost baris yang memiliki token query atau angka
            num_count = len(_NUM_WORD_RE.findall(line))
            score = float(overlap * 3.0 + (1.0 if num_count > 0 else 0.0))
            data_rows.append((row_idx, line, score))

        if not data_rows:
            return text, 1.0

        # Ambil baris dengan overlap > 0 terlebih dahulu
        relevant_rows = [r for r in data_rows if r[2] >= 3.0]
        if relevant_rows:
            # Urutkan berdasarkan skor tertinggi, ambil maks max_table_rows
            relevant_rows.sort(key=lambda x: x[2], reverse=True)
            chosen_rows = relevant_rows[: self.max_table_rows]
        else:
            # Jika tidak ada overlap langsung (misal pencarian angka atau superlatif), ambil top baris awal dan akhir
            chosen_rows = data_rows[: min(4, len(data_rows))]

        # Susun kembali sesuai urutan baris dokumen asli
        chosen_rows.sort(key=lambda x: x[0])
        kept_lines = header_lines + [r[1] for r in chosen_rows]
        
        # Tambahkan indikator baris terpangkas jika ada yang dipotong
        omitted = len(data_rows) - len(chosen_rows)
        if omitted > 0:
            kept_lines.append(f"| ... ({omitted} baris lainnya dipangkas demi efisiensi) |")

        compressed_text = "\n".join(kept_lines)
        ratio = len(compressed_text) / max(len(text), 1)
        return compressed_text, ratio

    def compress_narrative(self, text: str, query_tokens: Set[str], min_sentences: int = 3) -> Tuple[str, float]:
        """Kompresi teks naratif: pilih kalimat paling relevan berdasarkan lexical affinity dan angka."""
        sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(text) if s.strip()]
        if len(sentences) <= min_sentences:
            return text, 1.0

        scored_sentences: List[Tuple[int, str, float]] = []
        for s_idx, sent in enumerate(sentences):
            sent_tokens = _tokenize(sent)
            overlap = len(query_tokens & sent_tokens)
            has_num = bool(_NUM_WORD_RE.search(sent))
            
            # Kalimat pertama sering memuat topik paragraf
            topical_lead = 1.0 if s_idx == 0 else 0.0
            score = (overlap * 3.0) + (1.5 if has_num else 0.0) + topical_lead
            scored_sentences.append((s_idx, sent, score))

        # Pilih kalimat dengan skor relevansi tertinggi
        scored_sentences.sort(key=lambda x: x[2], reverse=True)
        # Ambil kalimat terbaik (minimal min_sentences, maksimal 60% dari total kalimat)
        keep_count = max(min_sentences, int(len(sentences) * 0.6))
        chosen = scored_sentences[:keep_count]

        # Urutkan kembali sesuai alur narasi dokumen asli
        chosen.sort(key=lambda x: x[0])
        compressed_text = " ".join(item[1] for item in chosen)
        ratio = len(compressed_text) / max(len(text), 1)
        return compressed_text, ratio

    def compress_chunk(self, text: str, query: str) -> Tuple[str, float]:
        """Kompresi satu chunk dokumen secara otomatis (tabel atau narasi)."""
        if len(text) < self.min_length:
            return text, 1.0

        query_tokens = _tokenize(query)
        if not query_tokens:
            return text, 1.0

        # Deteksi format tabel markdown
        is_table = text.count("|") >= 6 and any(re.match(r"^\s*\|?\s*[-:]+[-| :]*\|?\s*$", line) for line in text.splitlines())
        if is_table:
            return self.compress_table(text, query_tokens)
        return self.compress_narrative(text, query_tokens)

    def compress_context_documents(
        self, documents: List[Dict[str, Any]], query: str, max_total_chars: int = 6000
    ) -> List[Dict[str, Any]]:
        """Kompresi kumpulan dokumen kandidat RAG sebelum dimasukkan ke prompt LLM."""
        compressed_docs = []
        for doc in documents:
            original_text = doc.get("text", "")
            comp_text, ratio = self.compress_chunk(original_text, query)
            new_doc = dict(doc)
            new_doc["text"] = comp_text
            new_doc["compression_ratio"] = round(ratio, 3)
            compressed_docs.append(new_doc)
        return compressed_docs


_default_compressor = ContextCompressor()


def compress_context(documents: List[Dict[str, Any]], query: str) -> List[Dict[str, Any]]:
    """Helper global untuk kompresi konteks selektif."""
    return _default_compressor.compress_context_documents(documents, query)
