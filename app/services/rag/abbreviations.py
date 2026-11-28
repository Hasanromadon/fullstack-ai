"""Singkatan otomatis dari dokumen itu sendiri.

Dokumen hampir selalu mendefinisikan singkatannya sendiri ("Belajar Dari Rumah (BDR)", "..., yang selanjutnya
disingkat PUK"). Pertanyaan pengguna sering memakai bentuk panjang sementara potongan isi hanya menulis singkatan
(atau sebaliknya), sehingga cocok-kata dan embedding meleset. Modul ini murni (tanpa I/O): mengambil definisi, dan
menyusun keterangan pendek untuk ditempel ke header potongan lain dari dokumen yang sama.

Definisi hanya diterima bila huruf singkatan cocok dengan inisial kata-kata bentuk panjangnya (urutan terjaga),
sehingga kurung biasa seperti "(lihat lampiran)" atau "(TA)" setelah angka tidak salah dibaca sebagai singkatan.
"""
import re
from typing import Dict, List, Optional

_ABBR = r"[A-Z]{2,8}"
_WORD = re.compile(r"[A-Za-zÀ-ÿ]+")
# bentuk 1: "Bentuk Panjang (ABBR)"
_LONG_THEN_PAREN = re.compile(rf"\(\s*({_ABBR})\s*\)")
# bentuk 2: "ABBR (Bentuk Panjang)"
_PAREN_LONG = re.compile(rf"\b({_ABBR})\s*\(\s*([^()\n]{{5,90}}?)\s*\)")
# bentuk 3: "Bentuk Panjang, yang selanjutnya disingkat ABBR"
_DISINGKAT = re.compile(rf"[,;\s]*(?:yang\s+|untuk\s+)?selanjutnya\s+(?:disingkat|disebut)\s+(?:dengan\s+)?({_ABBR})\b")

_MAX_EXTRA_WORDS = 3


_TOKEN = re.compile(r"[A-Za-zÀ-ÿ]+(?:/[A-Za-zÀ-ÿ]+)*")


def _initials(words: List[str]) -> str:
    return "".join(part[0].upper() for w in words for part in w.split("/") if part)


def _is_subsequence(abbr: str, letters: str) -> bool:
    it = iter(letters)
    return all(ch in it for ch in abbr)


def _match_tail(abbr: str, text_before: str) -> Optional[str]:
    """Bentuk panjang = ekor terpendek kata-kata sebelum `text_before` yang inisialnya memuat `abbr` secara berurutan."""
    words: List[str] = []
    for tok in reversed(text_before.split()):
        clean = tok.strip(",;:")
        if not _TOKEN.fullmatch(clean) or len(words) >= len(abbr) + _MAX_EXTRA_WORDS:
            break
        words.append(clean)
    words.reverse()
    for n in range(2, len(words) + 1):
        tail = words[-n:]
        letters = _initials(tail)
        if letters[0] == abbr[0] and _is_subsequence(abbr, letters):
            return " ".join(tail)
    return None


def extract_abbreviations(text: str) -> Dict[str, str]:
    """{singkatan: bentuk panjang} dari satu dokumen. Definisi pertama menang."""
    found: Dict[str, str] = {}
    for m in _LONG_THEN_PAREN.finditer(text or ""):
        abbr = m.group(1)
        long_form = _match_tail(abbr, text[max(0, m.start() - 160):m.start()])
        if long_form and abbr not in found:
            found[abbr] = long_form
    for m in _DISINGKAT.finditer(text or ""):
        abbr = m.group(1)
        long_form = _match_tail(abbr, text[max(0, m.start() - 160):m.start()])
        if long_form and abbr not in found:
            found[abbr] = long_form
    for m in _PAREN_LONG.finditer(text or ""):
        abbr, inside = m.group(1), m.group(2)
        words = _WORD.findall(inside)
        if len(words) >= 2 and words[0][0].upper() == abbr[0] and _is_subsequence(abbr, _initials(words)) and abbr not in found:
            found[abbr] = inside.strip()
    return found


def annotation_for(chunk_text: str, abbreviations: Dict[str, str], limit: int = 4) -> str:
    """Keterangan 'BDR = Belajar Dari Rumah' untuk singkatan yang hanya muncul salah satu bentuknya di potongan ini."""
    notes: List[str] = []
    lowered = (chunk_text or "").lower()
    for abbr, long_form in abbreviations.items():
        has_abbr = re.search(rf"(?<![A-Za-z]){abbr}(?![A-Za-z])", chunk_text or "") is not None
        has_long = long_form.lower() in lowered
        if has_abbr != has_long:
            notes.append(f"{abbr} = {long_form}")
        if len(notes) >= limit:
            break
    return ", ".join(notes)
