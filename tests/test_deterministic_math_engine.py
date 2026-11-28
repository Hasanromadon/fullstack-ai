"""Unit tests untuk Deterministic Arithmetic & Math Verification Engine."""

from decimal import Decimal
import pytest
from app.services.rag.math_engine import (
    parse_decimal_safe,
    format_idr,
    DeterministicMathEngine,
)


def test_parse_decimal_safe():
    # 1. Indonesian thousands with dots
    assert parse_decimal_safe("5.999.443") == Decimal("5999443")
    assert parse_decimal_safe("Rp 5.999.443,00") == Decimal("5999443.00")
    assert parse_decimal_safe("Rp15.030.524.253,50") == Decimal("15030524253.50")

    # 2. English format with commas
    assert parse_decimal_safe("$217.71") == Decimal("217.71")
    assert parse_decimal_safe("9,916,999,680") == Decimal("9916999680")

    # 3. Simple floats and integers
    assert parse_decimal_safe("1250000") == Decimal("1250000")
    assert parse_decimal_safe("75.5") == Decimal("75.5")
    assert parse_decimal_safe("invalid") is None


def test_format_idr():
    assert format_idr(Decimal("5999443")) == "Rp5.999.443"
    assert format_idr(Decimal("2261961.50")) == "Rp2.261.961,50"
    assert format_idr(Decimal("-500000")) == "-Rp500.000"


def test_detect_operations():
    engine = DeterministicMathEngine
    assert engine.detect_operation("Berapa selisih UMK Bekasi dan Subang?") == "difference"
    assert engine.detect_operation("Berapa rasio Belanja Operasi terhadap Total Aset?") == "ratio"
    assert engine.detect_operation("Berapa persentase realisasi anggaran?") == "percentage"
    assert engine.detect_operation("Berapa pertumbuhan GDP tahun ini?") == "growth"
    assert engine.detect_operation("Berapa total aset keseluruhan?") == "sum"
    assert engine.detect_operation("Siapa nama bupati Bekasi?") is None


def test_verify_and_compute_difference():
    engine = DeterministicMathEngine
    query = "Berapa selisih UMK Kota Bekasi dan Kabupaten Subang tahun 2026?"
    docs = [
        {"text": "Kota Bekasi menetapkan UMK sebesar Rp 5.999.443 pada tahun 2026."},
        {"text": "Kabupaten Subang memiliki upah minimum Rp 3.737.482 tahun 2026."}
    ]

    proof = engine.verify_and_compute(query, docs)
    assert proof is not None
    assert proof["operation"] == "difference"
    # 5.999.443 - 3.737.482 = 2.261.961
    assert "2.261.961" in proof["result"]
    assert "<verified_calculation operation=\"difference\">" in proof["directive"]
    assert "2.261.961" in proof["directive"]


def test_verify_and_compute_percentage_and_ratio():
    engine = DeterministicMathEngine
    query = "Berapa rasio dan persentase nilai A terhadap nilai B?"
    docs = [
        {"text": "Nilai realisasi anggaran belanja A adalah Rp 50.000.000."},
        {"text": "Plafon pagu anggaran B adalah Rp 100.000.000."}
    ]

    proof_ratio = engine.verify_and_compute("Berapa rasio A terhadap B?", docs)
    assert proof_ratio is not None
    assert proof_ratio["operation"] == "ratio"
    assert "0.5000x" in proof_ratio["result"]

    proof_pct = engine.verify_and_compute("Berapa persentase A terhadap B?", docs)
    assert proof_pct is not None
    assert proof_pct["operation"] == "percentage"
    assert "50.00%" in proof_pct["result"]


def test_verify_and_compute_growth():
    engine = DeterministicMathEngine
    query = "Berapa pertumbuhan pendapatan tahun 2024 dibanding tahun 2023?"
    docs = [
        {"text": "Pendapatan tahun 2024 mencapai Rp 150.000.000."},
        {"text": "Pendapatan tahun 2023 tercatat sebesar Rp 100.000.000."}
    ]

    proof = engine.verify_and_compute(query, docs)
    assert proof is not None
    assert proof["operation"] == "growth"
    # (150 - 100) / 100 * 100% = +50.00%
    assert "+50.00%" in proof["result"]


def test_verify_math_api_endpoint():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    resp = client.post(
        "/api/v1/rag/verify-math",
        json={
            "query": "Berapa selisih UMK Kota Bekasi dan Kabupaten Subang tahun 2026?",
            "contexts": [
                "Kota Bekasi menetapkan UMK sebesar Rp 5.999.443 pada tahun 2026.",
                "Kabupaten Subang memiliki upah minimum Rp 3.737.482 tahun 2026."
            ]
        }
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    data = body["data"]
    assert data["operation"] == "difference"
    assert "2.261.961" in data["result"]
    assert "<verified_calculation" in data["directive"]


_UMK_DOCS = [{"text": (
    "[DAFTAR-UMK-TAHUN-2026.pdf | Halaman 1 | Tabel]\n"
    "Daftar UMK Tahun 2026 Resmi: Kota Bekasi sebesar Rp 5.999.443,00; Kabupaten Karawang sebesar Rp 5.599.592,00; "
    "Kabupaten Subang sebesar Rp 3.737.482,00; Kota Banjar sebesar Rp 2.221.468,00."
)}]


def test_difference_binds_numbers_to_named_entities_not_document_order():
    res = DeterministicMathEngine.verify_and_compute(
        "Berapa selisih UMK tahun 2026 antara Kota Bekasi dan Kabupaten Subang?", _UMK_DOCS
    )
    assert res["result"] == "Rp2.261.961"
    assert "Kota Bekasi" in res["formula"] and "Kabupaten Subang" in res["formula"]


def test_entity_binding_handles_prefixed_phrases_and_ignores_header_page_number():
    res = DeterministicMathEngine.verify_and_compute(
        "Berapa selisih UMK Kota Bekasi dan UMK Kota Banjar tahun 2026?", _UMK_DOCS
    )
    assert res["result"] == "Rp3.777.975"
    # nomor halaman pada header chunk ('Halaman 1') tidak boleh menjadi operand
    assert "Rp1)" not in res["formula"]
