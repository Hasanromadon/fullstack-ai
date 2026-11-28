"""Deterministic Arithmetic & Math Verification Engine.

Mengeksekusi perhitungan presisi (selisih, rasio, persentase, total, pertumbuhan)
secara deterministik menggunakan Python Decimal untuk menghilangkan halusinasi
dan kesalahan kalkulasi aritmatika LLM pada data finansial dan anggaran.
"""

import logging
import re
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_DIFF_RE = re.compile(r"\b(?:selisih|beda|perbedaan|kurang|difference|delta|gap)\b", re.IGNORECASE)
_RATIO_RE = re.compile(r"\b(?:rasio|perbandingan|dibagi|ratio|bandingkan)\b", re.IGNORECASE)
_PCT_RE = re.compile(r"\b(?:persentase|persen|proporsi|percentage|share)\b", re.IGNORECASE)
_SUM_RE = re.compile(r"\b(?:total|jumlah|penjumlahan|akumulasi|sum|keseluruhan)\b", re.IGNORECASE)
_GROWTH_RE = re.compile(r"\b(?:pertumbuhan|kenaikan|penurunan|growth|increase|decrease)\b", re.IGNORECASE)

_NUM_PATTERN = re.compile(
    r"(?:Rp\.?\s*|\$\s*)?(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)"
)


def parse_decimal_safe(raw: str) -> Optional[Decimal]:
    """Mengonversi teks angka lokal (ID/EN) menjadi Decimal presisi tinggi."""
    if not raw:
        return None
    cleaned = raw.strip()
    cleaned = re.sub(r"^[^\d-]+", "", cleaned)
    cleaned = re.sub(r"[^\d.,-]+$", "", cleaned)
    if not cleaned:
        return None

    # Deteksi pemisah ribuan vs desimal:
    # Pola ID: 15.030.524.253,00 (titik = ribuan, koma = desimal)
    # Pola EN: 15,030,524,253.00 (koma = ribuan, titik = desimal)
    if "." in cleaned and "," in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            # Format Indonesia/Eropa
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            # Format US/UK
            cleaned = cleaned.replace(",", "")
    elif "." in cleaned:
        # Jika ada lebih dari satu titik, pasti pemisah ribuan: 5.999.443
        if cleaned.count(".") > 1:
            cleaned = cleaned.replace(".", "")
        else:
            # 1 titik: periksa jumlah digit setelah titik. Jika tepat 3 digit dan bukan akhir kalimat, kemungkinan ribuan
            parts = cleaned.split(".")
            if len(parts[1]) == 3 and int(parts[0]) > 0:
                cleaned = cleaned.replace(".", "")
    elif "," in cleaned:
        if cleaned.count(",") > 1:
            cleaned = cleaned.replace(",", "")
        else:
            parts = cleaned.split(",")
            if len(parts[1]) == 3 and int(parts[0]) > 0:
                cleaned = cleaned.replace(",", "")
            else:
                cleaned = cleaned.replace(",", ".")

    try:
        return Decimal(cleaned)
    except Exception:
        return None


def format_idr(val: Decimal) -> str:
    """Format angka ke gaya standar Indonesia: Rp1.234.567,00."""
    quantized = val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign = "-" if quantized < 0 else ""
    abs_val = abs(quantized)
    parts = f"{abs_val:.2f}".split(".")
    integer_part = parts[0]
    decimal_part = parts[1]

    # Format ribuan dengan titik
    rev = integer_part[::-1]
    grouped = ".".join(rev[i:i+3] for i in range(0, len(rev), 3))[::-1]
    if decimal_part == "00":
        return f"{sign}Rp{grouped}"
    return f"{sign}Rp{grouped},{decimal_part}"


def is_year_dimension(raw_str: str, line: str, dec: Decimal) -> bool:
    """Mendeteksi apakah angka adalah dimensi tahun/temporal, bukan besaran metrik/nominal."""
    if 1900 <= dec <= 2099 and dec == int(dec):
        if re.search(r"\b(?:tahun|thn|year|taun|ta|anggaran|ta\.)\s*" + re.escape(raw_str), line, re.IGNORECASE):
            return True
        if "rp" not in raw_str.lower() and "$" not in raw_str and "." not in raw_str and "," not in raw_str:
            return True
    return False


_HEADER_PREFIX_RE = re.compile(r"^\s*\[[^\]]*\]\s*")
_ENTITY_PHRASE_RE = re.compile(r"\b[A-Z][\w-]+(?:\s+[A-Z][\w-]+)*\b")
_NON_ENTITY_WORDS = {
    "berapa", "bagaimana", "apakah", "apa", "siapa", "kapan", "mengapa", "dimana", "selisih", "total",
    "tahun", "jumlah", "rasio", "persentase", "berikan", "hitung", "tolong",
}


