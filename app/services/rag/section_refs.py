"""Rujukan struktural ("Pasal 14A") antara pertanyaan dan potongan dokumen.

Embedding hampir buta pada nomor (potongan "Pasal 1" berperingkat dense 1.494 dari 2.929 untuk "Apa bunyi Pasal 1 ...").
Potongan menyimpan label pasalnya (`section_ref`) sehingga pertanyaan yang menyebut pasal bisa mengambilnya langsung.
Modul murni, tanpa I/O.
"""
import re
from typing import List, Optional

_QUERY_PASAL = re.compile(r"\bPasal\s+(\d+[A-Za-z]?)\b", re.IGNORECASE)
_HEADING_PASAL = re.compile(r"^\s*Pasal\s+(\d+[A-Za-z]?)\b", re.IGNORECASE)
MAX_REFS = 5


def _label(number: str) -> str:
    return f"pasal {number.lower()}"


def extract_section_refs(query: str) -> List[str]:
    """Label pasal yang disebut pertanyaan, mis. ['pasal 1', 'pasal 14a'] (tanpa duplikat, urutan terjaga)."""
    seen: List[str] = []
    for m in _QUERY_PASAL.finditer(query or ""):
        label = _label(m.group(1))
        if label not in seen:
            seen.append(label)
    return seen[:MAX_REFS]


def section_ref(heading_path: Optional[str]) -> Optional[str]:
    """Label pasal dari komponen terakhir jalur heading ('Bab I > Pasal 14A' -> 'pasal 14a'); None bila bukan pasal."""
    if not heading_path:
        return None
    m = _HEADING_PASAL.match(heading_path.split(" > ")[-1])
    return _label(m.group(1)) if m else None
