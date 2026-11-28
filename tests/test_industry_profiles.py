"""Pengujian sistem profil industri modular & tenant-agnostic (Pluggable Industry Strategy)."""

import pytest
from app.services.rag.industry_profiles import (
    get_industry_profile,
    detect_industry_profile,
    register_custom_profile,
    IndustryProfile,
)
from app.services.rag.section_chunker import is_header_line, protect_orphan_headers
from app.services.rag.score_fusion import extract_entity_phrases
from app.services.rag.prompt_builder import RAGPromptBuilder


def test_get_industry_profile_defaults():
    prof_default = get_industry_profile()
    assert prof_default.name == "general"

    prof_legal = get_industry_profile("legal_regulatory")
    assert prof_legal.name == "legal_regulatory"
    assert prof_legal.chunk_size == 850

    prof_fin = get_industry_profile("financial_tabular")
    assert prof_fin.name == "financial_tabular"
    assert prof_fin.chunk_size == 650


def test_detect_industry_profile_from_content():
    p_legal = detect_industry_profile("PERATURAN KEPALA BADAN... PASAL 1 KETENTUAN UMUM", "perka.pdf")
    assert p_legal.name == "legal_regulatory"

    p_fin = detect_industry_profile("Laporan Neraca Keuangan Debit Kredit", "laporan.xlsx")
    assert p_fin.name == "financial_tabular"

    p_sop = detect_industry_profile("STANDAR OPERASIONAL PROSEDUR MUTU BAKU PELAKSANA", "sop.pdf")
    assert p_sop.name == "sop_workflow"

    p_tech = detect_industry_profile("API SPECIFICATION ENDPOINT STATUS CODE 200", "api.md")
    assert p_tech.name == "technical_engineering"

    p_gen = detect_industry_profile("Artikel bebas tentang wisata alam di Indonesia", "wisata.txt")
    assert p_gen.name == "general"


def test_register_custom_profile():
    custom = IndustryProfile(
        name="healthcare_clinical",
        description="Profil rekam medis dan uji klinis",
        chunk_size=600,
        chunk_overlap=80,
        heading_patterns=[r"^\s*Diagnosis:\s+.*", r"^\s*Resep:\s+.*"],
        entity_patterns=[r"\b(?:Paracetamol|Amoxicillin|Ibuprofen)\b"],
        response_directive="Sertakan dosis dan kontraindikasi klinis secara akurat.",
    )
    register_custom_profile(custom)

    retrieved = get_industry_profile("healthcare_clinical")
    assert retrieved.name == "healthcare_clinical"
    assert is_header_line("Diagnosis: Hipertensi Primer", profile_name="healthcare_clinical") is True


def test_extract_entity_phrases_profile_specific():
    legal_q = "Apakah ada sanksi di Pasal 14B dan Perka Nomor 16?"
    phrases = extract_entity_phrases(legal_q, profile_name="legal_regulatory")
    assert any("pasal 14b" in p for p in phrases)
    assert any("nomor 16" in p for p in phrases)

    fin_q = "Berapa total Anggaran dan Laba Bersih yang dialokasikan?"
    fin_phrases = extract_entity_phrases(fin_q, profile_name="financial_tabular")
    assert any("anggaran" in p for p in fin_phrases)
    assert any("laba" in p for p in fin_phrases)


def test_prompt_builder_includes_industry_directive():
    builder = RAGPromptBuilder()
    directive_legal = builder.build_industry_directive("legal_regulatory")
    assert "LEGAL_REGULATORY" in directive_legal
    assert "nomor pasal" in directive_legal.lower()

    directive_sop = builder.build_industry_directive("sop_workflow")
    assert "SOP_WORKFLOW" in directive_sop
    assert "kronologis" in directive_sop.lower()
