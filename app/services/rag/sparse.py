import re
import zlib
from typing import Dict
from qdrant_client.models import SparseVector
from libs.enterprise_guardrails.nlp.stopwords import GLOBAL_STOPWORDS, INDONESIAN_STOPWORDS
from app.core.config import settings

_TOKEN_RE = re.compile(r'\b[a-zA-Z0-9]{3,}\b')


def encode_sparse(text: str) -> SparseVector:
    """Mengubah teks menjadi vektor sparse berbasis term-frequency dan CRC32 hashing.
    
    Menghilangkan stopwords bilingual (Indonesia Tala + Inggris standard) dan token di bawah 3 karakter.
    Indeks di-hash secara deterministik ke dalam rentang [0, settings.SPARSE_HASH_BUCKETS).
    """
    if not text:
        return SparseVector(indices=[], values=[])

    tokens = _TOKEN_RE.findall(text.lower())
    freq: Dict[int, float] = {}
    for token in tokens:
        if token in GLOBAL_STOPWORDS:
            continue
        idx = zlib.crc32(token.encode("utf-8")) % settings.SPARSE_HASH_BUCKETS
        freq[idx] = freq.get(idx, 0.0) + 1.0

    if not freq:
        return SparseVector(indices=[], values=[])

    # Sort indices for deterministic ordering
    sorted_indices = sorted(freq.keys())
    values = [freq[i] for i in sorted_indices]
    return SparseVector(indices=sorted_indices, values=values)


class SparseEncoder:
    """Encoder sparse untuk pipeline RAG."""

    def encode(self, text: str) -> SparseVector:
        return encode_sparse(text)
