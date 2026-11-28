"""Definisi umum dan pengaman berkas untuk ekstraktor dokumen Office & CSV."""

import io
import sys
import zipfile
from dataclasses import dataclass

# Konstanta batas keamanan arsip zip (dapat di-monkeypatch pada pengujian)
MAX_ZIP_ENTRIES: int = 2000
MAX_UNCOMPRESSED_BYTES: int = 100 * 1024 * 1024  # 100 MB

# Konstanta batas pemrosesan berkas XLSX & CSV (dapat di-monkeypatch pada pengujian)
MAX_XLSX_SHEETS: int = 50
MAX_XLSX_ROWS_PER_SHEET: int = 50000
MAX_CSV_ROWS: int = 50000


def get_limit(name: str, default: int) -> int:
    """Mengambil batas konfigurasi dari modul office_extractors jika di-monkeypatch."""
    oe = sys.modules.get("app.services.office_extractors")
    if oe is not None and hasattr(oe, name):
        return getattr(oe, name)
    return default


@dataclass
class ExtractedPart:
    """Representasi bagian dokumen yang diekstrak (halaman, slide, sheet, atau dokumen)."""
    text: str
    label: str
    table_count: int = 0
    truncated: bool = False


def _validate_zip(data: bytes, format_name: str) -> zipfile.ZipFile:
    """Validasi integritas dan ukuran arsip zip untuk mencegah zip bomb / arsip rusak."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, Exception) as exc:
        raise ValueError(f"Berkas {format_name} rusak atau bukan format yang valid: {exc}") from exc

    max_entries = get_limit("MAX_ZIP_ENTRIES", MAX_ZIP_ENTRIES)
    max_bytes = get_limit("MAX_UNCOMPRESSED_BYTES", MAX_UNCOMPRESSED_BYTES)

    infolist = zf.infolist()
    if len(infolist) > max_entries:
        raise ValueError(
            f"Berkas {format_name} melebihi batas keamanan: {len(infolist)} entri (maksimal {max_entries})"
        )

    total_uncompressed = sum(info.file_size for info in infolist)
    if total_uncompressed > max_bytes:
        raise ValueError(
            f"Berkas {format_name} melebihi batas keamanan: ukuran tak terkompresi {total_uncompressed} bytes "
            f"(maksimal {max_bytes} bytes)"
        )
    return zf
