"""Guard anti-halusinasi angka: angka besar di jawaban harus berasal dari konteks."""
import re
from typing import Iterable, List

_NUM_RE = re.compile(r"\d{1,3}(?:[.,]\d{3})+|\d{5,}")
_CALC_RE = re.compile(
    r"[=×+\-]|\bx\b|dikali|ditambah|dikurang|selisih|selisihnya|beda|bedanya|total|jumlah|dibagi|rata-rata|persen|%"
    r"|multiplied|added|subtracted|difference|diff|divided|average|percent|margin|growth|ratio"
    r"|konversi|kurs|converted|exchange|kalkulasi|perhitungan|hasil",
    re.IGNORECASE
)


def _normalized_numbers(text: str) -> set:
    return {re.sub(r"\D", "", m) for m in _NUM_RE.findall(text)}


def find_ungrounded_numbers(answer: str, contexts: Iterable[str]) -> List[str]:
    """Angka bernilai besar (berpemisah ribuan atau >= 5 digit) di jawaban yang tidak muncul di konteks. Jawaban hasil kalkulasi dilewati."""
    if _CALC_RE.search(answer):
        return []
    known: set = set()
    for c in contexts:
        known |= _normalized_numbers(c)
    return sorted(n for n in _normalized_numbers(answer) if n not in known)


_GENERIC = {
    "kabupaten", "kota", "provinsi", "berdasarkan", "dokumen", "informasi", "daftar", "tahun", "berikut",
    "tabel", "upah", "minimum", "keterangan", "pasal", "dalam", "adalah", "untuk", "dengan", "yang",
    "buku", "pedoman", "karyawan", "perusahaan", "aturan", "kebijakan", "surat", "keputusan", "resmi",
    "company", "corporation", "according", "document", "information", "table", "report", "article",
    "section", "chapter", "total", "value", "financial", "statement"
}
_LABEL_RE = re.compile(r"[A-Za-z]{4,}")
_CITE_RE = re.compile(r"\[[^\]]*\]|\([^)]*\.pdf[^)]*\)|[A-Za-z0-9_.\- ]+\.pdf", re.IGNORECASE)


def _label_words(line: str) -> set:
    """Kata kapital sebagai kandidat nama entitas. Pada prosa, kata pembuka kalimat diabaikan."""
    if "|" in line:
        segments = [line]
    else:
        segments = [" ".join(sent.split()[1:]) for sent in re.split(r"(?<=[.!?:])\s+", line.strip())]
    words = (w for seg in segments for w in _LABEL_RE.findall(seg))
    return {w.lower() for w in words if w[0].isupper() and w.lower() not in _GENERIC}


_PHRASE_RE = re.compile(r"\b(?:Kabupaten|Kota|Provinsi|Kab\.)\s+[A-Z][\w\-]*(?:\s+[A-Z][\w\-]*)*")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).replace("kab. ", "kabupaten ")


def _wrapped_prefix(ctx: str, line_start: int, left: int) -> str:
    """Bagian kalimat di baris sebelumnya bila baris angka hanyalah sambungan kalimat yang terpotong (PDF membungkus baris
    di tengah kalimat): baris angka dimulai huruf kecil dan baris sebelumnya tidak ditutup tanda akhir kalimat/kolom.
    Baris tabel atau catatan (diawali huruf besar, angka, atau '|') tidak pernah meminjam label dari baris lain."""
    if line_start <= 1 or not ctx[line_start:line_start + 1].islower():
        return ""
    prev_end = line_start - 1
    prev = ctx[ctx.rfind("\n", 0, prev_end) + 1: prev_end]
    if not prev.strip() or re.search(r"[.!?:;|]\s*$", prev) or "|" in prev:
        return ""
    return prev[-left:] + " "


def find_mislabeled_numbers(answer: str, contexts: Iterable[str], left: int = 150, right: int = 60) -> List[str]:
    """Angka di jawaban yang ada di konteks, tetapi tak satu pun kata label di barisnya
    muncul di dekat angka itu pada konteks (indikasi nama daerah/entitas dikarang)."""
    if _CALC_RE.search(answer):
        return []
    haystack = list(contexts)
    bad: List[str] = []
    for line in answer.splitlines():
        line = _CITE_RE.sub(" ", line)
        numbers = _normalized_numbers(line)
        labels = _label_words(line)
        phrases = {_norm(m.group()) for m in _PHRASE_RE.finditer(line)}
        if not numbers or not (labels or phrases):
            continue
        for n in numbers:
            found, near = False, False
            for ctx in haystack:
                for m in _NUM_RE.finditer(ctx):
                    if re.sub(r"\D", "", m.group()) != n:
                        continue
                    found = True
                    line_start = ctx.rfind("\n", 0, m.start()) + 1
                    before = _wrapped_prefix(ctx, line_start, left) + ctx[line_start: m.start()][-left:]
                    window = (before + ctx[m.start(): m.end() + right]).lower()
                    if phrases:
                        # nama lengkap 'Kabupaten X' / 'Kota X' harus ada di baris yang sama dengan angkanya
                        line_start = ctx.rfind("\n", 0, m.start()) + 1
                        wide = _norm(ctx[line_start: m.end() + right])
                        ok = any(ph in wide for ph in phrases)
                    else:
                        ok = any(lbl in window for lbl in labels)
                    if ok:
                        near = True
                        break
                if near:
                    break
            if found and not near:
                bad.append(n)
    return sorted(set(bad))
