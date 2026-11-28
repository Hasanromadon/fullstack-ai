"""Urutan baca halaman dua kolom (makalah, laporan): kolom kiri selesai dulu, baru kolom kanan.

Ekstraksi teks berbasis tata letak menaruh kedua kolom berdampingan pada satu baris ("... abilities for LLMs and  time, often
suffering ..."), sehingga kalimat dan daftar tercecer dan tak ada potongan yang memuat satu butir pikiran utuh. Modul murni
(geometri kata), tanpa I/O. Halaman yang bukan dua kolom prosa (satu kolom, tabel, angka) dikembalikan None dan memakai jalur lama.
"""
import re
from statistics import median
from typing import List, Optional, Tuple

from app.services.layout_tables import Line, Word, group_lines

MIN_WORDS = 60
MIN_GUTTER = 8.0           # pt, lebar minimal lorong antar kolom
CENTRAL_BAND = (0.30, 0.70)  # lorong dicari di tengah halaman
MIN_GUTTER_LINES = 0.55    # sebagian besar baris ber-kata harus punya celah di lorong yang sama
MIN_WORDS_PER_SIDE = 4.5   # kolom prosa: rata-rata kata per baris, di SETIAP sisi
MAX_NUMERIC_RATIO = 0.25   # tabel angka bukan kolom prosa
_NUMERIC = re.compile(r"^[\(\-]?\d[\d.,%/\)]*$")
_EDGE = 2.0                # pt, toleransi kata yang menyentuh titik tengah
MIN_LINE_GAP = 6.0         # pt, celah minimal pada satu baris agar dianggap lorong (bukan spasi antar-kata)
_PARAGRAPH_GAP = 1.5       # jarak antar-baris (kelipatan median) yang dianggap pergantian paragraf


def _central_gap(line: Line, lo: float, hi: float) -> Optional[Tuple[float, float]]:
    """Celah horizontal terlebar antar kata berurutan yang berada di pita tengah halaman, atau None."""
    best: Optional[Tuple[float, float]] = None
    for a, b in zip(line.words, line.words[1:]):
        g0, g1 = a.x1, b.x0
        if g1 - g0 >= MIN_GUTTER and g0 >= lo - 1 and g1 <= hi + 1 and (best is None or g1 - g0 > best[1] - best[0]):
            best = (g0, g1)
    return best


def _gutter(lines: List[Line], page_width: float) -> Optional[float]:
    """Titik tengah lorong (pt), atau None bila sebagian besar baris tidak punya celah lorong di tempat yang sama."""
    lo, hi = page_width * CENTRAL_BAND[0], page_width * CENTRAL_BAND[1]
    wordy = [ln for ln in lines if len(ln.words) >= 6]
    if not wordy:
        return None
    gaps = [g for g in (_central_gap(ln, lo, hi) for ln in wordy) if g]
    if len(gaps) / len(wordy) < MIN_GUTTER_LINES:
        return None
    return median((g[0] + g[1]) / 2 for g in gaps)


def _split(line: Line, center: float) -> Optional[Tuple[List[Word], List[Word]]]:
    """(kiri, kanan) untuk baris yang menghormati lorong; None untuk baris selebar halaman (judul, keterangan gambar).

    Baris selebar halaman: ada kata yang melintasi titik tengah, atau kata kiri dan kanan nyaris bersentuhan (hanya spasi
    antar-kata, bukan lorong). Tepi kanan kolom kiri tidak rata, jadi yang diperiksa adalah celah pada baris itu sendiri."""
    left = [w for w in line.words if (w.x0 + w.x1) / 2 < center]
    right = [w for w in line.words if (w.x0 + w.x1) / 2 >= center]
    if any(w.x0 < center - _EDGE and w.x1 > center + _EDGE for w in line.words):
        return None
    if left and right and right[0].x0 - left[-1].x1 < MIN_LINE_GAP:
        return None
    return left, right


def order_columns(words: List[Word], page_width: float) -> Optional[str]:
    """Teks dengan urutan baca dua kolom, atau None bila halaman bukan dua kolom prosa."""
    if len(words) < MIN_WORDS:
        return None
    lines = group_lines(words)
    gutter = _gutter(lines, page_width)
    if gutter is None:
        return None
    split = [_split(ln, gutter) for ln in lines]

    cols = [s for s in split if s is not None]
    both = [s for s in cols if s[0] and s[1]]
    if len(both) < 0.4 * len(lines) or len(both) < 4:
        return None
    # Kolom prosa punya baris panjang di KEDUA sisi; pasangan "label ... = nilai" punya sisi kanan pendek, dan memisahkannya
    # (semua label dulu, nilainya kemudian) merusak hubungan keduanya. Periksa tiap sisi sendiri-sendiri.
    left_avg = sum(len(s[0]) for s in both) / len(both)
    right_avg = sum(len(s[1]) for s in both) / len(both)
    if min(left_avg, right_avg) < MIN_WORDS_PER_SIDE:
        return None
    tokens = [w.text for s in both for side in s for w in side]
    if sum(1 for t in tokens if _NUMERIC.match(t)) / max(len(tokens), 1) > MAX_NUMERIC_RATIO:
        return None

    pitches = [b.words[0].center_y - a.words[0].center_y for a, b in zip(lines, lines[1:]) if b.words[0].center_y > a.words[0].center_y]
    pitch = median(pitches) if pitches else 0.0

    out: List[str] = []
    region_left: List[List[Word]] = []
    region_right: List[List[Word]] = []

    def column_text(rows: List[List[Word]]) -> List[str]:
        text: List[str] = []
        prev = None
        for row in rows:
            top = row[0].center_y
            if prev is not None and pitch and top - prev > _PARAGRAPH_GAP * pitch:
                text.append("")
            text.append(" ".join(w.text for w in row))
            prev = top
        return text

    def flush() -> None:
        if region_left or region_right:
            out.extend(column_text(region_left))
            if region_left and region_right:
                out.append("")
            out.extend(column_text(region_right))
        region_left.clear()
        region_right.clear()

    for ln, s in zip(lines, split):
        if s is None:  # baris selebar halaman (judul, keterangan gambar): memutus wilayah dua kolom
            flush()
            out.append(ln.text)
            continue
        left, right = s
        if left:
            region_left.append(left)
        if right:
            region_right.append(right)
    flush()
    return "\n".join(out).strip()
