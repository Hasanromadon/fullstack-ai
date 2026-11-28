"""Ekstraksi dokumen spreadsheet XLSX ke catatan tabel per lembar kerja dengan multi-table detection."""

import datetime
import io
from typing import List, Optional, Tuple
from app.services.table_records import _Carry, _is_header, rows_to_records
from app.services.extractors.common import (
    ExtractedPart,
    _validate_zip,
    MAX_XLSX_SHEETS,
    MAX_XLSX_ROWS_PER_SHEET,
    get_limit,
)


def _format_xlsx_value(val: object) -> str:
    """Format nilai sel XLSX dengan penanganan tanggal ISO dan tanpa notasi ilmiah."""
    if val is None:
        return ""
    if isinstance(val, bool):
        return str(val)
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        if val.is_integer():
            return str(int(val))
        s = f"{val:f}".rstrip("0").rstrip(".")
        return s
    if isinstance(val, datetime.datetime):
        if val.hour == 0 and val.minute == 0 and val.second == 0 and val.microsecond == 0:
            return val.strftime("%Y-%m-%d")
        return val.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(val, datetime.date):
        return val.isoformat()
    if isinstance(val, datetime.time):
        return val.strftime("%H:%M:%S")
    return str(val).strip()


def _partition_sheet_tables(
    raw_rows: List[Optional[List[Optional[str]]]],
) -> List[Tuple[List[str], List[List[Optional[str]]]]]:
    """Mempartisi baris-baris sheet menjadi beberapa blok tabel independen secara dinamis.

    Mendeteksi pemisah vertikal (baris kosong atau pergantian header tabel di tengah sheet),
    sehingga setiap tabel memiliki header dan catatan semantik mandiri tanpa saling merusak.
    """
    blocks: List[List[List[Optional[str]]]] = []
    current_block: List[List[Optional[str]]] = []

    for r in raw_rows:
        if r is None:
            if current_block:
                blocks.append(current_block)
                current_block = []
        else:
            current_block.append(r)
    if current_block:
        blocks.append(current_block)

    tables: List[Tuple[List[str], List[List[Optional[str]]]]] = []

    for blk in blocks:
        preamble: List[str] = []
        tbl_rows: List[List[Optional[str]]] = []
        found_dense = False

        for r_vals in blk:
            filled_count = sum(1 for v in r_vals if v)
            if not found_dense:
                if filled_count >= 2:
                    found_dense = True
                    tbl_rows.append(r_vals)
                else:
                    txt = " ".join(v for v in r_vals if v).strip()
                    if txt:
                        preamble.append(txt)
            else:
                # Cek jika di tengah blok terdapat baris header baru tanpa baris pemisah kosong
                cleaned = [v.strip() if v else "" for v in r_vals]
                if _is_header(cleaned) and len(tbl_rows) >= 2:
                    tables.append((preamble, tbl_rows))
                    preamble = []
                    tbl_rows = [r_vals]
                else:
                    tbl_rows.append(r_vals)

        if tbl_rows or preamble:
            tables.append((preamble, tbl_rows))

    return tables


def extract_xlsx(data: bytes) -> List[ExtractedPart]:
    """Ekstraksi sheet dan multi-tabel dari berkas XLSX dengan deteksi blok mandiri dan format angka/tanggal."""
    _validate_zip(data, "XLSX")
    try:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    except Exception as exc:
        raise ValueError(f"Gagal membaca struktur berkas XLSX: {exc}") from exc

    parts: List[ExtractedPart] = []
    max_sheets = get_limit("MAX_XLSX_SHEETS", MAX_XLSX_SHEETS)
    max_rows_limit = get_limit("MAX_XLSX_ROWS_PER_SHEET", MAX_XLSX_ROWS_PER_SHEET)
    sheets = wb.worksheets[:max_sheets]

    for ws in sheets:
        if ws.max_row is None or ws.max_column is None or ws.max_row == 0 or ws.max_column == 0:
            continue

        # Identifikasi koordinat sel gabungan vertikal dan horizontal
        vertical_merged = set()
        horizontal_merged = set()
        for rng in ws.merged_cells.ranges:
            for r in range(rng.min_row, rng.max_row + 1):
                for c in range(rng.min_col, rng.max_col + 1):
                    if r == rng.min_row and c == rng.min_col:
                        continue
                    if r > rng.min_row:
                        vertical_merged.add((r, c))
                    else:
                        horizontal_merged.add((r, c))

        raw_rows_with_blanks: List[Optional[List[Optional[str]]]] = []
        truncated = False
        max_rows = min(ws.max_row, max_rows_limit)
        if ws.max_row > max_rows_limit:
            truncated = True

        for r in range(1, max_rows + 1):
            row_vals: List[Optional[str]] = []
            for c in range(1, ws.max_column + 1):
                coord = (r, c)
                if coord in vertical_merged:
                    row_vals.append(None)
                elif coord in horizontal_merged:
                    row_vals.append("")
                else:
                    cell_val = ws.cell(r, c).value
                    row_vals.append(_format_xlsx_value(cell_val))

            if any(v for v in row_vals if v):
                raw_rows_with_blanks.append(row_vals)
            else:
                # Sisipkan penanda batas baris kosong jika sebelumnya ada baris terisi
                if raw_rows_with_blanks and raw_rows_with_blanks[-1] is not None:
                    raw_rows_with_blanks.append(None)

        if not raw_rows_with_blanks:
            continue

        # Partisi sheet menjadi tabel-tabel terpisah
        detected_tables = _partition_sheet_tables(raw_rows_with_blanks)
        if not detected_tables:
            continue

        total_tables_in_sheet = len(detected_tables)

        for tbl_idx, (preamble_lines, tbl_rows) in enumerate(detected_tables, 1):
            records = rows_to_records(tbl_rows, _Carry()) if tbl_rows else []
            full_lines: List[str] = []
            if preamble_lines:
                full_lines.extend(preamble_lines)
            if records:
                full_lines.extend(records)

            if not full_lines:
                continue

            # Penamaan label yang informatif
            if total_tables_in_sheet == 1:
                part_label = f"Sheet: {ws.title}"
            else:
                if preamble_lines:
                    part_label = f"Sheet: {ws.title} - {preamble_lines[0]}"
                else:
                    part_label = f"Sheet: {ws.title} (Tabel {tbl_idx})"

            parts.append(ExtractedPart(
                text="\n".join(full_lines),
                label=part_label,
                table_count=1 if records else 0,
                truncated=truncated,
            ))

    return parts
