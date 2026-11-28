"""Urutan baca dua kolom: kolom kiri selesai dulu, baru kanan; satu kolom, tabel angka, dan baris selebar halaman aman."""
import pytest

from app.services.column_layout import order_columns
from app.services.layout_tables import Word

W = 612.0


def _line(y, text, x0, x1=None):
    """Satu baris kata berjarak rata dari x0; x1 menentukan lebar total."""
    parts = text.split()
    x1 = x1 or x0 + 7.0 * len(parts) * 5
    step = (x1 - x0) / len(parts)
    return [Word(p, x0 + i * step, x0 + i * step + step - 3, y, y + 10) for i, p in enumerate(parts)]


def _two_columns(n=12, start_y=100.0, tag=""):
    words = []
    for i in range(n):
        y = start_y + i * 12
        words += _line(y, f"kiri{tag} baris {i} isi kalimat panjang demi demi", 50, 285)
        words += _line(y, f"kanan{tag} baris {i} isi kalimat panjang demi demi", 325, 560)
    return words


def test_two_column_page_reads_left_column_then_right():
    text = order_columns(_two_columns(), W)
    lines = text.splitlines()
    assert text is not None
    left = [i for i, l in enumerate(lines) if l.startswith("kiri")]
    right = [i for i, l in enumerate(lines) if l.startswith("kanan")]
    assert len(left) == 12 and len(right) == 12
    assert max(left) < min(right), "seluruh kolom kiri harus mendahului kolom kanan"
    assert [lines[i].split()[2] for i in left] == [str(i) for i in range(12)]


def test_full_width_line_breaks_the_column_region_in_place():
    words = _line(80, "Judul selebar halaman yang melintasi kedua kolom sekaligus di atas", 50, 560)
    words += _two_columns(6, 100.0, "A")
    words += _line(180, "Gambar satu keterangan selebar halaman yang melintasi kedua kolom sekaligus", 50, 560)
    words += _two_columns(6, 200.0, "B")
    lines = order_columns(words, W).splitlines()
    idx = lambda prefix: [i for i, l in enumerate(lines) if l.startswith(prefix)]
    assert idx("Judul")[0] < min(idx("kiriA")) and idx("Gambar")[0] > max(idx("kananA")) and idx("Gambar")[0] < min(idx("kiriB"))
    assert max(idx("kiriA")) < min(idx("kananA")) and max(idx("kiriB")) < min(idx("kananB"))


def test_single_column_page_is_left_to_the_normal_path():
    words = []
    for i in range(30):
        words += _line(100 + i * 12, "ini satu kolom penuh dengan banyak kata yang mengalir sepanjang halaman tanpa lorong", 60, 550)
    assert order_columns(words, W) is None


def test_numeric_table_is_not_treated_as_columns():
    words = []
    for i in range(20):
        y = 100 + i * 12
        words += _line(y, f"Kabupaten Bekasi {i}", 50, 200) + _line(y, "5,999,443.00 12,5 3.100.000 77", 330, 560)
    assert order_columns(words, W) is None


def test_too_few_words_returns_none():
    assert order_columns(_line(100, "hanya beberapa kata", 50), W) is None


def test_label_value_pairs_are_not_split_into_labels_then_values():
    """Contoh hitungan 'label ... = nilai': sisi kanan pendek, jadi bukan dua kolom prosa (memisahkannya merusak pasangan)."""
    words = []
    for i in range(20):
        y = 100 + i * 12
        words += _line(y, f"Nilai Jual Objek Pajak Bumi dan Bangunan bagian nomor {i}", 50, 285)
        words += _line(y, "= Rp5.000.000,00", 325, 400)
    assert order_columns(words, W) is None
