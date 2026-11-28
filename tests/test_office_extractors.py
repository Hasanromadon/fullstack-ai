"""Pengujian modul ekstraksi dokumen Office (app/services/office_extractors.py)."""

import io
import zipfile
import pytest
import docx
import openpyxl
import pptx

import app.services.office_extractors as oe
from app.services.office_extractors import (
    extract_docx,
    extract_xlsx,
    extract_pptx,
    extract_html,
)


def _create_sample_docx(
    with_heading: bool = True,
    with_table: bool = True,
    vertical_merge: bool = False,
    horizontal_merge: bool = False,
) -> bytes:
    doc = docx.Document()
    if with_heading:
        doc.add_heading("Kebijakan Cuti Karyawan 2026", level=1)
    doc.add_paragraph("Bagian pembuka: ketentuan umum kehadiran.")

    if with_table:
        tbl = doc.add_table(rows=3, cols=3)
        # Baris 0 (Header)
        tbl.cell(0, 0).text = "Departemen"
        tbl.cell(0, 1).text = "Kategori"
        tbl.cell(0, 2).text = "Hari Cuti"

        # Baris 1
        tbl.cell(1, 0).text = "Teknologi"
        tbl.cell(1, 1).text = "Tahunan"
        tbl.cell(1, 2).text = "14"

        # Baris 2
        if vertical_merge:
            # Gabungkan baris 1 dan baris 2 pada kolom 0
            tbl.cell(1, 0).merge(tbl.cell(2, 0))
            tbl.cell(2, 1).text = "Besar"
            tbl.cell(2, 2).text = "30"
        elif horizontal_merge:
            # Gabungkan kolom 0 dan 1 pada baris 2 (misal baris Total)
            tbl.cell(2, 0).text = "Total Kuota"
            tbl.cell(2, 0).merge(tbl.cell(2, 1))
            tbl.cell(2, 2).text = "44"
        else:
            tbl.cell(2, 0).text = "Operasional"
            tbl.cell(2, 1).text = "Tahunan"
            tbl.cell(2, 2).text = "12"

    doc.add_paragraph("Bagian penutup: peraturan ini berlaku efektif segera.")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_extract_docx_order_and_content() -> None:
    data = _create_sample_docx(with_heading=True, with_table=True)
    parts = extract_docx(data)
    assert len(parts) == 1
    part = parts[0]
    assert part.label == "Dokumen"
    assert part.table_count == 1

    lines = part.text.split("\n")
    assert lines[0] == "# Kebijakan Cuti Karyawan 2026"  # gaya Heading 1 -> penanda Markdown
    assert lines[1] == "Bagian pembuka: ketentuan umum kehadiran."
    # Catatan tabel hasil rows_to_records
    assert any("Departemen: Teknologi; Kategori: Tahunan; Hari Cuti: 14" in line for line in lines)
    assert any("Departemen: Operasional; Kategori: Tahunan; Hari Cuti: 12" in line for line in lines)
    assert lines[-1] == "Bagian penutup: peraturan ini berlaku efektif segera."


def test_extract_docx_vertical_merge() -> None:
    data = _create_sample_docx(vertical_merge=True)
    parts = extract_docx(data)
    assert len(parts) == 1
    part = parts[0]

    # Pada vertical merge, teks "Teknologi" harus muncul di kedua baris data tabel
    assert "Departemen: Teknologi; Kategori: Tahunan; Hari Cuti: 14" in part.text
    assert "Departemen: Teknologi; Kategori: Besar; Hari Cuti: 30" in part.text


def test_extract_docx_horizontal_merge_not_duplicated() -> None:
    data = _create_sample_docx(horizontal_merge=True)
    parts = extract_docx(data)
    assert len(parts) == 1
    part = parts[0]

    # Sel gabungan horizontal: label "Total Kuota" tidak digandakan ke kolom berikutnya
    assert "Departemen: Total Kuota; Hari Cuti: 44" in part.text
    assert "Kategori: Total Kuota" not in part.text


