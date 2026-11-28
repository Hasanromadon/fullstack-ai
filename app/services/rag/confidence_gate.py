import re
from typing import List, Dict, Any, Tuple

BROAD_QUERY_PATTERNS = [
    r'\bSOP\b',
    r'\b(apa\s+itu|apakah\s+itu|definisi|pengertian)\s+([a-zA-Z0-9_-]+)',
    r'\b(membahas\s+apa|tentang\s+apa|mengenai\s+apa|isinya\s+apa|terkait\s+apa)\b',
    r'\b((apa\s+saja\s+(aturan|isi|kebijakan|topik|ketentuan|pasal|cakupan|bab))|((aturan|isi|kebijakan|topik|ketentuan|pasal|cakupan|bab)\s+apa\s+saja))\b',
    r'\b(\w*rangkum\w*|\w*ringkas\w*|overview|summary|garis\s+besar|seluk\s+beluk)\b',
    r'\b(isi\s+dari|penjelasan\s+lengkap|ikhtisar)\b',
    r'\b(jelaskan|jabarkan|uraikan)\s+(isi|pokok|ketentuan|garis\s+besar|alur)\b',
    r'\b(what\s+is|what\s+does|tell\s+me\s+about|summarize)\b',
]

SUPERLATIVE_QUERY_PATTERNS = [
    r'\b(tertinggi\w*|terbesar\w*|(?<!batas\s)maksimal\w*|paling\s+tinggi|paling\s+besar)\b',
    r'\b(terendah\w*|terkecil\w*|minimum\w*|paling\s+rendah|paling\s+kecil|paling\s+sedikit)\b',
    r'\b(peringkat\w*|ranking\w*|juara|ekstrem|rekor)\b',
    r'\b(highest|maximum|lowest|minimum|most|least|top\s+\d+|bottom\s+\d+)\b',
]

AGGREGATION_QUERY_PATTERNS = [
    r'\b(jumlah\w*|total\w*|hitung\s+total\w*|akumulasi\w*|rekapitulasi\w*)\b',
    r'\b(rata-?rata\w*|rerata\w*|average|mean)\b',
    r'\b(semua\s+wilayah|seluruh\s+wilayah|semua\s+daerah|seluruh\s+daerah)\b',
    r'\b(sum|calculate\s+total)\b',
]

def is_superlative_query(query: str) -> bool:
    """Mendeteksi apakah kueri menanyakan nilai ekstrem global (misal: tertinggi, terendah)."""
    q = query.lower().strip()
    return any(re.search(pat, q) for pat in SUPERLATIVE_QUERY_PATTERNS)

def is_aggregation_query(query: str) -> bool:
    """Mendeteksi apakah kueri menanyakan agregasi/komputasi data (misal: jumlahkan, total, rata-rata)."""
    q = query.lower().strip()
    return any(re.search(pat, q) for pat in AGGREGATION_QUERY_PATTERNS)

def is_broad_query(query: str) -> bool:
    """Mendeteksi apakah pertanyaan user bersifat umum/makro, superlatif, atau agregasi dokumen."""
    q = query.lower().strip()
    if any(re.search(pat, q) for pat in BROAD_QUERY_PATTERNS):
        return True
    if is_superlative_query(query) or is_aggregation_query(query):
        return True
    return False

def assess_retrieval(
    top_ranked: List[Dict[str, Any]],
    min_confidence: float = 0.45,
    query: str = "",
) -> Tuple[bool, float, List[Dict[str, Any]]]:
    """Evaluasi bukti majemuk (CRAG tri-state). Mengembalikan (yakin, skor, ranked) tanpa memutasi input.

    `ranked` adalah daftar yang boleh dipakai selanjutnya: hasil refinement jika bukti ambigu dimurnikan.
    """
    if not top_ranked:
        return False, 0.0, []

    from app.services.rag.crag_evaluator import CRAGEvaluator, CRAGAction
    from app.core.config import settings
    crag = CRAGEvaluator(upper_threshold=min_confidence, lower_threshold=settings.resolved_crag_lower_threshold)
    action, top_score = crag.evaluate_retrieval(top_ranked, query=query)

    if action == CRAGAction.CORRECT:
        return True, top_score, top_ranked

    if action == CRAGAction.AMBIGUOUS and query:
        refined, has_valid = crag.refine_knowledge_strips(top_ranked, query)
        if has_valid:
            return True, top_score, list(refined)

    return False, top_score, top_ranked


def evaluate_compound_confidence(
    top_ranked: List[Dict[str, Any]],
    min_confidence: float = 0.45,
    query: str = "",
) -> Tuple[bool, float]:
    """Versi ringkas `assess_retrieval` (tanpa daftar hasil refinement)."""
    is_confident, top_score, _ = assess_retrieval(top_ranked, min_confidence, query)
    return is_confident, top_score
