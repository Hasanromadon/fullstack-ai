"""Modul fasad ekstraksi dokumen Office (DOCX, XLSX, PPTX, HTML, CSV) ke teks dan catatan tabel terstruktur.

Menjaga kompatibilitas penuh dengan memisahkan implementasi spesifik format ke dalam app.services.extractors.
"""

from app.services.extractors import (
    ExtractedPart,
    _validate_zip,
    MAX_ZIP_ENTRIES,
    MAX_UNCOMPRESSED_BYTES,
    MAX_XLSX_SHEETS,
    MAX_XLSX_ROWS_PER_SHEET,
    MAX_CSV_ROWS,
    extract_docx,
    extract_xlsx,
    _format_xlsx_value,
    extract_pptx,
    extract_html,
    HTMLDocumentExtractor,
    _decode_html,
    extract_csv,
    _decode_csv_bytes,
    _detect_csv_delimiter,
)

__all__ = [
    "ExtractedPart",
    "_validate_zip",
    "MAX_ZIP_ENTRIES",
    "MAX_UNCOMPRESSED_BYTES",
    "MAX_XLSX_SHEETS",
    "MAX_XLSX_ROWS_PER_SHEET",
    "MAX_CSV_ROWS",
    "extract_docx",
    "extract_xlsx",
    "_format_xlsx_value",
    "extract_pptx",
    "extract_html",
    "HTMLDocumentExtractor",
    "_decode_html",
    "extract_csv",
    "_decode_csv_bytes",
    "_detect_csv_delimiter",
]
