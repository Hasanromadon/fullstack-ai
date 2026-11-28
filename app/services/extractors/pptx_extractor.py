"""Ekstraksi dokumen presentasi PPTX per slide dengan recursive group traversal dan selective image OCR."""

import io
from typing import Any, List, Optional, Tuple
from app.services.table_records import _Carry, rows_to_records
from app.services.extractors.common import ExtractedPart, _validate_zip
from app.services.extractors.image_cascade import (
    count_image_frequencies,
    extract_selective_image_text,
)


def _flatten_shapes(
    shape_collection: Any,
    parent_top: int = 0,
    parent_left: int = 0,
) -> List[Tuple[Any, int, int]]:
    """Rekursif menelusuri hierarki bentuk (termasuk GroupShape bertingkat) secara dinamis.

    Mengembalikan daftar tuple (shape, calculated_top, calculated_left) untuk pengurutan spasial.
    """
    flat: List[Tuple[Any, int, int]] = []
    for sh in shape_collection:
        top = (getattr(sh, "top", None) or 0) + parent_top
        left = (getattr(sh, "left", None) or 0) + parent_left

        if hasattr(sh, "shapes") and not getattr(sh, "has_table", False):
            flat.extend(_flatten_shapes(sh.shapes, parent_top=top, parent_left=left))
        else:
            flat.append((sh, top, left))
    return flat


def extract_pptx(data: bytes) -> List[ExtractedPart]:
    """Ekstraksi slide, teks bentuk (termasuk grup rekursif), tabel, gambar selektif, dan catatan pembicara."""
    _validate_zip(data, "PPTX")
    try:
        import pptx

        prs = pptx.Presentation(io.BytesIO(data))
    except Exception as exc:
        raise ValueError(f"Gagal membaca struktur berkas PPTX: {exc}") from exc

    # Pra-pemindaian global: kumpulkan seluruh gambar untuk mendeteksi logo/watermark berulang
    all_doc_images: List[bytes] = []
    for slide in prs.slides:
        for sh, _, _ in _flatten_shapes(slide.shapes):
            if hasattr(sh, "image") and getattr(sh.image, "blob", None):
                all_doc_images.append(sh.image.blob)

    global_hash_counts = count_image_frequencies(all_doc_images)

    parts: List[ExtractedPart] = []

    for idx, slide in enumerate(prs.slides, 1):
        lines: List[str] = []
        table_count = 0

        # 1. Judul slide dahulu
        title_shape = None
        try:
            title_shape = slide.shapes.title
        except Exception:
            pass

        if title_shape and getattr(title_shape, "has_text_frame", False):
            title_text = title_shape.text_frame.text.strip()
            if title_text:
                lines.append(title_text)

        # Bongkar seluruh bentuk pada slide secara rekursif (termasuk nested GroupShape)
        all_flattened = _flatten_shapes(slide.shapes)

        # 2. Teks bentuk selain judul (urut atas ke bawah, kiri ke kanan)
        text_shapes = [
            (sh, top, left) for sh, top, left in all_flattened
            if sh != title_shape and getattr(sh, "has_text_frame", False) and not getattr(sh, "has_table", False)
            and sh.text_frame.text.strip()
        ]
        text_shapes.sort(key=lambda item: (item[1], item[2]))
        for sh, _, _ in text_shapes:
            text = sh.text_frame.text.strip()
            if text:
                lines.append(text)

        # 3. Tabel slide (urut atas ke bawah, kiri ke kanan)
        table_shapes = [
            (sh, top, left) for sh, top, left in all_flattened
            if getattr(sh, "has_table", False)
        ]
        table_shapes.sort(key=lambda item: (item[1], item[2]))

        for tsh, _, _ in table_shapes:
            tbl = tsh.table
            vertical_spanned = set()
            horizontal_spanned = set()
            for r in range(len(tbl.rows)):
                for c in range(len(tbl.columns)):
                    cell = tbl.cell(r, c)
                    if cell.is_merge_origin:
                        for dr in range(cell.span_height):
                            for dc in range(cell.span_width):
                                if dr == 0 and dc == 0:
                                    continue
                                if dr > 0:
                                    vertical_spanned.add((r + dr, c + dc))
                                else:
                                    horizontal_spanned.add((r + dr, c + dc))

            raw_rows: List[List[Optional[str]]] = []
            for r in range(len(tbl.rows)):
                row_cells: List[Optional[str]] = []
                for c in range(len(tbl.columns)):
                    coord = (r, c)
                    if coord in vertical_spanned:
                        row_cells.append(None)
                    elif coord in horizontal_spanned:
                        row_cells.append("")
                    else:
                        val = tbl.cell(r, c).text.strip()
                        row_cells.append(val)
                if any(v for v in row_cells if v):
                    raw_rows.append(row_cells)

            if raw_rows:
                records = rows_to_records(raw_rows, _Carry())
                if records:
                    table_count += 1
                    lines.extend(records)

        # 4. Kaskade OCR Selektif untuk Gambar/Diagram Unik pada Slide
        slide_images = [
            sh.image.blob for sh, _, _ in all_flattened
            if hasattr(sh, "image") and getattr(sh.image, "blob", None)
        ]
        cur_text_len = sum(len(line) for line in lines)
        image_ocr_texts = extract_selective_image_text(
            images_on_part=slide_images,
            global_hash_counts=global_hash_counts,
            text_length_on_part=cur_text_len,
        )
        if image_ocr_texts:
            lines.extend(image_ocr_texts)

        # 5. Catatan pembicara (notes_slide) diawali baris Catatan:
        if getattr(slide, "has_notes_slide", False) and getattr(slide.notes_slide, "notes_text_frame", None):
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                lines.append("Catatan:")
                lines.append(notes)

        # Slide kosong dilewati
        if not lines:
            continue

        parts.append(ExtractedPart(
            text="\n".join(lines),
            label=f"Slide {idx}",
            table_count=table_count,
            truncated=False,
        ))

    return parts
