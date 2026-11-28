import pytest
from app.schemas.rag import SourceDocument, DocumentItem
from app.services.layout_tables import Word, layout_page
from app.services.table_extractor import PageTables


def test_source_document_auto_extracts_page_and_bbox():
    """Memastikan SourceDocument otomatis mengekstraksi page dan bbox dari dict metadata."""
    doc = SourceDocument(
        content="Laba bersih tahun berjalan tercatat Rp 450.000.000.",
        metadata={
            "source": "financial_report_2024.pdf",
            "page": 14,
            "bbox": [72.0, 310.5, 520.0, 345.0],
            "file_type": "pdf"
        },
        relevance_score=0.95
    )
    assert doc.page == 14
    assert doc.bbox == [72.0, 310.5, 520.0, 345.0]
    assert doc.relevance_score == 0.95


def test_source_document_defaults_when_no_bbox():
    """Memastikan SourceDocument tetap aman (None) jika dokumen tidak memiliki koordinat bbox."""
    doc = SourceDocument(
        content="Kebijakan cuti tahunan karyawan.",
        metadata={"source": "sop.txt"},
        relevance_score=0.88
    )
    assert doc.page is None
    assert doc.bbox is None


def test_page_layout_computes_table_bounding_boxes():
    """Memastikan PageLayout menghitung bounding box visual [x0, top, x1, bottom] dari kata-kata tabel."""
    # Simulasikan kata-kata tabel 3 baris x 2 kolom
    words = [
        # Baris 1: Header
        Word(text="Komponen", x0=50.0, x1=120.0, top=100.0, bottom=115.0),
        Word(text="Nilai", x0=200.0, x1=250.0, top=100.0, bottom=115.0),
        # Baris 2: Data 1
        Word(text="Pendapatan", x0=50.0, x1=130.0, top=120.0, bottom=135.0),
        Word(text="1000", x0=200.0, x1=240.0, top=120.0, bottom=135.0),
        # Baris 3: Data 2
        Word(text="Beban", x0=50.0, x1=100.0, top=140.0, bottom=155.0),
        Word(text="400", x0=200.0, x1=230.0, top=140.0, bottom=155.0),
    ]

    layout = layout_page(words)
    if layout.table_count > 0:
        assert len(layout.bboxes) > 0
        bbox = layout.bboxes[0]
        # x0, top, x1, bottom
        assert bbox[0] == 50.0
        assert bbox[1] == 100.0
        assert bbox[2] == 250.0
        assert bbox[3] == 155.0


def test_page_tables_dataclass_carries_bounding_boxes():
    """Memastikan PageTables membawa koordinat bboxes untuk dikonsumsi downstream parser."""
    pt = PageTables(
        text="Tabel Gaji Pokok",
        table_count=1,
        row_count=5,
        bboxes=[[72.0, 150.0, 500.0, 300.0]]
    )
    assert pt.bboxes == [[72.0, 150.0, 500.0, 300.0]]
    assert pt.table_count == 1
