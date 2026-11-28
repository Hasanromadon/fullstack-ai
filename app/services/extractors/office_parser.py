"""Office and Tabular document parser yielding DocumentItem lists."""

from typing import List
from fastapi import HTTPException

from app.schemas.rag import DocumentItem
from app.services.extractors.docx_extractor import extract_docx
from app.services.extractors.xlsx_extractor import extract_xlsx
from app.services.extractors.pptx_extractor import extract_pptx
from app.services.extractors.html_extractor import extract_html
from app.services.extractors.csv_extractor import extract_csv


def parse_office_document(content_bytes: bytes, safe_filename: str, ext: str) -> List[DocumentItem]:
    """Ekstraksi dokumen Office atau tabular (CSV/HTML) menjadi daftar DocumentItem."""
    try:
        if ext == ".docx":
            parts = extract_docx(content_bytes)
        elif ext == ".xlsx":
            parts = extract_xlsx(content_bytes)
        elif ext == ".pptx":
            parts = extract_pptx(content_bytes)
        elif ext in (".html", ".htm"):
            parts = extract_html(content_bytes)
        elif ext == ".csv":
            parts = extract_csv(content_bytes)
        else:
            parts = []
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

    valid_parts = [p for p in parts if len(p.text.strip()) >= 5]
    if not valid_parts:
        raise HTTPException(
            status_code=400,
            detail="Tidak ada konten teks yang dapat diekstrak dari dokumen ini.",
        )

    total_pages = len(valid_parts)
    documents: List[DocumentItem] = []
    for page_num, part in enumerate(valid_parts, 1):
        clean_text = part.text.strip()
        contains_table = part.table_count > 0

        if ext == ".docx":
            base_mode = "docx_records" if contains_table else "docx_text"
        elif ext == ".xlsx":
            base_mode = "xlsx_records"
        elif ext == ".pptx":
            base_mode = "pptx_records" if contains_table else "pptx_text"
        elif ext in (".html", ".htm"):
            base_mode = "html_records" if contains_table else "html_text"
        elif ext == ".csv":
            base_mode = "csv_records"
        else:
            base_mode = "office_text"

        documents.append(DocumentItem(
            content=clean_text,
            metadata={
                "source": safe_filename,
                "file_type": ext.lstrip("."),
                "page": page_num,
                "total_pages": total_pages,
                "section_label": part.label,
                "contains_table": contains_table,
                "table_count": part.table_count,
                "truncated": part.truncated,
                "extraction_mode": base_mode,
            }
        ))

    return documents
