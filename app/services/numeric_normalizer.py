"""Modul normalisasi dan deteksi format angka pada tabel OCR/dokumen."""

import re
from collections import Counter
from typing import List, Optional, Tuple

_NUMERIC_CELL_RE = re.compile(r"^[\(\-+]?(?:Rp\.?\s*)?[\d.,\s]*\d[\d.,\s%]*\)?$", re.IGNORECASE)
_NUMBER_RE = re.compile(r"^\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{1,2})?$|^\d+(?:[.,]\d{1,2})?$")
_ENUMERATOR_RE = re.compile(r"^\(?[0-9A-Za-z]{1,3}[.)]\)?$")


def _is_numeric(text: str) -> bool:
    """Memeriksa apakah teks sel merupakan angka atau ekspresi numerik."""
    return bool(_NUMERIC_CELL_RE.match(text.strip()))


def _is_amount(text: str) -> bool:
    """Angka sungguhan (nilai/jumlah), bukan penomoran seperti '1.', '(2)', 'a.'."""
    t = text.strip()
    if _ENUMERATOR_RE.match(t):
        return False
    t = re.sub(r"^(?:Rp\.?\s*)", "", t, flags=re.IGNORECASE).rstrip("%").strip()
    if not _NUMBER_RE.match(t):
        return False
    return sum(ch.isdigit() for ch in t) >= 2 or bool(re.search(r"\d[.,]\d", t))


def _parse_number(text: str) -> Optional[Tuple[str, Optional[str], str, Optional[str]]]:
    """-> (digit_integer, thousands_sep, decimals, decimal_sep) atau None bila bukan angka berformat.
    Digit adalah sumber kebenaran; pemisah bisa salah baca sehingga thousands_sep dipilih dari yang terbanyak."""
    t = text.strip()
    if not _NUMBER_RE.match(t):
        return None
    parts = re.split(r"([.,])", t)
    nums, seps = parts[0::2], parts[1::2]
    if not seps:
        return t, None, "", None
    decimals, decimal_sep = "", None
    if len(nums[-1]) != 3 or (len(seps) == 1 and len(nums[0]) > 3):
        decimals, decimal_sep = nums[-1], seps[-1]
        nums, seps = nums[:-1], seps[:-1]
    thousands = max(set(seps), key=seps.count) if seps else None
    return "".join(nums), thousands, decimals, decimal_sep


def _format_number(integer: str, thousands: Optional[str], decimals: str, decimal_sep: Optional[str]) -> str:
    grouped = integer
    if thousands and len(integer) > 3:
        head = len(integer) % 3 or 3
        chunks = [integer[:head]] + [integer[i:i + 3] for i in range(head, len(integer), 3)]
        grouped = thousands.join(chunks)
    return grouped + (f"{decimal_sep}{decimals}" if decimals and decimal_sep else "")


def normalize_numeric_columns(rows: List[List[str]]) -> None:
    """OCR sering menukar koma/titik pemisah. Pada kolom angka, seragamkan ke gaya mayoritas kolom
    (ribuan dan desimal dipilih terpisah); digit tidak pernah diubah."""
    if len(rows) < 3:
        return
    for c in range(len(rows[0])):
        body = [(i, r[c]) for i, r in enumerate(rows) if i > 0 and r[c]]
        parsed = {i: _parse_number(v) for i, v in body}
        valid = {i: p for i, p in parsed.items() if p and (p[1] or p[3])}
        if len(valid) < 3 or len(valid) / max(len(body), 1) < 0.6:
            continue
        t_votes = Counter(p[1] for p in valid.values() if p[1] and len(p[0]) > 3 and p[1] != p[3])
        d_votes = Counter(p[3] for p in valid.values() if p[3] and p[1] != p[3])
        thousands = t_votes.most_common(1)[0][0] if t_votes else None
        decimal_sep = d_votes.most_common(1)[0][0] if d_votes else None
        if thousands is None and decimal_sep is None or thousands == decimal_sep:
            continue
        for i, (integer, orig_t, decimals, orig_d) in valid.items():
            rows[i][c] = _format_number(integer, thousands or orig_t, decimals, decimal_sep or orig_d)
