"""Ekstraksi dokumen DOCX (teks paragraf, tabel berurutan, header/footer unik, dan OCR diagram)."""

import io
import re
from typing import List, Optional, Set
from app.services.table_records import _Carry, rows_to_records
from app.services.extractors.common import ExtractedPart, _validate_zip
from app.services.extractors.image_cascade import (
    count_image_frequencies,
    extract_selective_image_text,
)

_HEADING_STYLE_RE = re.compile(r"^(?:heading|judul)\s*(\d)$", re.IGNORECASE)


def _heading_prefix(paragraph) -> str:
    """Penanda Markdown ('#', '##', ...) dari gaya paragraf Word, agar struktur bagian terbawa ke chunking."""
    try:
        name = (paragraph.style.name or "").strip()
    except Exception:
        return ""
    if name.lower() in ("title", "judul"):
        return "# "
    m = _HEADING_STYLE_RE.match(name)
    return "#" * min(int(m.group(1)), 6) + " " if m and int(m.group(1)) >= 1 else ""


_PAGE_NUM_ONLY_RE = re.compile(r"^(?:page|halaman)?\s*\d+(?:\s*(?:of|dari|/)\s*\d+)?$", re.IGNORECASE)


def extract_docx(data: bytes) -> List[ExtractedPart]:
    """Ekstraksi teks, tabel, header/footer, dan diagram gambar selektif dari berkas DOCX."""
    _validate_zip(data, "DOCX")
    try:
        import docx
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        doc = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise ValueError(f"Gagal membaca struktur dokumen DOCX: {exc}") from exc

    lines: List[str] = []
    table_count = 0

    # 0. Kumpulkan seluruh gambar relasi dokumen untuk deteksi frekuensi logo/watermark
    all_doc_images: List[bytes] = []
    try:
        for _, rel in getattr(doc.part, "related_parts", {}).items():
            if hasattr(rel, "content_type") and "image" in rel.content_type and getattr(rel, "blob", None):
                all_doc_images.append(rel.blob)
    except Exception:
        pass

    global_hash_counts = count_image_frequencies(all_doc_images)
    processed_rids: Set[str] = set()

    # 1. Ekstraksi header dokumen unik (deduplikasi across sections, abaikan nomor halaman murni)
    header_texts: List[str] = []
    footer_texts: List[str] = []
    seen_hf = set()

    for section in doc.sections:
        if getattr(section, "header", None):
            for p in section.header.paragraphs:
                txt = p.text.strip()
                if txt and txt not in seen_hf and not _PAGE_NUM_ONLY_RE.match(txt):
                    seen_hf.add(txt)
                    header_texts.append(txt)
        if getattr(section, "footer", None):
            for p in section.footer.paragraphs:
                txt = p.text.strip()
                if txt and txt not in seen_hf and not _PAGE_NUM_ONLY_RE.match(txt):
                    seen_hf.add(txt)
                    footer_texts.append(txt)

    if header_texts:
        lines.append(f"[Header: {' | '.join(header_texts)}]")

    # 2. Ekstraksi elemen body secara berurutan
    for child in doc.element.body:
        tag = child.tag.split("}")[-1]
        if tag == "p":
            p = Paragraph(child, doc)
            text = p.text.strip()
            if text:
                lines.append(_heading_prefix(p) + text)

            # Cek gambar inline di dalam paragraf
            try:
                rids = p._element.xpath(".//a:blip/@r:embed")
                for rid in rids:
                    if rid not in processed_rids and rid in doc.part.related_parts:
                        processed_rids.add(rid)
                        img_blob = getattr(doc.part.related_parts[rid], "blob", None)
                        if img_blob:
                            ocr_texts = extract_selective_image_text(
                                images_on_part=[img_blob],
                                global_hash_counts=global_hash_counts,
                                text_length_on_part=len(text),
                            )
                            if ocr_texts:
                                lines.extend(ocr_texts)
            except Exception:
                pass

        elif tag == "tbl":
            table = Table(child, doc)
            raw_rows: List[List[Optional[str]]] = []
            for row in table.rows:
                seen_tcs_in_row = set()
                row_cells: List[Optional[str]] = []
                for c in row.cells:
                    if c._tc in seen_tcs_in_row:
                        row_cells.append("")
                    else:
                        seen_tcs_in_row.add(c._tc)
                        val = c.text.strip()
                        row_cells.append(val if val else "")
                if any(row_cells):
                    raw_rows.append(row_cells)

            if raw_rows:
                records = rows_to_records(raw_rows, _Carry())
                if records:
                    table_count += 1
                    lines.extend(records)

    # 3. Footer dokumen unik di akhir naskah
    if footer_texts:
        lines.append(f"[Footer: {' | '.join(footer_texts)}]")

    content = "\n".join(lines).strip()
    if not content:
        return []
    return [ExtractedPart(text=content, label="Dokumen", table_count=table_count)]
