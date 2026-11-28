"""Kebijakan jawaban bersama: pesan not-found, normalisasi penolakan, dan kelayakan cache."""

import re
from decimal import Decimal
from typing import Optional, Sequence

from app.core.config import settings

NOT_FOUND_SIGNALS = (
    "tidak tersedia dalam dokumen", "tidak ditemukan dalam dokumen",
    "tidak dapat membantu", "tidak ada informasi", "tidak terdapat informasi",
)
_SHORT_ANSWER_LIMIT = 140


def not_found_message() -> str:
    return settings.NOT_FOUND_MESSAGE


def is_refusal(answer: str) -> bool:
    """True bila jawaban adalah pesan not-found baku (dengan atau tanpa tambahan di belakangnya)."""
    base = settings.NOT_FOUND_MESSAGE.strip().rstrip(".").lower()
    return (answer or "").strip().lower().startswith(base)


def normalize_not_found(answer: str) -> str:
    """Seragamkan jawaban pendek bernada 'tidak ada informasi' menjadi pesan not-found baku."""
    norm = (answer or "").lower().strip()
    if is_refusal(answer) or (len(norm) < _SHORT_ANSWER_LIMIT and any(s in norm for s in NOT_FOUND_SIGNALS)):
        return settings.NOT_FOUND_MESSAGE
    return answer


_ANSWER_NUMBER_RE = re.compile(r"\d[\d.,]*\d|\d")
_VERIFIED_OPS = ("difference", "ratio", "percentage", "growth")


def calculation_is_consistent(query: Optional[str], answer: str, sources: Sequence) -> bool:
    """False bila kueri berupa hitungan biner yang bisa diverifikasi, tetapi hasil deterministik tidak muncul di jawaban.

    Jawaban salah hitung tidak boleh masuk cache karena akan disajikan berulang. Bila tidak ada yang bisa
    diverifikasi (bukan kueri hitung / operand tidak ditemukan), jawaban dianggap konsisten.
    """
    if not query:
        return True
    from app.services.rag.math_engine import DeterministicMathEngine, parse_decimal_safe

    if DeterministicMathEngine.detect_operation(query) not in _VERIFIED_OPS:
        return True
    docs = [{"text": getattr(s, "content", None) or (s.get("text") if isinstance(s, dict) else "") or ""} for s in sources]
    computed = DeterministicMathEngine.verify_and_compute(query, docs)
    if not computed:
        return True
    first = _ANSWER_NUMBER_RE.search(computed["result"].replace("Rp", ""))
    expected = parse_decimal_safe(first.group(0)) if first else None
    if expected is None:
        return True
    for raw in _ANSWER_NUMBER_RE.findall(answer):
        got = parse_decimal_safe(raw)
        if got is not None and abs(got - expected) <= max(Decimal("0.01"), abs(expected) * Decimal("0.0005")):
            return True
    return False


def is_cacheable_answer(answer: str, sources: Sequence, query: Optional[str] = None) -> bool:
    if not (bool(answer) and len(sources) > 0 and "tidak ditemukan" not in answer.lower()):
        return False
    return calculation_is_consistent(query, answer, sources)
