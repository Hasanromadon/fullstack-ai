"""Modul segmentasi dan proteksi batas seksi dokumen (Section-Aware & Orphan Header Protection).

Mencegah pemotongan seksi yang memisahkan judul pasal/bab dari isinya (header-body splitting),
serta mengekstrak identitas makro dokumen legal dan regulasi secara cerdas.
"""

import re
from typing import List, Dict, Any, Optional, Tuple

HEADER_PATTERNS = [
    re.compile(r'^\s*Pasal\s+[0-9]+[A-Z]?\b', re.IGNORECASE),
    re.compile(r'^\s*BAB\s+[IVXLCDM0-9]+[A-Z]?\b', re.IGNORECASE),
    re.compile(r'^\s*Lampiran\s+[IVXLCDM0-9]+\b', re.IGNORECASE),
    re.compile(r'^\s*Bagian\s+[A-Za-z0-9]+\b', re.IGNORECASE),
    re.compile(r'^\s*Article\s+[0-9]+[A-Z]?\b', re.IGNORECASE),
    re.compile(r'^\s*Section\s+[0-9]+[A-Z]?\b', re.IGNORECASE),
    re.compile(r'^\s*Chapter\s+[IVXLCDM0-9]+[A-Z]?\b', re.IGNORECASE),
    re.compile(r'^\s*(?:Appendix|Exhibit|Schedule)\s+[A-Za-z0-9]+\b', re.IGNORECASE),
    re.compile(r'^\s*#{1,6}\s+\S+', re.IGNORECASE),
]

PASAL_EXACT = re.compile(r'\bPasal\s+([0-9]+[A-Z]?)\b', re.IGNORECASE)
BAB_EXACT = re.compile(r'\bBAB\s+([IVXLCDM0-9]+[A-Z]?)\b', re.IGNORECASE)


def is_header_line(line: str, profile_name: Optional[str] = None) -> bool:
    """Mendeteksi apakah sebaris teks merupakan penanda judul seksi/pasal/bab/markdown."""
    s = line.strip()
    if not s or len(s) > 120:
        return False
    if any(p.match(s) for p in HEADER_PATTERNS):
        return True
    if profile_name:
        from app.services.rag.industry_profiles import get_industry_profile
        prof = get_industry_profile(profile_name)
        for pat in prof.heading_patterns:
            if re.match(pat, s, re.IGNORECASE):
                return True
    return False


def protect_orphan_headers(splits: List[str], profile_name: Optional[str] = None) -> List[str]:
    """Mencegah judul pasal/bab terisolasi di akhir chunk tanpa memuat teks isinya.

    Jika baris non-kosong terakhir pada chunk merupakan heading, heading tersebut
    dipindahkan ke awal chunk berikutnya sehingga konteks pasal selalu utuh.
    """
    if not splits:
        return []

    adjusted = [s for s in splits]
    for i in range(len(adjusted) - 1):
        lines = adjusted[i].rstrip().split("\n")
        non_empty = [idx for idx, l in enumerate(lines) if l.strip()]
        if not non_empty:
            continue

        last_idx = non_empty[-1]
        last_line = lines[last_idx].strip()

        if is_header_line(last_line, profile_name=profile_name):
            orphan_lines = lines[last_idx:]
            adjusted[i] = "\n".join(lines[:last_idx]).rstrip()
            adjusted[i + 1] = "\n".join(orphan_lines) + "\n" + adjusted[i + 1].lstrip()

    return [s for s in adjusted if s.strip()]


_LEVEL_RULES = (
    (re.compile(r'^\s*(#{1,6})\s+\S'), None),
    (re.compile(r'^\s*(?:BAB|Chapter|Lampiran|Appendix|Exhibit|Schedule)\b', re.IGNORECASE), 1),
    (re.compile(r'^\s*(?:Bagian|Section)\b', re.IGNORECASE), 2),
    (re.compile(r'^\s*(?:Pasal|Article)\b', re.IGNORECASE), 3),
)
_MAX_HEADING_CHARS = 80