def test_extract_docx_headers_and_footers_deduplicated() -> None:
    """Memastikan header dan footer section DOCX diekstrak sekali (deduplikasi) dan nomor halaman diabaikan."""
    doc = docx.Document()
    sec1 = doc.sections[0]
    sec1.header.paragraphs[0].text = "SOP-HR-2026/001 | Rahasia"
    sec1.footer.paragraphs[0].text = "PT Solusi AI Indonesia"

    # Tambah section 2 dengan unlinked header/footer
    sec2 = doc.add_section()
    sec2.header.is_linked_to_previous = False
    sec2.header.paragraphs[0].text = "SOP-HR-2026/001 | Rahasia"  # Duplikat dari sec1, harus dideduplikasi
    sec2.footer.is_linked_to_previous = False
    sec2.footer.paragraphs[0].text = "Halaman 2"  # Harus diabaikan karena hanya nomor halaman

    doc.add_paragraph("Klausul 1: Ketentuan WFH.")
    buf = io.BytesIO()
    doc.save(buf)

    parts = extract_docx(buf.getvalue())
    assert len(parts) == 1
    text = parts[0].text

    assert "[Header: SOP-HR-2026/001 | Rahasia]" in text
    assert "[Footer: PT Solusi AI Indonesia]" in text
    # Pastikan tidak ada duplikasi header
    assert text.count("SOP-HR-2026/001 | Rahasia") == 1
    # Pastikan "Halaman 2" diabaikan
    assert "Halaman 2" not in text
    assert "Klausul 1: Ketentuan WFH." in text


