import numpy as np

from app.services.layout_tables import PageLayout, Word, group_lines, layout_page
from app.services.scan_rules import RuleMap
from tests.test_pdf_table_records import _build_table_pdf
from app.services.table_extractor import PdfTableExtractor

H = 10.0


def _row(y, cells):
    """cells: [(x0, text)] -> kata berurutan; lebar 6 per huruf."""
    return [Word(t, x, x + 6 * len(t), y, y + H) for x, t in cells]


def _prose(y, text, x0=50, char=6, space=3):
    words, x = [], x0
    for t in text.split():
        words.append(Word(t, x, x + char * len(t), y, y + H))
        x += char * len(t) + space
    return words


def _table_words():
    words = []
    words += _row(100, [(50, "Daftar"), (95, "Tunjangan"), (155, "Karyawan")])
    words += _row(130, [(50, "Jabatan"), (200, "Kota"), (330, "Nilai")])
    words += _row(150, [(50, "Staf"), (200, "Jakarta"), (330, "1.500.000")])
    words += _row(170, [(50, "Manajer"), (200, "Bandung"), (330, "2.750.000")])
    words += _row(190, [(50, "Direktur"), (200, "Surabaya"), (330, "5.000.000")])
    words += _prose(230, "Demikian informasi ini")
    return words


def test_borderless_table_becomes_self_contained_records_and_prose_is_kept():
    layout = layout_page(_table_words())
    lines = layout.text.splitlines()
    assert layout.table_count == 1 and layout.row_count == 3
    assert lines[0] == "Daftar Tunjangan Karyawan"
    assert "Jabatan: Manajer; Kota: Bandung; Nilai: 2.750.000" in lines
    assert lines[-1] == "Demikian informasi ini"


def test_plain_paragraph_is_not_a_table():
    words = []
    texts = [
        "Karyawan berhak atas cuti tahunan selama dua belas hari kerja",
        "setiap tahun dengan persetujuan atasan langsung dan HR Portal",
        "pengajuan dilakukan minimal tiga hari sebelum tanggal cuti",
        "dimulai serta wajib dilengkapi alasan yang dapat dipertanggungjawabkan",
        "oleh karyawan yang bersangkutan kepada perusahaan tempat bekerja",
    ]
    for i, t in enumerate(texts):
        words += _prose(100 + i * 14, t)
    layout = layout_page(words)
    assert layout.table_count == 0
    assert layout.text.splitlines()[0] == texts[0]


def test_two_column_prose_page_does_not_lose_text():
    left = ["Karyawan berhak atas cuti tahunan", "setiap tahun dengan persetujuan", "atasan langsung melalui sistem",
            "pengajuan minimal tiga hari", "sebelum tanggal cuti dimulai", "serta dilengkapi alasan jelas",
            "yang dapat dipertanggungjawabkan", "oleh karyawan bersangkutan"]
    right = ["Reimbursement dilakukan paling", "lambat tiga puluh hari setelah", "tanggal kuitansi diterbitkan",
             "dan harus disertai bukti asli", "yang sah serta terbaca jelas", "tanpa coretan atau perubahan",
             "tunjangan kacamata dibatasi", "satu kali setiap tahun kerja"]
    words = []
    for i, (l, r) in enumerate(zip(left, right)):
        words += _prose(100 + i * 14, l, x0=50)
        words += _prose(100 + i * 14, r, x0=400)
    layout = layout_page(words)
    for fragment in left + right:
        assert fragment.split()[0] in layout.text and fragment.split()[-1] in layout.text


def test_identical_rows_are_not_dropped_as_repeated_header():
    words = []
    for i in range(5):
        words += _row(100 + i * 20, [(50, "Staf"), (200, "Jakarta"), (330, "1.500.000")])
    layout = layout_page(words)
    assert layout.row_count >= 4


def test_wrapped_cell_text_is_merged_into_previous_row():
    words = _table_words()
    words += _row(210, [(200, "Pusat")])
    layout = layout_page(sorted(words, key=lambda w: w.top))
    assert "Kota: Surabaya Pusat" in layout.text


def test_group_lines_orders_words_left_to_right_within_a_line():
    lines = group_lines([Word("b", 50, 56, 100, 110), Word("a", 10, 16, 101, 111), Word("c", 10, 16, 140, 150)])
    assert [ln.text for ln in lines] == ["a b", "c"]


def test_real_borderless_pdf_without_any_ruling_lines():
    rows = [
        ["PROVINSI", "KOTA", "NILAI"],
        ["BANTEN", "Kota Serang", "4,665,927.94"],
        ["RIAU", "Kota Cilegon", "5,469,922.59"],
        ["BALI", "Kabupaten Siak", "4,001,327.33"],
    ]
    pages = PdfTableExtractor.extract(_build_table_pdf(rows, merged_down=set(), draw_lines=False))
    assert pages and pages[1].mode == "borderless_table_records"
    assert "PROVINSI: RIAU; KOTA: Kota Cilegon; NILAI: 5,469,922.59" in pages[1].text.splitlines()


def _horizontal_mask(h, w, segments):
    mask = np.zeros((h, w), dtype=np.uint8)
    for y, x0, x1 in segments:
        mask[y - 1:y + 2, x0:x1] = 255
    return mask