def heading_level(line: str, profile_name: Optional[str] = None) -> Optional[int]:
    """Tingkat heading (1 = teratas) bila `line` heading; None bila bukan."""
    if not is_header_line(line, profile_name=profile_name):
        return None
    s = line.strip()
    for pattern, fixed in _LEVEL_RULES:
        m = pattern.match(s)
        if m:
            return fixed if fixed is not None else len(m.group(1))
    return 2


def split_into_sections(text: str, profile_name: Optional[str] = None) -> List[Tuple[str, str]]:
    """Bagi teks menjadi seksi per heading: [(jalur_heading, isi_seksi_termasuk_baris_heading)].

    Heading selalu menjadi baris pertama seksinya, sehingga tidak pernah terpisah dari isinya.
    Teks tanpa heading menghasilkan satu seksi dengan jalur kosong.
    """
    sections: List[Tuple[str, List[str]]] = []
    stack: List[Tuple[int, str]] = []
    path = ""
    current: List[str] = []

    def flush() -> None:
        body = "\n".join(current).strip("\n")
        if body.strip():
            sections.append((path, [body]))

    for line in text.split("\n"):
        level = heading_level(line, profile_name)
        if level is not None:
            flush()
            current = [line]
            title = re.sub(r"\s+", " ", line.strip().lstrip("#").strip())[:_MAX_HEADING_CHARS]
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
            path = " > ".join(t for _, t in stack)
        else:
            current.append(line)
    flush()
    return [(p, b[0]) for p, b in sections]


def collect_outline(text: str, max_items: int = 12, max_level: int = 2) -> List[str]:
    """Daftar heading tingkat atas (tanpa duplikat) untuk ikhtisar struktur dokumen."""
    seen: List[str] = []
    for line in text.split("\n"):
        level = heading_level(line)
        if level is not None and level <= max_level:
            title = re.sub(r"\s+", " ", line.strip().lstrip("#").strip())[:_MAX_HEADING_CHARS]
            if title and title not in seen:
                seen.append(title)
            if len(seen) >= max_items:
                break
    return seen


def extract_document_macro_identity(full_text: str, filename: str) -> Dict[str, Any]:
    """Ekstraksi identitas judul, topik regulasi (TENTANG), serta struktur pasal/bab secara dinamis."""
    upper = full_text.upper()

    # 1. Judul Resmi
    judul = ""
    judul_match = re.search(
        r'((?:PERATURAN|KEPUTUSAN|UNDANG-UNDANG|SURAT EDARAN)[\s\S]{0,200}?NOMOR\s+[\d/A-Z-]+\s+TAHUN\s+\d+)',
        full_text,
        re.IGNORECASE
    )
    if judul_match:
        judul = re.sub(r'\s+', ' ', judul_match.group(1)).strip()

    # 2. Blok TENTANG / Pokok Peraturan
    tentang = ""
    # Hanya kop peraturan: "TENTANG" huruf besar di awal baris, penutup dalam jarak dekat.
    # Kata "tentang" di tengah kalimat biasa tidak boleh memicu pengambilan teks panjang.
    tentang_match = re.search(
        r'^[ \t]*TENTANG\b[ \t]*\n?((?:(?!DENGAN RAHMAT|MEMUTUSKAN|MENETAPKAN|Menimbang)[\s\S]){1,400}?)'
        r'(?:\bDENGAN RAHMAT\b|\bMEMUTUSKAN\b|\bMENETAPKAN\b|\bMenimbang\b)',
        full_text,
        re.MULTILINE,
    )
    if tentang_match:
        raw_t = tentang_match.group(1).strip()
        lines = [re.sub(r'\s+', ' ', l).strip() for l in raw_t.split('\n') if l.strip()]
        tentang = " ".join(lines)

    # 3. Struktur Bab & Pasal yang ditemukan
    found_babs = list(dict.fromkeys(BAB_EXACT.findall(upper)))[:10]
    found_pasals = list(dict.fromkeys(PASAL_EXACT.findall(upper)))[:25]
    has_lampiran = "LAMPIRAN" in upper

    return {
        "judul": judul or f"Dokumen resmi {filename}",
        "tentang": tentang,
        "babs": [f"BAB {b}" for b in found_babs],
        "pasals": [f"Pasal {p}" for p in found_pasals],
        "has_lampiran": has_lampiran,
    }