def test_extract_docx_inline_diagram_image() -> None:
    """Memastikan diagram gambar inline di dalam DOCX diekstrak via RapidOCR lokal."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (600, 200), color=(255, 255, 255))
    d = ImageDraw.Draw(im)
    d.text((20, 80), "BAGAN ALUR PROSES PENGESAHAN DOKUMEN", fill=(0, 0, 0))
    buf_img = io.BytesIO()
    im.save(buf_img, format="JPEG", quality=95)

    doc = docx.Document()
    doc.add_heading("Prosedur Pengesahan", level=1)
    doc.add_paragraph("Berikut adalah alur persetujuan berkas:")
    p_img = doc.add_paragraph()
    p_img.add_run().add_picture(io.BytesIO(buf_img.getvalue()))
    doc.add_paragraph("Selesai diproses.")

    buf_doc = io.BytesIO()
    doc.save(buf_doc)

    parts = extract_docx(buf_doc.getvalue())
    assert len(parts) == 1
    text = parts[0].text

    assert "Prosedur Pengesahan" in text
    assert "Berikut adalah alur persetujuan berkas:" in text
    assert "[Teks dari Diagram/Gambar: " in text
    assert "PENGESAHAN" in text
    assert "Selesai diproses." in text




def test_extract_docx_corrupted_file() -> None:
    with pytest.raises(ValueError, match="rusak atau bukan format yang valid"):
        extract_docx(b"ini bukan berkas zip docx yang valid")


def test_extract_docx_zip_entries_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(oe, "MAX_ZIP_ENTRIES", 2)
    data = _create_sample_docx()
    with pytest.raises(ValueError, match="melebihi batas keamanan"):
        extract_docx(data)


def test_extract_docx_zip_uncompressed_bytes_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(oe, "MAX_UNCOMPRESSED_BYTES", 50)
    data = _create_sample_docx()
    with pytest.raises(ValueError, match="melebihi batas keamanan"):
        extract_docx(data)


def test_extract_docx_empty_doc() -> None:
    doc = docx.Document()
    buf = io.BytesIO()
    doc.save(buf)
    parts = extract_docx(buf.getvalue())
    assert parts == []


# Pengujian Ekstraksi XLSX (C2)

def _create_sample_xlsx(
    with_vertical_merge: bool = True,
    with_empty_cells: bool = True,
    with_cached_formula: bool = True,
    include_empty_sheet: bool = True,
) -> bytes:
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "Data UMK"

    # Header
    ws1.append(["Provinsi", "Kabupaten / Kota", "Besaran UMK", "Keterangan"])

    # Baris data 1
    ws1.append(["Banten", "Kabupaten Serang", 5178521.19, "Sesuai SK"])

    # Baris data 2 (Banten digabung dari baris 2, Keterangan kosong)
    ws1.append(["Banten", "Kota Cilegon", 4987000.0, None if with_empty_cells else ""])

    if with_vertical_merge:
        ws1.merge_cells("A2:A3")

    if with_cached_formula:
        ws1.append(["Total Anggaran", None, "=SUM(C2:C3)", "Hasil Hitung"])

    if include_empty_sheet:
        ws2 = wb.create_sheet(title="Sheet Kosong")
        # Sheet tanpa data apa pun

    buf = io.BytesIO()
    wb.save(buf)

    # Bila ada formula dengan nilai tersimpan, inject nilai <v> ke dalam sheet1.xml
    if with_cached_formula:
        zf_in = zipfile.ZipFile(buf, "r")
        buf_out = io.BytesIO()
        zf_out = zipfile.ZipFile(buf_out, "w")
        for item in zf_in.infolist():
            content = zf_in.read(item.filename)
            if "sheet1.xml" in item.filename:
                # Ganti <f>SUM(C2:C3)</f><v></v> dengan nilai kalkulasi tersimpan
                content = content.replace(b"<f>SUM(C2:C3)</f><v></v>", b"<f>SUM(C2:C3)</f><v>10165521.19</v>")
            zf_out.writestr(item, content)
        zf_in.close()
        zf_out.close()
        return buf_out.getvalue()

    return buf.getvalue()


def test_extract_xlsx_basic_and_vertical_merge() -> None:
    data = _create_sample_xlsx(with_vertical_merge=True, with_empty_cells=True, with_cached_formula=False)
    parts = extract_xlsx(data)
    assert len(parts) == 1  # Sheet kosong harus dilewati
    part = parts[0]
    assert part.label == "Sheet: Data UMK"
    assert part.table_count == 1
    assert part.truncated is False

    lines = part.text.split("\n")
    # Vertikal merge terisi ke baris berikutnya
    assert "Provinsi: Banten; Kabupaten / Kota: Kabupaten Serang; Besaran UMK: 5178521.19; Keterangan: Sesuai SK" in lines[0]
    # Angka 4987000.0 diformat tanpa .0 berlebih, dan sel keterangan yang kosong tidak dimasukkan
    assert "Provinsi: Banten; Kabupaten / Kota: Kota Cilegon; Besaran UMK: 4987000" in lines[1]
    assert "Keterangan:" not in lines[1]


def test_extract_xlsx_formula_cached_value() -> None:
    data = _create_sample_xlsx(with_cached_formula=True)
    parts = extract_xlsx(data)
    assert len(parts) == 1
    part = parts[0]
    # Memastikan nilai tersimpan dari kalkulasi formula diekstrak
    assert "Besaran UMK: 10165521.19" in part.text
    assert "=SUM" not in part.text


def test_extract_xlsx_row_truncation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(oe, "MAX_XLSX_ROWS_PER_SHEET", 2)
    data = _create_sample_xlsx(with_cached_formula=False)
    parts = extract_xlsx(data)
    assert len(parts) == 1
    part = parts[0]
    assert part.truncated is True


def test_extract_xlsx_corrupted_file() -> None:
    with pytest.raises(ValueError, match="rusak atau bukan format yang valid"):
        extract_xlsx(b"bukan berkas xlsx")


def test_extract_xlsx_zip_security_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(oe, "MAX_ZIP_ENTRIES", 1)
    data = _create_sample_xlsx(with_cached_formula=False)
    with pytest.raises(ValueError, match="melebihi batas keamanan"):
        extract_xlsx(data)


def test_extract_xlsx_dates_and_preamble_titles() -> None:
    """Memastikan baris judul/preamble di atas tabel tidak hilang dan objek tanggal diformat ke standar ISO."""
    import datetime
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Pengeluaran"

    # Baris 1 & 2: Preamble / Judul di atas tabel
    ws.append(["Laporan Keuangan PT Solusi AI 2026", None, None])
    ws.append(["Periode: Semester 1", None, None])

    # Baris 3: Header Tabel
    ws.append(["Tanggal", "Kategori", "Jumlah"])

    # Baris 4 & 5: Data dengan tipe date & datetime
    d_obj = datetime.date(2026, 1, 15)
    dt_obj = datetime.datetime(2026, 2, 20, 10, 30, 0)
    ws.append([d_obj, "Cloud Server", 25000000])
    ws.append([dt_obj, "Sertifikasi", 15000000])

    buf = io.BytesIO()
    wb.save(buf)

    parts = extract_xlsx(buf.getvalue())
    assert len(parts) == 1
    text = parts[0].text
    lines = text.split("\n")

    # Pastikan preamble ada di awal
    assert lines[0] == "Laporan Keuangan PT Solusi AI 2026"
    assert lines[1] == "Periode: Semester 1"

    # Pastikan tanggal terformat ISO
    assert any("Tanggal: 2026-01-15; Kategori: Cloud Server; Jumlah: 25000000" in line for line in lines)
    assert any("Tanggal: 2026-02-20 10:30:00; Kategori: Sertifikasi; Jumlah: 15000000" in line for line in lines)


def test_extract_xlsx_multi_tables_in_single_sheet() -> None:
    """Memastikan beberapa tabel terpisah dalam 1 sheet Excel dipartisi menjadi blok tabel independen."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Anggaran"

    # Tabel 1: Alokasi Anggaran
    ws.append(["No", "Divisi", "Anggaran"])
    ws.append(["1", "Teknologi", 500000000])
    ws.append(["2", "Pemasaran", 300000000])

    # Baris kosong pemisah
    ws.append([None, None, None])

    # Preamble + Tabel 2: Perjalanan Dinas
    ws.append(["Rincian Biaya Perjalanan Dinas 2026", None, None, None])
    ws.append(["Kode", "Karyawan", "Kota", "Biaya"])
    ws.append(["PD01", "Budi", "Surabaya", 4500000])
    ws.append(["PD02", "Siti", "Medan", 6200000])

    # Baris kosong pemisah
    ws.append([None, None, None, None])

    # Tabel 3: Ringkasan Pajak
    ws.append(["Jenis Pajak", "Tarif"])
    ws.append(["PPh 21", "5%"])
    ws.append(["PPN", "11%"])

    buf = io.BytesIO()
    wb.save(buf)

    parts = extract_xlsx(buf.getvalue())
    assert len(parts) == 3

    # Tabel 1
    assert parts[0].label == "Sheet: Anggaran (Tabel 1)"
    assert parts[0].table_count == 1
    assert "No: 1; Divisi: Teknologi; Anggaran: 500000000" in parts[0].text
    assert "No: 2; Divisi: Pemasaran; Anggaran: 300000000" in parts[0].text

    # Tabel 2 dengan Preamble
    assert parts[1].label == "Sheet: Anggaran - Rincian Biaya Perjalanan Dinas 2026"
    assert parts[1].table_count == 1
    assert "Rincian Biaya Perjalanan Dinas 2026" in parts[1].text
    assert "Kode: PD01; Karyawan: Budi; Kota: Surabaya; Biaya: 4500000" in parts[1].text

    # Tabel 3
    assert parts[2].label == "Sheet: Anggaran (Tabel 3)"
    assert parts[2].table_count == 1
    assert "Jenis Pajak: PPh 21; Tarif: 5%" in parts[2].text
    assert "Jenis Pajak: PPN; Tarif: 11%" in parts[2].text




