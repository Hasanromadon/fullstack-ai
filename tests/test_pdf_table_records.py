from app.services.document_parser import DocumentParserService
from app.services.table_extractor import PdfTableExtractor, _Carry, rows_to_records

COLS = [100, 150, 100]
ROW_H = 30
X0, Y0 = 50, 700


def _build_table_pdf(rows, merged_down, draw_lines=True):
    """PDF satu halaman dengan tabel bergaris. merged_down: indeks baris (>=1) yang kolom pertamanya
    bergabung dengan baris sebelumnya (garis pemisah kolom pertama tidak digambar)."""
    ops = ["0.5 w"]
    xs = [X0]
    for w in COLS:
        xs.append(xs[-1] + w)
    n = len(rows)
    if draw_lines:
        for i in range(n + 1):
            y = Y0 - i * ROW_H
            start = 1 if i in merged_down else 0
            ops.append(f"{xs[start]} {y} m {xs[-1]} {y} l S")
        for x in xs:
            ops.append(f"{x} {Y0} m {x} {Y0 - n * ROW_H} l S")
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            if text:
                ops.append(f"BT /F1 10 Tf {xs[c] + 5} {Y0 - r * ROW_H - 19} Td ({text}) Tj ET")
    stream = "\n".join(ops).encode()

    return _pdf_from_stream(stream)


def _pdf_from_stream(stream):
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref)
    return out


HEADER_BAND = [
    ["Uraian", "Realisasi Anggaran TA 2023 (Audited)", "", "Realisasi"],
    ["", "", "", "TA 2022"],
    ["", "Anggaran", "Realisasi", "%"],
]
BAND_COLS = [110, 90, 90, 90]
BODY = [
    ["Pendapatan", "2.637,25", "2.783,93", "105,56"],
    ["Belanja", "3.117,18", "3.121,22", "100,13"],
    ["Transfer", "814,72", "881,43", "108,19"],
    ["Defisit", "(479,93)", "(337,29)", "70,28"],
    ["Pembiayaan", "479,93", "356,66", "74,32"],
]


def _build_header_band_pdf():
    """Hanya pita header (3 baris, persegi terisi) yang dikenali sebagai tabel; baris angka di bawahnya tanpa garis,
    seperti ringkasan LKPP. Tanpa penanganan khusus, baris angka jatuh ke teks biasa dan header terpisah di akhir halaman."""
    ops = ["0.5 w"]
    xs = [X0]
    for w in BAND_COLS:
        xs.append(xs[-1] + w)
    for r in range(len(HEADER_BAND)):
        for c in range(len(BAND_COLS)):
            y = Y0 - (r + 1) * ROW_H
            ops.append(f"0.85 g {xs[c]} {y} {BAND_COLS[c]} {ROW_H} re f 0 g")
            ops.append(f"{xs[c]} {y} {BAND_COLS[c]} {ROW_H} re S")
    for r, row in enumerate(HEADER_BAND + BODY):
        for c, text in enumerate(row):
            if text:
                ops.append(f"BT /F1 9 Tf {xs[c] + 4} {Y0 - r * ROW_H - 19} Td ({text}) Tj ET")
    return _pdf_from_stream("\n".join(ops).encode())


ROWS = [
    ["PROVINSI", "KOTA", "NILAI"],
    ["BANTEN", "Kota Serang", "4,665,927.94"],
    ["", "Kota Cilegon", "5,469,922.59"],
    ["RIAU", "Kabupaten Siak", "4,001,327.33"],
]


def test_rows_to_records_fills_only_merged_covered_cells():
    rows = [
        ["PROVINSI", "KOTA", "NILAI"],
        ["BANTEN", "Kota Serang", "4,665,927.94"],
        [None, "Kota Cilegon", "5,469,922.59"],
        ["", "Kota Kosong", "1,000,000.00"],
    ]
    records = rows_to_records(rows, _Carry())
    assert records[0] == "PROVINSI: BANTEN; KOTA: Kota Serang; NILAI: 4,665,927.94"
    assert records[1] == "PROVINSI: BANTEN; KOTA: Kota Cilegon; NILAI: 5,469,922.59"
    assert records[2] == "KOTA: Kota Kosong; NILAI: 1,000,000.00"


