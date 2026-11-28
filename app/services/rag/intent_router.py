"""Router intent: penyaring basa-basi dan pengklasifikasi kompleksitas kueri.

Memfilter interaksi basa-basi (< 5 ms) dan mengklasifikasikan kompleksitas kueri (Adaptive RAG)
agar query sederhana tidak terbebani overhead HyDE atau multi-subquery.
"""

import enum
import logging
import re
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

GRATITUDE_TOKENS = {
    "ok", "oke", "terima", "kasih", "terimakasih", "makasih", "thanks", "thank", "you",
    "siap", "baik", "noted", "sip", "mantap", "cool", "ty", "thx", "k", "okey", "okeh",
    "banyak", "ya", "mas", "mbak", "pak", "bu", "min", "bang", "gan", "kak", "sama",
    "atas", "bantuannya", "bantuan", "infonya", "informasi", "informasinya",
    "penjelasan", "penjelasannya", "jawabannya", "responnya", "sangat", "membantu"
}

GREETING_TOKENS = {
    "halo", "hai", "hi", "hello", "hei", "hey", "selamat", "pagi", "siang", "sore", "malam",
    "assalamualaikum", "assalamu", "alaikum", "admin", "asisten", "min"
}

GRATITUDE_RESPONSE = (
    "Sama-sama! Senang bisa membantu. Silakan tanyakan kembali jika Anda membutuhkan "
    "informasi atau analisis lain dari dokumen yang tersedia."
)

GREETING_RESPONSE = (
    "Halo! Saya Asisten Pengetahuan Dokumen Resmi Enterprise. "
    "Silakan tanyakan informasi atau analisis data dari dokumen yang tersedia di sistem."
)


class ConversationalIntentRouter:
    """Fast-Path Router untuk memilah pesan non-dokumen sebelum memanggil retriever/LLM."""

    @classmethod
    def check_fast_path(cls, text: str) -> Optional[Tuple[str, str]]:
        """Mendeteksi apakah pesan adalah salam murni atau ucapan terima kasih.
        
        Returns:
            (response_text, intent_name) jika fast-path terdeteksi, atau None jika perlu retrieval dokumen.
        """
        if not text or not text.strip():
            return None

        # Hapus tanda baca dan pisahkan kata
        cleaned = re.sub(r"[^\w\s]", " ", text).lower().strip()
        words = cleaned.split()
        if not words:
            return None

        # Cek jika seluruh kata adalah komponen ucapan terima kasih / closing
        if all(w in GRATITUDE_TOKENS for w in words):
            return GRATITUDE_RESPONSE, "gratitude"

        # Cek jika memuat kata kunci gratitude tanpa pertanyaan eksplisit
        has_gratitude = any(w in {"terima", "terimakasih", "makasih", "thanks", "thank"} for w in words)
        has_question = any(w in {"apa", "apakah", "bagaimana", "gimana", "berapa", "kapan", "dimana", "kemana", "kenapa", "mengapa", "siapa"} for w in words) or "?" in text
        if has_gratitude and not has_question and len(words) <= 10:
            return GRATITUDE_RESPONSE, "gratitude"

        # Cek jika seluruh kata adalah komponen sapaan / greeting
        if all(w in GREETING_TOKENS for w in words):
            return GREETING_RESPONSE, "greeting"

        return None


class QueryComplexityTier(str, enum.Enum):
    TIER_0_CONVERSATIONAL = "tier_0_conversational"  # Salam/Basa-basi (0 ms, zero retrieval)
    TIER_1_DIRECT_FACTOID = "tier_1_direct_factoid"  # Lookup entitas tunggal cepat (tanpa HyDE overhead)
    TIER_2_COMPLEX_MULTI_HOP = "tier_2_complex_multi_hop"  # Kueri komparatif, superlatif, multi-klausa


_COMPLEX_PATTERNS = [
    r"\b(bandingkan|perbedaan|komparasi|dibandingkan|compare|versus|\bvs\b)\b",
    r"\b(tertinggi|terendah|terbesar|terkecil|paling|highest|lowest|maximum|minimum)\b",
    r"\b(jumlahkan|total|akumulasi|rata-?rata|average|mean|selisih|growth)\b",
    r"\b(hubungan\s+antara|korelasi|analisis\s+mendalam|dampak\s+dari)\b",
]


class AdaptiveComplexityRouter:
    """Adaptive RAG: Klasifikasi tingkat kompleksitas kueri untuk mengoptimalkan jalur eksekusi."""

    @classmethod
    def classify_complexity(cls, query: str, history_len: int = 0) -> QueryComplexityTier:
        fast_path = ConversationalIntentRouter.check_fast_path(query)
        if fast_path is not None:
            return QueryComplexityTier.TIER_0_CONVERSATIONAL

        q_lower = query.lower().strip()
        # Jika kueri memuat pola komparasi, agregasi, superlatif, atau multi-tanda tanya
        if query.count("?") >= 2 or any(re.search(pat, q_lower) for pat in _COMPLEX_PATTERNS):
            return QueryComplexityTier.TIER_2_COMPLEX_MULTI_HOP

        # Jika ada multi-klausa dengan kata tanya terpisah
        if re.search(r"\b(?:dan|serta|;)\b", q_lower) and re.search(r"\b(?:apa|berapa|bagaimana|what|how)\b", q_lower):
            from app.services.rag.pipeline_state import detect_sub_queries
            if len(detect_sub_queries(query)) > 1:
                return QueryComplexityTier.TIER_2_COMPLEX_MULTI_HOP

        # Default ke lookup entitas tunggal langsung
        return QueryComplexityTier.TIER_1_DIRECT_FACTOID


def classify_query_complexity(query: str, history_len: int = 0) -> QueryComplexityTier:
    """Helper global untuk Adaptive RAG complexity classification."""
    return AdaptiveComplexityRouter.classify_complexity(query, history_len=history_len)