# Pengujian Ekstraksi PPTX (C3)

def _create_sample_pptx(include_empty_slide: bool = True) -> bytes:
    from pptx.util import Inches

    prs = pptx.Presentation()

    # Slide 1: Judul + Dua bentuk teks dengan koordinat berbeda + Tabel + Catatan
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # Blank layout

    # Judul (top = 0.5 inci)
    title_box = slide.shapes.add_textbox(Inches(1), Inches(0.5), Inches(8), Inches(1))
    title_box.name = "Title 1"
    title_box.text_frame.text = "Laporan Operasional Q1"

    # Teks 2 (lebih bawah, top = 2.5 inci)
    tb2 = slide.shapes.add_textbox(Inches(1), Inches(2.5), Inches(8), Inches(1))
    tb2.text_frame.text = "Poin kedua: efisiensi anggaran"

    # Teks 1 (lebih atas, top = 1.5 inci)
    tb1 = slide.shapes.add_textbox(Inches(1), Inches(1.5), Inches(8), Inches(1))
    tb1.text_frame.text = "Poin pertama: pertumbuhan pendapatan"

    # Tabel (top = 3.5 inci)
    table_shape = slide.shapes.add_table(2, 2, Inches(1), Inches(3.5), Inches(6), Inches(1.5))
    tbl = table_shape.table
    tbl.cell(0, 0).text = "Metrik"
    tbl.cell(0, 1).text = "Capaian"
    tbl.cell(1, 0).text = "Akurasi RAG"
    tbl.cell(1, 1).text = "99.4%"

    # Catatan pembicara
    slide.notes_slide.notes_text_frame.text = "Perhatikan data audit sebelum menyajikan."

    if include_empty_slide:
        # Slide 2: Kosong (tidak ada teks/tabel)
        prs.slides.add_slide(prs.slide_layouts[6])

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def test_extract_pptx_order_and_content() -> None:
    data = _create_sample_pptx(include_empty_slide=True)
    parts = extract_pptx(data)
    assert len(parts) == 1  # Slide kosong harus dilewati
    part = parts[0]
    assert part.label == "Slide 1"
    assert part.table_count == 1

    lines = part.text.split("\n")
    # Urutan: Judul dahulu
    assert lines[0] == "Laporan Operasional Q1"
    # Lalu teks urut posisi top: Poin pertama (top 1.5) sebelum Poin kedua (top 2.5)
    idx_p1 = lines.index("Poin pertama: pertumbuhan pendapatan")
    idx_p2 = lines.index("Poin kedua: efisiensi anggaran")
    assert idx_p1 < idx_p2

    # Lalu catatan tabel
    assert any("Metrik: Akurasi RAG; Capaian: 99.4%" in line for line in lines)

    # Lalu catatan pembicara diawali baris "Catatan:"
    assert "Catatan:" in lines
    idx_catatan = lines.index("Catatan:")
    assert lines[idx_catatan + 1] == "Perhatikan data audit sebelum menyajikan."


