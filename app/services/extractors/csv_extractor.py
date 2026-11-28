"""Ekstraksi tabel CSV menjadi catatan terstruktur dengan auto-delimiter dan encoding sniffer."""

import io
import csv
from typing import List, Optional
from app.services.table_records import _Carry, rows_to_records
from app.services.extractors.common import ExtractedPart, MAX_CSV_ROWS, get_limit


def _decode_csv_bytes(data: bytes) -> str:
    """Mendekode byte CSV dengan mencoba utf-8-sig (BOM), utf-8, dan fallback latin-1."""
    for enc in ("utf-8-sig", "utf-8", "windows-1252", "latin-1"):
        try:
            return data.decode(enc).lstrip("\ufeff")
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("latin-1", errors="replace").lstrip("\ufeff")


def _detect_csv_delimiter(sample: str) -> str:
    """Mendeteksi delimiter CSV (koma, titik koma, tab, pipe) dengan sniffer dan fallback frekuensi."""
    delimiters = [",", ";", "\t", "|"]
    try:
        dialect = csv.Sniffer().sniff(sample[:4096], delimiters=delimiters)
        if dialect and dialect.delimiter:
            return dialect.delimiter
    except Exception:
        pass

    # Heuristik fallback: hitung karakter pemisah pada baris pertama
    first_line = sample.splitlines()[0] if sample.splitlines() else sample
    counts = {d: first_line.count(d) for d in delimiters}
    best = max(counts, key=counts.get)
    return best if counts[best] > 0 else ","


def extract_csv(data: bytes) -> List[ExtractedPart]:
    """Ekstraksi tabel CSV menjadi catatan terstruktur (rows_to_records) dengan auto-delimiter."""
    if not data or not data.strip():
        return []

    text = _decode_csv_bytes(data).strip()
    if not text:
        return []

    delimiter = _detect_csv_delimiter(text)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)

    raw_rows: List[List[Optional[str]]] = []
    truncated = False
    max_rows = get_limit("MAX_CSV_ROWS", MAX_CSV_ROWS)

    for idx, row in enumerate(reader):
        if idx >= max_rows:
            truncated = True
            break
        cleaned_row = [cell.strip() if cell is not None else "" for cell in row]
        if any(cleaned_row):
            raw_rows.append(cleaned_row)

    if not raw_rows:
        return []

    records = rows_to_records(raw_rows, _Carry())
    if not records:
        return []

    return [ExtractedPart(
        text="\n".join(records),
        label="CSV Data",
        table_count=1,
        truncated=truncated,
    )]