def test_header_and_province_carry_over_to_next_page():
    carry = _Carry()
    rows_to_records([["NO", "PROVINSI", "NILAI"], ["1", "RIAU", "3.000.000"]], carry)
    page2 = [["NO", "PROVINSI", "NILAI"], ["2", None, "3.100.000"]]
    assert rows_to_records(page2, carry) == ["NO: 2; PROVINSI: RIAU; NILAI: 3.100.000"]


def test_title_row_spanning_whole_table_is_skipped():
    rows = [["UPAH MINIMUM 2026", None, None], ["NO", "DAERAH", "NILAI"], ["1", "Kota A", "2.000.000"]]
    assert rows_to_records(rows, _Carry()) == ["NO: 1; DAERAH: Kota A; NILAI: 2.000.000"]


def test_real_pdf_table_with_merged_cell_yields_self_contained_records():
    pdf = _build_table_pdf(ROWS, merged_down={2})
    pages = PdfTableExtractor.extract(pdf)
    assert pages and pages[1].row_count == 3
    lines = pages[1].text.splitlines()
    assert "PROVINSI: BANTEN; KOTA: Kota Cilegon; NILAI: 5,469,922.59" in lines
    assert "PROVINSI: RIAU; KOTA: Kabupaten Siak; NILAI: 4,001,327.33" in lines


def test_parser_uses_table_records_mode_for_ruled_pdf_tables():
    pdf = _build_table_pdf(ROWS, merged_down={2})
    docs, _ = DocumentParserService.parse_bytes(pdf, "tabel.pdf")
    assert docs[0].metadata["extraction_mode"] == "table_records"
    assert docs[0].metadata["contains_table"] is True
    assert "PROVINSI: BANTEN; KOTA: Kota Serang" in docs[0].content


def test_extractor_returns_none_on_garbage_so_parser_can_fall_back():
    assert PdfTableExtractor.extract(b"bukan pdf") is None


def test_ruled_header_band_does_not_separate_header_from_unruled_body_rows():
    """Bila garis hanya mengenali pita header, header jangan terpisah dari baris angkanya (kolom Anggaran vs Realisasi tertukar)."""
    pages = PdfTableExtractor.extract(_build_header_band_pdf())
    assert pages and pages[1].mode == "borderless_table_records"
    text = pages[1].text
    assert text.index("Anggaran") < text.index("(337,29)"), "header kolom harus mendahului baris datanya"
    defisit = next(ln for ln in text.splitlines() if "(337,29)" in ln)
    assert "Defisit" in defisit and defisit.index("(479,93)") < defisit.index("(337,29)")


def _two_column_pdf():
    """Halaman prosa dua kolom: judul selebar halaman, lalu 14 baris per kolom (kiri 50 pt, kanan 330 pt)."""
    ops = ["BT /F1 14 Tf 50 740 Td (Judul Laporan Selebar Halaman Yang Melintasi Dua Kolom) Tj ET"]
    for i in range(14):
        y = 700 - i * 14
        ops.append(f"BT /F1 9 Tf 50 {y} Td (kiri {i:02d} isi kalimat dalam kolom kiri halaman ini) Tj ET")
        ops.append(f"BT /F1 9 Tf 330 {y} Td (kanan {i:02d} isi kalimat dalam kolom kanan halaman ini) Tj ET")
    return _pdf_from_stream("\n".join(ops).encode())


def test_real_two_column_pdf_page_is_read_column_by_column():
    pages = PdfTableExtractor.extract(_two_column_pdf())
    assert pages and pages[1].mode == "two_column_text" and pages[1].table_count == 0
    lines = pages[1].text.splitlines()
    first_right = next(i for i, l in enumerate(lines) if l.startswith("kanan"))
    assert lines[0].startswith("Judul")
    assert all(l.startswith("kiri") for l in lines[1:first_right] if l.strip()), "kolom kiri harus selesai sebelum kolom kanan"
    assert sum(1 for l in lines if l.startswith("kiri")) == 14