def test_extract_pptx_corrupted_file() -> None:
    with pytest.raises(ValueError, match="rusak atau bukan format yang valid"):
        extract_pptx(b"bukan berkas pptx")


def test_extract_pptx_group_shapes_and_nested_groups() -> None:
    """Memastikan teks dalam GroupShape tunggal dan nested GroupShape terekstrak rapi berurutan."""
    from pptx.util import Inches
    prs = pptx.Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    # 1. Judul di atas
    t_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(5), Inches(0.8))
    t_box.text_frame.text = "Arsitektur Microservices"

    # 2. Group 1: Berisi dua kotak teks (top 1.5 dan top 2.0)
    grp1 = slide.shapes.add_group_shape()
    s1 = grp1.shapes.add_textbox(Inches(1), Inches(1.5), Inches(3), Inches(0.5))
    s1.text_frame.text = "Komponen: API Gateway Envoy"
    s2 = grp1.shapes.add_textbox(Inches(1), Inches(2.0), Inches(3), Inches(0.5))
    s2.text_frame.text = "Komponen: Auth Service JWT"

    # 3. Group 2 (Nested): Group di dalam Group (top 3.0)
    grp_parent = slide.shapes.add_group_shape()
    grp_child = grp_parent.shapes.add_group_shape()
    s3 = grp_child.shapes.add_textbox(Inches(1), Inches(3.0), Inches(3), Inches(0.5))
    s3.text_frame.text = "Komponen Terisolasi: Database Cluster Raft"

    buf = io.BytesIO()
    prs.save(buf)
    parts = extract_pptx(buf.getvalue())

    assert len(parts) == 1
    text = parts[0].text
    lines = text.split("\n")

    assert lines[0] == "Arsitektur Microservices"
    assert "Komponen: API Gateway Envoy" in lines
    assert "Komponen: Auth Service JWT" in lines
    assert "Komponen Terisolasi: Database Cluster Raft" in lines

    # Pastikan urutan membaca dari atas ke bawah terjaga
    idx1 = lines.index("Komponen: API Gateway Envoy")
    idx2 = lines.index("Komponen: Auth Service JWT")
    idx3 = lines.index("Komponen Terisolasi: Database Cluster Raft")
    assert idx1 < idx2 < idx3


def test_extract_pptx_zip_security_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(oe, "MAX_ZIP_ENTRIES", 1)
    data = _create_sample_pptx()
    with pytest.raises(ValueError, match="melebihi batas keamanan"):
        extract_pptx(data)