def strip_chunk_header(line: str) -> str:
    """Buang header sitasi chunk ('[sumber | Halaman 1 | bab]') agar nomor halaman tidak dianggap data."""
    return _HEADER_PREFIX_RE.sub("", line)


def query_entity_phrases(query: str) -> List[str]:
    """Frasa kapital berurutan pada pertanyaan (mis. 'Kota Bekasi'), berurutan sesuai kemunculan."""
    phrases: List[str] = []
    for m in _ENTITY_PHRASE_RE.finditer(query):
        words = [w for w in m.group(0).split() if w.lower() not in _NON_ENTITY_WORDS]
        phrase = " ".join(words).strip()
        if len(phrase) >= 3 and phrase.lower() not in (p.lower() for p in phrases):
            phrases.append(phrase)
    return phrases


class DeterministicMathEngine:
    """Engine Verifikasi Matematika & Aritmatika Presisi."""

    @staticmethod
    def detect_operation(query: str) -> Optional[str]:
        if _GROWTH_RE.search(query):
            return "growth"
        if _DIFF_RE.search(query):
            return "difference"
        if _PCT_RE.search(query):
            return "percentage"
        if _RATIO_RE.search(query):
            return "ratio"
        if _SUM_RE.search(query):
            return "sum"
        return None

    @classmethod
    def extract_numbers_from_docs(
        cls, docs: List[Dict[str, Any]], query: str
    ) -> List[Tuple[str, Decimal, str]]:
        """Mengekstrak pasangan (label_entitas, nilai_decimal, teks_asli) dari konteks."""
        candidates = []
        proper_nouns = [
            w for w in re.findall(r"\b[A-Z][a-zA-Z0-9_-]{2,}\b", query)
            if w.lower() not in ("bagaimana", "berapa", "apakah", "selisih", "total", "tahun")
        ]

        seen_values = set()
        for d in docs:
            text = d.get("text", "")
            for line in text.splitlines():
                line = strip_chunk_header(line)
                if not any(char.isdigit() for char in line):
                    continue
                # Cari entitas proper noun di baris yang sama
                matched_pn = [pn for pn in proper_nouns if pn.lower() in line.lower()]
                for m in _NUM_PATTERN.finditer(line):
                    raw_str = m.group(0)
                    dec = parse_decimal_safe(raw_str)
                    if dec is not None and dec > 0 and dec not in seen_values:
                        if is_year_dimension(raw_str, line, dec):
                            continue
                        seen_values.add(dec)
                        label = matched_pn[0] if matched_pn else (line[:30].strip() or "Entitas")
                        candidates.append((label, dec, raw_str))
        return candidates

    @classmethod
    def extract_entity_bound_numbers(
        cls, docs: List[Dict[str, Any]], query: str
    ) -> List[Tuple[str, Decimal, str]]:
        """Ikat angka ke entitas yang disebut pada pertanyaan: angka pertama setelah nama entitas pada segmen yang sama.

        Mengembalikan pasangan sesuai urutan entitas di pertanyaan, atau [] bila kurang dari dua entitas yang terikat.
        """
        phrases = query_entity_phrases(query)
        multi_word = [p for p in phrases if " " in p]
        if len(multi_word) >= 2:
            phrases = multi_word  # frasa tunggal (mis. 'UMK') biasanya topik, bukan entitas pembeda
        if len(phrases) < 2:
            return []

        segments: List[str] = []
        for d in docs:
            for line in d.get("text", "").splitlines():
                for seg in strip_chunk_header(line).split(";"):
                    if any(ch.isdigit() for ch in seg):
                        segments.append(seg)
        if not segments:
            return []

        bound: List[Tuple[str, Decimal, str]] = []
        for full_phrase in phrases:
            # 'UMK Kota Bekasi' mungkin tertulis 'Kota Bekasi' di dokumen: coba akhiran frasa yang makin pendek.
            words = full_phrase.split()
            phrase, low, hits = full_phrase, full_phrase.lower(), []
            for i in range(len(words)):
                phrase = " ".join(words[i:])
                low = phrase.lower()
                if len(phrase) < 4:
                    break
                hits = [seg for seg in segments if low in seg.lower()]
                if hits:
                    break
            # Frasa yang muncul di hampir semua segmen (mis. nama topik) tidak membedakan entitas.
            if not hits or (len(segments) >= 4 and len(hits) > len(segments) // 2):
                continue
            seg = hits[0]
            tail = seg[seg.lower().index(low) + len(low):]
            for m in _NUM_PATTERN.finditer(tail):
                raw_str = m.group(0)
                dec = parse_decimal_safe(raw_str)
                if dec is not None and dec > 0 and not is_year_dimension(raw_str, tail, dec):
                    bound.append((phrase, dec, raw_str))
                    break
        # Dua frasa yang terikat ke angka sama berarti salah satunya topik; pertahankan yang lebih spesifik.
        unique: List[Tuple[str, Decimal, str]] = []
        for item in bound:
            clash = next((u for u in unique if u[1] == item[1]), None)
            if clash is None:
                unique.append(item)
            elif len(item[0]) > len(clash[0]):
                unique[unique.index(clash)] = item
        return unique if len(unique) >= 2 else []

    @classmethod
    def verify_and_compute(cls, query: str, docs: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Mengevaluasi operasi aritmatika dan menghasilkan bukti perhitungan terverifikasi."""
        op = cls.detect_operation(query)
        if not op:
            return None

        candidates = []
        if op in ("difference", "ratio", "percentage", "growth"):
            candidates = cls.extract_entity_bound_numbers(docs, query)
        if not candidates:
            candidates = cls.extract_numbers_from_docs(docs, query)
        if len(candidates) < 2 and op in ("difference", "ratio", "percentage", "growth"):
            return None
        if not candidates and op == "sum":
            return None

        # Ambil 2 kandidat utama jika operasi biner
        if op == "difference":
            c1, c2 = candidates[0], candidates[1]
            diff = abs(c1[1] - c2[1])
            is_idr = "rp" in c1[2].lower() or "rp" in c2[2].lower() or "." in c1[2]
            res_str = format_idr(diff) if is_idr else f"{diff:,.2f}"
            c1_str = format_idr(c1[1]) if is_idr else f"{c1[1]:,.2f}"
            c2_str = format_idr(c2[1]) if is_idr else f"{c2[1]:,.2f}"
            formula = f"|{c1[0]} ({c1_str}) - {c2[0]} ({c2_str})|"
            calc_steps = f"{c1[1]} - {c2[1]} = {c1[1] - c2[1]} (Nilai Mutlak: {diff})"

        elif op == "ratio":
            c1, c2 = candidates[0], candidates[1]
            if c2[1] == 0:
                return None
            ratio = (c1[1] / c2[1]).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            res_str = f"{ratio:.4f}x (atau {c1[1]:,}:{c2[1]:,})"
            formula = f"{c1[0]} / {c2[0]}"
            calc_steps = f"{c1[1]} / {c2[1]} = {ratio}"

        elif op == "percentage":
            c1, c2 = candidates[0], candidates[1]
            if c2[1] == 0:
                return None
            pct = ((c1[1] / c2[1]) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            res_str = f"{pct:.2f}%"
            formula = f"({c1[0]} / {c2[0]}) * 100%"
            calc_steps = f"({c1[1]} / {c2[1]}) * 100% = {pct}%"

        elif op == "growth":
            c1, c2 = candidates[0], candidates[1]
            base = c2[1]
            if base == 0:
                return None
            growth = (((c1[1] - base) / base) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            sign = "+" if growth > 0 else ""
            res_str = f"{sign}{growth:.2f}%"
            formula = f"(({c1[0]} - {c2[0]}) / {c2[0]}) * 100%"
            calc_steps = f"(({c1[1]} - {base}) / {base}) * 100% = {res_str}"

        elif op == "sum":
            total = sum(c[1] for c in candidates)
            is_idr = any("rp" in c[2].lower() for c in candidates)
            res_str = format_idr(total) if is_idr else f"{total:,.2f}"
            formula = " + ".join(f"{c[0]}" for c in candidates)
            calc_steps = " + ".join(str(c[1]) for c in candidates) + f" = {total}"

        else:
            return None

        directive = (
            f'<verified_calculation operation="{op}">\n'
            "BUKTI PERHITUNGAN MATEMATIKA TERVERIFIKASI (100% DETERMINISTIK):\n"
            f"- Operasi: {op.upper()}\n"
            f"- Rumus: {formula}\n"
            f"- Langkah Kalkulasi: {calc_steps}\n"
            f"- Hasil Akhir Terverifikasi: {res_str}\n"
            "INSTRUKSI: Gunakan angka 'Hasil Akhir Terverifikasi' di atas secara langsung. "
            "DILARANG KERAS menghitung ulang dengan angka berbeda atau memodifikasi hasil resmi ini. "
            "Tampilkan juga nilai tiap operand dari 'Rumus' beserta nama entitasnya agar perhitungan dapat diperiksa.\n"
            "</verified_calculation>\n"
        )

        return {
            "operation": op,
            "formula": formula,
            "steps": calc_steps,
            "result": res_str,
            "directive": directive,
        }