def test_vertical_rules_define_columns_and_horizontal_rules_group_merged_labels():
    # Kolom: NO (0-60) | PROVINSI (60-260) | NILAI (260-400); label provinsi di baris tengah tiap kelompok
    words = []
    words += _row(20, [(10, "NO"), (100, "PROVINSI"), (300, "NILAI")])
    words += _row(60, [(10, "1"), (300, "1.000.000")])
    words += _row(100, [(10, "2"), (100, "BANTEN"), (300, "2.000.000")])
    words += _row(140, [(10, "3"), (300, "3.000.000")])
    words += _row(180, [(10, "4"), (100, "RIAU"), (300, "4.000.000")])
    words += _row(220, [(10, "5"), (300, "5.000.000")])
    verticals = [(5, 0, 260), (60, 0, 260), (260, 0, 260), (400, 0, 260)]
    # garis horizontal pada kolom NO dan NILAI di setiap baris; pada kolom PROVINSI hanya di batas kelompok
    full = [(y, 5, 400) for y in (45, 85, 125, 205)]
    full += [(165, 5, 60), (165, 260, 400), (45 + 0, 5, 400)]
    mask = _horizontal_mask(300, 420, [(45, 5, 400), (85, 5, 60), (85, 260, 400), (125, 5, 60), (125, 260, 400),
                                       (165, 5, 400), (205, 5, 60), (205, 260, 400)])
    layout = layout_page(words, rules=RuleMap(verticals=verticals, horizontal_mask=mask))
    lines = layout.text.splitlines()
    assert "NO: 1; PROVINSI: BANTEN; NILAI: 1.000.000" in lines
    assert "NO: 3; PROVINSI: BANTEN; NILAI: 3.000.000" in lines
    assert "NO: 4; PROVINSI: RIAU; NILAI: 4.000.000" in lines
    assert "NO: 5; PROVINSI: RIAU; NILAI: 5.000.000" in lines


def test_without_rules_sparse_labels_are_not_guessed():
    words = []
    words += _row(20, [(10, "NO"), (100, "PROVINSI"), (300, "NILAI")])
    words += _row(60, [(10, "1"), (300, "1.000.000")])
    words += _row(100, [(10, "2"), (100, "BANTEN"), (300, "2.000.000")])
    words += _row(140, [(10, "3"), (300, "3.000.000")])
    layout = layout_page(words)
    assert "NO: 1; NILAI: 1.000.000" in layout.text.splitlines()


def test_page_layout_defaults():
    assert PageLayout(text="").table_count == 0


def test_justified_legal_text_is_not_mistaken_for_a_table():
    """Teks rata kiri-kanan: jarak antarkata lebar dan berbeda tiap baris, tepi kiri dan kanan sejajar di margin."""
    lines = [
        ("secara jabatan harus memperhatikan", "saat terpenuhinya"),
        ("persyaratan subjektif dan objektif dari", "Wajib Pajak yang"),
        ("bersangkutan. Selanjutnya terhadap Wajib", "Pajak tersebut tidak"),
        ("dikecualikan dari pemenuhan kewajiban", "sebagaimana dimaksud pada"),
        ("ayat ini diatur dengan peraturan", "Menteri Keuangan"),
    ]
    words = []
    for i, (left, right) in enumerate(lines):
        y = 100 + i * 14
        words += _prose(y, left, x0=50)
        gap_start = 50 + sum(6 * len(t) + 3 for t in left.split()) - 3
        right_width = sum(6 * len(t) + 3 for t in right.split()) - 3
        words += _prose(y, right, x0=500 - right_width)  # rata kanan di margin 500
        assert gap_start < 500 - right_width
    layout = layout_page(words)
    assert layout.table_count == 0
    assert "secara jabatan harus memperhatikan saat terpenuhinya" in layout.text.replace("  ", " ")


def test_amount_row_or_list_marker_row_is_not_used_as_header():
    from app.services.table_records import _Carry, rows_to_records

    rows = [["Rp500.000.000,00", "Rp250.000.000,00"], ["Harga jual", "Rp300.000.000,00"], ["Nilai buku", "Rp250.000.000,00"]]
    assert rows_to_records(rows, _Carry())[0] == "Rp500.000.000,00 | Rp250.000.000,00"
    marker = [["a.", "tempat kedudukan manajemen;"], ["b.", "cabang perusahaan;"], ["c.", "kantor perwakilan;"]]
    assert rows_to_records(marker, _Carry())[0] == "a. | tempat kedudukan manajemen;"


def test_list_enumerators_are_not_amounts_so_numbered_clauses_are_not_tables():
    words = []
    clauses = ["bertempat tinggal di Indonesia;", "berada di Indonesia lebih dari satu tahun;",
               "dalam suatu tahun pajak berada di Indonesia;", "mempunyai niat bertempat tinggal;"]
    for i, text in enumerate(clauses):
        words += _row(100 + i * 14, [(50, f"{i + 1}.")])
        words += _prose(100 + i * 14, text, x0=90)
    assert layout_page(words).table_count == 0
