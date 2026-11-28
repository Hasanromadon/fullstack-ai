import io
import pytest
import pandas as pd

from app.schemas.dossier import DossierExportRequest
from app.services.dossier_exporter import DossierExporterService


def test_compile_dossier_generates_sha256_and_payload():
    """Memastikan dossier terkompilasi dengan ID unik, tanda tangan SHA-256, dan metadata lengkap."""
    req = DossierExportRequest(
        question="Berapa laba bersih perseroan tahun 2024?",
        answer="Laba bersih tahun berjalan perseroan pada tahun 2024 tercatat sebesar Rp 450.000.000.",
        sources=[
            {
                "text": "Laba bersih tahun berjalan perseroan tahun 2024 mencapai Rp 450.000.000.",
                "meta": {"source": "lap_keuangan.pdf", "page": 12, "bbox": [50.0, 100.0, 400.0, 150.0]},
                "score": 0.94
            }
        ],
        user_id="auditor_hasan",
        session_id="session_audit_01",
        classification="STRICTLY CONFIDENTIAL"
    )

    dossier = DossierExporterService.compile_dossier(req)

    assert dossier.dossier_id.startswith("DOSSIER-")
    assert len(dossier.digital_signature_sha256) == 64  # SHA-256 hexdigest
    assert dossier.classification == "STRICTLY CONFIDENTIAL"
    assert dossier.auditor_id == "auditor_hasan"
    assert len(dossier.evidence_grounding) == 1
    assert dossier.evidence_grounding[0].page == 12
    assert dossier.evidence_grounding[0].bbox == [50.0, 100.0, 400.0, 150.0]
    assert dossier.integrity_attestation["visual_coordinates_present"] is True


def test_compile_dossier_includes_verified_math():
    """Memastikan dossier otomatis memverifikasi matematika deterministik dari konteks dokumen."""
    req = DossierExportRequest(
        question="Berapa selisih UMK Kota Bekasi dan Kabupaten Subang tahun 2026?",
        answer="Selisih UMK Kota Bekasi dan Kabupaten Subang adalah Rp 2.261.961.",
        sources=[
            {
                "text": "Kota Bekasi menetapkan UMK sebesar Rp 5.999.443 pada tahun 2026.",
                "meta": {"source": "kepgub_umk.pdf", "page": 3}
            },
            {
                "text": "Kabupaten Subang memiliki besaran UMK Rp 3.737.482 untuk tahun 2026.",
                "meta": {"source": "kepgub_umk.pdf", "page": 5}
            }
        ]
    )

    dossier = DossierExporterService.compile_dossier(req)

    assert len(dossier.math_proofs) >= 1
    proof = dossier.math_proofs[0]
    assert proof.operation == "difference"
    assert "2.261.961" in proof.result
    assert dossier.integrity_attestation["mathematical_proof_verified"] is True


def test_compile_dossier_extracts_regulatory_graph():
    """Memastikan dossier mengekstraksi dependensi rujukan klausul antar-pasal."""
    req = DossierExportRequest(
        question="Apa dasar penetapan sanksi denda?",
        answer="Sanksi diatur pada Pasal 18 dengan merujuk ketentuan Pasal 14.",
        sources=[
            {
                "text": "Pasal 18: Pelanggaran ketentuan sebagaimana dimaksud dalam Pasal 14 dikenakan sanksi denda.",
                "meta": {"source": "uu_cyber.pdf", "page": 20}
            }
        ]
    )

    dossier = DossierExporterService.compile_dossier(req)

    assert len(dossier.regulatory_graph) >= 1
    edge = dossier.regulatory_graph[0]
    assert edge.source_clause == "Pasal 18"
    assert edge.target_clause == "Pasal 14"
    assert edge.relation == "references"


def test_export_xlsx_produces_valid_workbook():
    """Memastikan fungsi export_xlsx menghasilkan biner Excel valid dengan semua lembar kerja."""
    req = DossierExportRequest(
        question="Kaji pertumbuhan aset perseroan",
        answer="Aset tumbuh dari 100jt menjadi 150jt (+50%).",
        sources=[
            {
                "text": "Pasal 10\nAset tahun 2024 tercatat 150000000 sedangkan tahun 2023 sebesar 100000000.",
                "meta": {"source": "laporan.pdf", "page": 1, "bbox": [10.0, 20.0, 200.0, 100.0]}
            }
        ]
    )

    dossier = DossierExporterService.compile_dossier(req)
    xlsx_bytes = DossierExporterService.export_xlsx(dossier)

    assert len(xlsx_bytes) > 1000
    # Verifikasi dapat dibaca ulang oleh pandas ExcelFile
    excel_file = pd.ExcelFile(io.BytesIO(xlsx_bytes), engine="openpyxl")
    assert "Ringkasan Eksekutif" in excel_file.sheet_names
    assert "Matriks Bukti Fisik" in excel_file.sheet_names


def test_export_html_produces_styled_report():
    """Memastikan export_html menghasilkan dokumen cetak lengkap dengan CSS dan segel SHA-256."""
    req = DossierExportRequest(
        question="Apakah dokumen aman?",
        answer="Dokumen lolos verifikasi integritas.",
        sources=[
            {
                "text": "Hasil audit internal menyatakan kepatuhan.",
                "meta": {"source": "audit.pdf", "page": 1}
            }
        ]
    )

    dossier = DossierExporterService.compile_dossier(req)
    html = DossierExporterService.export_html(dossier)

    assert "<!DOCTYPE html>" in html
    assert dossier.dossier_id in html
    assert dossier.digital_signature_sha256 in html
    assert "SEGEL INTEGRITAS DIGITAL" in html


def test_dossier_api_export_endpoints():
    """Memastikan REST endpoint /api/v1/dossier/export melayani format JSON, XLSX, dan HTML."""
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    payload = {
        "question": "Berapa pertumbuhan laba perseroan?",
        "answer": "Pertumbuhan mencapai 50%.",
        "sources": [
            {
                "text": "Laba bertumbuh dari 100jt menjadi 150jt.",
                "meta": {"source": "annual_report.pdf", "page": 4, "bbox": [10.0, 20.0, 100.0, 50.0]}
            }
        ],
        "format": "json"
    }

    # 1. Test JSON
    res_json = client.post("/api/v1/dossier/export", json=payload)
    assert res_json.status_code == 200
    data = res_json.json()
    assert data["success"] is True
    assert "dossier_id" in data["data"]
    assert "digital_signature_sha256" in data["data"]

    # 2. Test XLSX
    payload["format"] = "xlsx"
    res_xlsx = client.post("/api/v1/dossier/export", json=payload)
    assert res_xlsx.status_code == 200
    assert "application/vnd.openxmlformats" in res_xlsx.headers["content-type"]
    assert len(res_xlsx.content) > 500

    # 3. Test HTML
    payload["format"] = "html"
    res_html = client.post("/api/v1/dossier/export", json=payload)
    assert res_html.status_code == 200
    assert "text/html" in res_html.headers["content-type"]
    assert "LAPORAN AUDIT & DOSSIER KEPATUHAN" in res_html.text
