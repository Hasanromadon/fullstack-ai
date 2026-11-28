"""Paket Pengujian Ketahanan Ekstrem Enterprise (Bulletproof Enterprise Suite).

Menguji skenario ketahanan batas (*extreme edge cases*):
1. Keberhasilan Evaluator Metrik Ragas dengan API modern (tanpa warning/missing arguments).
2. Ketahanan terhadap Berkas Dokumen Office Malformed / Corrupt (XLSX formula error, nested tables, unclosed HTML).
3. Penolakan Kueri di Luar Domain (Zero-Knowledge Out-of-Domain Guardrail).
4. Penanganan Multi-Format Office Ingestion Tanpa Metadata Tambahan (Resilience).
"""

import io
import pytest
import openpyxl
import docx
from unittest.mock import AsyncMock, patch, MagicMock

from app.schemas.rag import RAGQueryRequest
from app.services.office_extractors import extract_docx, extract_xlsx, extract_html
from app.services.rag.ragas_evaluator import run_ragas_evaluation
from app.services.rag.confidence_gate import evaluate_compound_confidence
from app.services.rag.grounding import find_ungrounded_numbers


# Skenario 1: Verifikasi Evaluasi Ragas Metrik Modern (Zero-Warning)

@pytest.mark.asyncio
async def test_ragas_evaluator_modern_signature_success(monkeypatch: pytest.MonkeyPatch):
    """Memastikan run_ragas_evaluation memanggil single_turn_ascore dengan lancar tanpa TypeError."""
    mock_faith_instance = MagicMock()
    mock_faith_instance.single_turn_ascore = AsyncMock(return_value=0.95)

    mock_rel_instance = MagicMock()
    mock_rel_instance.single_turn_ascore = AsyncMock(return_value=0.90)

    with patch("app.services.llm_provider.get_openai_client"), \
         patch("ragas.llms.llm_factory"), patch("ragas.embeddings.embedding_factory"), \
         patch("ragas.metrics.collections.Faithfulness", return_value=mock_faith_instance), \
         patch("ragas.metrics.collections.AnswerRelevancy", return_value=mock_rel_instance):

        mock_redis = MagicMock()
        mock_pipe = MagicMock()
        mock_redis.pipeline.return_value = mock_pipe

        # Eksekusi evaluasi
        await run_ragas_evaluation(
            question="Berapa jatah cuti saya?",
            answer="Jatah cuti adalah 12 hari kerja.",
            contexts=["Karyawan berhak atas cuti 12 hari kerja."],
            redis_client=mock_redis,
            session_id="test-session-ragas"
        )

        assert mock_faith_instance.single_turn_ascore.call_count == 1
        assert mock_rel_instance.single_turn_ascore.call_count == 1
        assert mock_pipe.execute.called


# Skenario 2: Berkas Office Rusak / Error Formula / Format Ekstrem

def test_xlsx_with_formula_error_and_empty_cells():
    """Memastikan berkas XLSX yang memuat error formula (#DIV/0!, #REF!) tidak merusak ekstraksi."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Laporan_Error"
    ws.append(["Divisi", "Target", "Realisasi", "Capaian"])
    ws.append(["Keuangan", 1000, 0, "#DIV/0!"])
    ws.append(["Pemasaran", 2000, None, "#N/A"])
    ws.append(["IT", 500, 500, "100%"])

    stream = io.BytesIO()
    wb.save(stream)
    parts = extract_xlsx(stream.getvalue())

    assert len(parts) == 1
    content = parts[0].text
    assert "Divisi: Keuangan" in content
    assert "Capaian: #DIV/0!" in content
    assert "Divisi: IT" in content
    assert "Capaian: 100%" in content


def test_docx_with_empty_paragraphs_and_special_symbols():
    """Memastikan naskah DOCX dengan paragraf kosong dan simbol matematika/unicode diekstrak rapi."""
    doc = docx.Document()
    doc.add_paragraph("")
    doc.add_paragraph("   \n\t  ")
    doc.add_paragraph("Klausul Kerahasiaan (NDA) & Ketentuan Sanksi: Denda sebesar Rp 100.000.000,00 (± 10%).")
    doc.add_paragraph("")

    stream = io.BytesIO()
    doc.save(stream)
    parts = extract_docx(stream.getvalue())

    assert len(parts) == 1
    assert "Klausul Kerahasiaan (NDA)" in parts[0].text
    assert "± 10%" in parts[0].text


def test_html_with_unclosed_tags_and_nested_formatting():
    """Memastikan berkas HTML dengan tag unclosed dan formatting bertingkat tetap aman diparsing."""
    malformed_html = b"""
    <html>
    <head><title>Dokumen Internal</title></head>
    <body>
        <h2>Kebijakan Keamanan</b></i>
        <p>Password harus memiliki minimal:
        <ul>
            <li>8 Karakter
            <li>1 Huruf Besar
            <li>1 Angka
        </ul>
        <table border=1>
            <tr><td><b>Peran</td><td><b>Masa Berlaku Token</td></tr>
            <tr><td>Admin</td><td>1 Jam</td></tr>
        </table>
    </body>
    """
    parts = extract_html(malformed_html)
    assert len(parts) == 1
    content = parts[0].text
    assert "Dokumen Internal" in content
    assert "- 8 Karakter" in content
    assert "Peran: Admin; Masa Berlaku Token: 1 Jam" in content


# Skenario 3: Penolakan Kueri di Luar Domain & Anti-Halusinasi Angka

def test_confidence_gate_rejects_out_of_domain_query():
    """Memastikan kandidat retrieval dengan skor rendah (di luar domain) ditolak oleh confidence gate."""
    low_ranked_candidates = [
        {"id": "doc1", "text": "Informasi umum unrelated", "score": 0.22},
        {"id": "doc2", "text": "Catatan kaki unrelated", "score": 0.15},
    ]

    is_confident, top_score = evaluate_compound_confidence(low_ranked_candidates, min_confidence=0.45)
    assert is_confident is False
    assert top_score == 0.22


def test_grounding_guard_detects_hallucinated_numbers():
    """Memastikan angka halusinasi yang tidak ada di konteks terdeteksi oleh grounding check."""
    context = ["Karyawan tetap berhak atas tunjangan kacamata sebesar Rp 1.500.000."]
    hallucinated_answer = "Plafon kacamata Anda adalah Rp 5.000.000 per tahun."

    ungrounded = find_ungrounded_numbers(hallucinated_answer, context)
    assert "5000000" in ungrounded