def test_extract_pptx_image_cascade_and_logo_deduplication() -> None:
    """Memastikan logo berulang diabaikan (deduplikasi) dan diagram alir unik di-OCR."""
    from PIL import Image, ImageDraw
    from pptx.util import Inches

    # 1. Logo berulang di 2 slide
    im_logo = Image.new("RGB", (250, 80), color=(255, 255, 255))
    d = ImageDraw.Draw(im_logo)
    d.text((10, 30), "LOGO UTAMA PERUSAHAAN", fill=(0, 0, 0))
    buf_logo = io.BytesIO()
    im_logo.save(buf_logo, format="JPEG", quality=90)
    logo_bytes = buf_logo.getvalue()

    # 2. Diagram unik di slide 2
    im_diag = Image.new("RGB", (600, 200), color=(255, 255, 255))
    d2 = ImageDraw.Draw(im_diag)
    d2.text((20, 80), "DIAGRAM ALUR INTEGRASI API ENVOY", fill=(0, 0, 0))
    buf_diag = io.BytesIO()
    im_diag.save(buf_diag, format="JPEG", quality=95)
    diag_bytes = buf_diag.getvalue()

    prs = pptx.Presentation()
    # Slide 1: Logo
    s1 = prs.slides.add_slide(prs.slide_layouts[6])
    tb1 = s1.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    tb1.text_frame.text = "Judul Slide Pertama"
    s1.shapes.add_picture(io.BytesIO(logo_bytes), Inches(5), Inches(1), Inches(2), Inches(0.8))

    # Slide 2: Logo + Diagram
    s2 = prs.slides.add_slide(prs.slide_layouts[6])
    tb2 = s2.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    tb2.text_frame.text = "Slide Diagram"
    s2.shapes.add_picture(io.BytesIO(logo_bytes), Inches(5), Inches(1), Inches(2), Inches(0.8))
    s2.shapes.add_picture(io.BytesIO(diag_bytes), Inches(1), Inches(3), Inches(4), Inches(1.5))

    buf_prs = io.BytesIO()
    prs.save(buf_prs)

    parts = extract_pptx(buf_prs.getvalue())
    assert len(parts) == 2

    # Slide 1: Logo tidak terekstrak karena deduplikasi
    assert "LOGO UTAMA PERUSAHAAN" not in parts[0].text
    assert "Judul Slide Pertama" in parts[0].text

    # Slide 2: Diagram unik terekstrak via OCR, logo tidak bocor
    assert "LOGO UTAMA PERUSAHAAN" not in parts[1].text
    assert "[Teks dari Diagram/Gambar: " in parts[1].text
    assert "ENVOY" in parts[1].text



# Pengujian Ekstraksi HTML (C4)

def test_extract_html_script_and_style_stripping() -> None:
    html_content = """<!DOCTYPE html>
    <html>
    <head>
        <title>Sistem Operasional Perusahaan</title>
        <style>body { color: red; } h1 { font-size: 20px; }</style>
        <script>var x = 100; alert("bahaya");</script>
        <noscript>Aktifkan JavaScript</noscript>
    </head>
    <body>
        <!-- Ini komentar yang harus diabaikan -->
        <h1>Panduan Keamanan</h1>
        <p>Akses sistem diverifikasi via SSO &amp; MFA.</p>
    </body>
    </html>"""
    parts = extract_html(html_content.encode("utf-8"))
    assert len(parts) == 1
    part = parts[0]
    assert part.label == "Dokumen"

    lines = part.text.split("\n")
    # Title jadi baris pertama
    assert lines[0] == "Sistem Operasional Perusahaan"
    assert lines[1] == "Panduan Keamanan"
    assert lines[2] == "Akses sistem diverifikasi via SSO & MFA."

    # Pastikan script/style/komentar tidak bocor
    assert "alert" not in part.text
    assert "font-size" not in part.text
    assert "JavaScript" not in part.text
    assert "komentar" not in part.text


def test_extract_html_table_and_lists() -> None:
    html_content = """<html>
    <body>
        <p>Daftar Persyaratan:</p>
        <ul>
            <li>KTP Elektronik</li>
            <li>NPWP Perusahaan</li>
        </ul>
        <table>
            <tr><th>Tingkat</th><th>Hak Akses</th><th>Batas Kuota</th></tr>
            <tr><td>Admin</td><td>Penuh</td><td>Unlimited</td></tr>
            <tr><td>Operator</td><td>Terbatas</td><td>1000</td></tr>
        </table>
    </body>
    </html>"""
    parts = extract_html(html_content.encode("utf-8"))
    assert len(parts) == 1
    part = parts[0]
    assert part.table_count == 1

    lines = part.text.split("\n")
    assert "- KTP Elektronik" in lines
    assert "- NPWP Perusahaan" in lines
    assert any("Tingkat: Admin; Hak Akses: Penuh; Batas Kuota: Unlimited" in line for line in lines)
    assert any("Tingkat: Operator; Hak Akses: Terbatas; Batas Kuota: 1000" in line for line in lines)


