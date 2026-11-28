"""Guardrail dan verifikasi integritas untuk Qdrant Semantic Cache."""

import re
from libs.enterprise_guardrails.nlp.stopwords import GLOBAL_STOPWORDS, INDONESIAN_STOPWORDS
from app.services.taxonomy_service import TaxonomyService

# Pola deteksi pertanyaan waktu vs nominal uang (bilingual ID/EN)
TIME_QUERY_PATTERN = re.compile(
    r'\b(berapa\s+(tahun|hari|bulan|minggu|jam|menit|detik|kali))\b|\bkapan\b'
    r'|\b(how\s+many\s+(years|days|months|weeks|hours|minutes|times))\b|\bwhen\b',
    re.IGNORECASE
)
MONEY_QUERY_PATTERN = re.compile(
    r'\b(berapa\s+(biaya|harga|ongkos|nominal|rupiah|gaji|upah|anggaran|tunjangan|plafon))\b'
    r'|\b(how\s+much|what\s+is\s+the\s+(cost|price|budget|salary|wage|fee))\b',
    re.IGNORECASE
)

# Kamus pasangan polaritas/entitas yang bertolak belakang untuk mencegah False Cache HIT
OPPOSING_ENTITIES = [
    ({"kontrak", "magang", "intern", "freelance"}, {"tetap", "permanent"}),
    ({"boleh", "dapat", "bisa", "diizinkan"}, {"dilarang", "tidak boleh", "tidak bisa", "dibatasi"}),
    ({"wajib", "harus"}, {"opsional", "sukarela", "bebas"}),
    ({"pria", "laki-laki"}, {"wanita", "perempuan"}),
    ({"masuk", "datang"}, {"keluar", "pulang"}),
]

_default_taxonomy = None


def get_default_taxonomy_service() -> TaxonomyService:
    global _default_taxonomy
    if _default_taxonomy is None:
        _default_taxonomy = TaxonomyService()
    return _default_taxonomy


def check_target_dimension_consistency(query: str, answer: str) -> bool:
    """Memvalidasi kesesuaian dimensi antara pertanyaan dan jawaban yang tersimpan di cache.
    Mencegah kasus fatal: Pertanyaan waktu ('Berapa tahun?') dijawab nominal uang ('Rp 5.000.000').
    """
    q_lower = query.lower().strip()
    a_lower = answer.lower().strip()

    # 1. Kueri menanyakan dimensi waktu/durasi (berapa tahun, berapa hari, kapan)
    if TIME_QUERY_PATTERN.search(q_lower):
        has_money = bool(re.search(r'rp\.?\s*[\d\.,]+|\b\d+\s*(juta|ribu|miliar|rupiah)\b', a_lower))
        has_time_unit = bool(re.search(r'\b\d+\s*(tahun|hari|bulan|minggu|jam|menit|kali)\b', a_lower))
        if has_money and not has_time_unit:
            return False

    # 2. Kueri menanyakan nominal finansial (biaya, gaji, anggaran, tunjangan)
    if MONEY_QUERY_PATTERN.search(q_lower):
        has_money = bool(re.search(r'rp\.?\s*[\d\.,]+|\b\d+\s*(juta|ribu|miliar|rupiah)\b', a_lower))
        has_pure_time = bool(re.search(r'^\d+\s*(hari|bulan|tahun)\b', a_lower))
        if has_pure_time and not has_money:
            return False

    return True


def is_cacheable_query(query: str) -> bool:
    """Penjaga kerapatan informasi kueri.
    Menolak kueri buntung / under-specified (misal: 'Berapa tahun?', 'Berapa per tahun?', 'Kapan?').
    Kueri harus memiliki minimal 2 kata konten dan minimal 1 subjek/noun non-temporal.
    """
    clean_words = [w.lower().strip() for w in query.split() if w.isalnum()]
    content_words = [w for w in clean_words if len(w) >= 3 and w not in GLOBAL_STOPWORDS]

    # Minimal harus ada 2 kata konten esensial
    if len(content_words) < 2:
        return False

    # Kata waktu/kuantifikasi saja tanpa subjek nyata tidak boleh di-cache
    TEMPORAL_AND_QUANTIFIERS = {"tahun", "hari", "bulan", "minggu", "waktu", "berapa", "kapan", "biaya", "year", "day", "month", "week", "time", "how", "when", "cost", "price"}
    non_temporal_content = [w for w in content_words if w not in TEMPORAL_AND_QUANTIFIERS]
    if len(non_temporal_content) < 1:
        return False

    # Kueri yang bergantung pada konteks sebelumnya (diawali kata ganti penunjuk tanpa entitas mandiri)
    PRONOUNS = {"itu", "tersebut", "dia", "tadi"}
    if clean_words and clean_words[0] in PRONOUNS and len(content_words) <= 2:
        return False

    return True


def check_semantic_divergence(query_a: str, query_b: str) -> bool:
    """Mengecek apakah dua kalimat memiliki entitas polaritas yang bertolak belakang.
    Mencegah kasus kueri ber-cosine tinggi tapi maksudnya berkebalikan (misal: tetap vs kontrak).
    """
    words_a = set(query_a.lower().split())
    words_b = set(query_b.lower().split())

    for set_x, set_y in OPPOSING_ENTITIES:
        has_x_a = bool(words_a & set_x)
        has_y_a = bool(words_a & set_y)
        has_x_b = bool(words_b & set_x)
        has_y_b = bool(words_b & set_y)

        if (has_x_a and has_y_b) or (has_y_a and has_x_b):
            return True
    return False


def check_core_entity_retention(new_query: str, cached_query: str) -> bool:
    """Fungsi pembungkus kompatibilitas yang didelegasikan ke dynamic TaxonomyService."""
    is_valid, _, _ = get_default_taxonomy_service().check_entity_containment(new_query, cached_query)
    return is_valid