def test_extract_html_entities_and_nbsp() -> None:
    html_content = """<html>
    <body>
        <p>Harga &nbsp; promo &amp; diskon &gt; 50% &lt;hemat&gt;</p>
    </body>
    </html>"""
    parts = extract_html(html_content.encode("utf-8"))
    assert len(parts) == 1
    part = parts[0]
    # &nbsp; dinormalisasi ke spasi biasa, entitas &amp;, &gt;, &lt; di-unescape
    assert "Harga promo & diskon > 50% <hemat>" in part.text


def test_extract_html_latin1_encoding() -> None:
    # Dokumen dengan karakter aksen Café dalam encoding Latin-1
    html_latin1 = """<html>
    <head><meta charset="iso-8859-1"><title>Kebijakan Restoran</title></head>
    <body>
        <p>Menu Café &amp; Bakery resmi.</p>
    </body>
    </html>""".encode("latin-1")

    parts = extract_html(html_latin1)
    assert len(parts) == 1
    part = parts[0]
    assert "Kebijakan Restoran" in part.text
    assert "Menu Café & Bakery resmi." in part.text


def test_extract_html_empty() -> None:
    parts = extract_html(b"   <html><body>   </body></html>  ")
    assert parts == []
    parts_empty_bytes = extract_html(b"")
    assert parts_empty_bytes == []


def test_extract_html_rowspan_and_colspan_virtual_grid() -> None:
    """Memastikan atribut rowspan dan colspan pada tabel HTML dipetakan ke grid 2D yang presisi."""
    html_content = """<html>
    <body>
        <table>
            <tr><th>Departemen</th><th>Divisi</th><th>Jumlah</th></tr>
            <tr>
                <td rowspan="2">Engineering</td>
                <td>Backend</td>
                <td>15</td>
            </tr>
            <tr>
                <td>Frontend</td>
                <td>12</td>
            </tr>
            <tr>
                <td colspan="2">Total Rekapitulasi</td>
                <td>27</td>
            </tr>
        </table>
    </body>
    </html>"""
    parts = extract_html(html_content.encode("utf-8"))
    assert len(parts) == 1
    part = parts[0]
    assert part.table_count == 1

    lines = part.text.split("\n")
    # Rowspan 2: Engineering harus ada di baris Backend dan Frontend
    assert any("Departemen: Engineering; Divisi: Backend; Jumlah: 15" in line for line in lines)
    assert any("Departemen: Engineering; Divisi: Frontend; Jumlah: 12" in line for line in lines)
    # Colspan 2: Label Total Rekapitulasi tidak terduplikasi
    assert any("Departemen: Total Rekapitulasi; Jumlah: 27" in line for line in lines)


def test_extract_html_img_tags_semantic_alt_and_base64_ocr() -> None:
    """Memastikan tag img HTML mengekstrak alt/title sebagai konteks semantik dan inline base64 via OCR."""
    import base64
    from PIL import Image, ImageDraw

    # Buat inline base64 image dengan teks diagram
    im = Image.new("RGB", (600, 200), color=(255, 255, 255))
    d = ImageDraw.Draw(im)
    d.text((20, 80), "ALUR PROSES INTEGRASI KANAL BALE", fill=(0, 0, 0))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=95)
    b64_str = base64.b64encode(buf.getvalue()).decode("ascii")

    html_content = f"""<html>
    <body>
        <h1>Panduan Integrasi</h1>
        <p>Bagan berikut menjelaskan topologi sistem:</p>
        <img src="https://corp.internal/arch.png" alt="Topologi Jaringan Enterprise">
        <p>Dan diagram interaksinya:</p>
        <img src="data:image/jpeg;base64,{b64_str}">
    </body>
    </html>"""

    parts = extract_html(html_content.encode("utf-8"))
    assert len(parts) == 1
    text = parts[0].text

    assert "Panduan Integrasi" in text
    assert "[Gambar: Topologi Jaringan Enterprise]" in text
    assert "[Teks dari Diagram/Gambar: " in text
    assert "KANAL" in text





