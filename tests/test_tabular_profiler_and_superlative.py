import pytest
from app.services.rag.tabular_profiler import (
    parse_numeric_value,
    is_valid_numeric_field,
    extract_structured_records,
    extract_narrative_numeric_claims,
    build_numeric_macro_profile
)
from app.services.rag.confidence_gate import (
    is_superlative_query,
    is_aggregation_query,
    is_broad_query
)

def test_parse_numeric_value_formats():
    # European / Indonesian format (dot thousand, comma decimal)
    assert parse_numeric_value("Rp 5.999.443,00") == 5999443.0
    assert parse_numeric_value("2.500.000,50") == 2500000.5
    assert parse_numeric_value("12,5%") == 12.5
    
    # US / English format (comma thousand, dot decimal)
    assert parse_numeric_value("$5,999,443.00") == 5999443.0
    assert parse_numeric_value("2,500,000.50") == 2500000.5
    
    # Word multipliers
    assert parse_numeric_value("12.5 Miliar") == 12500000000.0
    assert parse_numeric_value("45 Juta") == 45000000.0
    assert parse_numeric_value("850 Ribu") == 850000.0

def test_numeric_field_validation():
    assert is_valid_numeric_field("UMK 2026 (Rp)", "5,999,443.00") is True
    assert is_valid_numeric_field("Gaji Pokok", "Rp 12.500.000") is True
    assert is_valid_numeric_field("KETERANGAN", "Keputusan Gubernur No 561") is False
    assert is_valid_numeric_field("NO", "1") is False
    assert is_valid_numeric_field("HALAMAN", "2") is False

def test_superlative_and_aggregation_intent_detection():
    assert is_superlative_query("daerah mana yang tertinggi?") is True
    assert is_superlative_query("siapa dengan tunjangan terendah?") is True
    assert is_superlative_query("apa produk paling besar penjualannya?") is True
    assert is_superlative_query("ranking 3 teratas") is True
    assert is_superlative_query("jadwal jam kerja normal") is False
    
    assert is_aggregation_query("jumlahkan UMK Jawa Tengah") is True
    assert is_aggregation_query("berapa totalnya?") is True
    assert is_aggregation_query("hitung rata-rata tunjangan") is True
    assert is_aggregation_query("syarat cuti tahunan") is False
    
    # is_broad_query must encompass both
    assert is_broad_query("Berapa data UMK tahun 2026 dan daerah mana yang tertinggi?") is True
    assert is_broad_query("jumlahkan seluruh tunjangan") is True

def test_build_numeric_macro_profile_from_tables():
    sample_corpus = """
NO: 1; PROVINSI: JAWA BARAT; KABUPATEN/KOTA: Kota Bekasi; UMK 2026 (Rp): 5,999,443.00; KETERANGAN: SK GUB
NO: 2; PROVINSI: JAWA BARAT; KABUPATEN/KOTA: Kabupaten Karawang; UMK 2026 (Rp): 5,886,853.00; KETERANGAN: SK GUB
NO: 3; PROVINSI: JAWA TENGAH; KABUPATEN/KOTA: Kota Semarang; UMK 2026 (Rp): 3,500,000.00; KETERANGAN: SK GUB
NO: 4; PROVINSI: JAWA TENGAH; KABUPATEN/KOTA: Kabupaten Wonogiri; UMK 2026 (Rp): 2,335,126.00; KETERANGAN: SK GUB
    """
    profile = build_numeric_macro_profile(sample_corpus, "DAFTAR-UMK.pdf")
    assert profile is not None
    assert "Maksimum Global" in profile
    assert "Kota Bekasi" in profile
    assert "Minimum Global" in profile
    assert "Kabupaten Wonogiri" in profile

def test_build_numeric_macro_profile_from_narrative():
    sample_narrative = """
Kebijakan Tunjangan Operasional 2026:
Bagi staf level 1 diberikan tunjangan transportasi sebesar Rp 850.000 per bulan.
Sedangkan untuk manajer mendapatkan tunjangan sebesar Rp 3.200.000 per bulan.
Untuk posisi Direksi dialokasikan sebesar Rp 7.500.000 per bulan.
    """
    profile = build_numeric_macro_profile(sample_narrative, "Kebijakan_Tunjangan.pdf")
    assert profile is not None
    assert "KLAIM KUANTITATIF & EKSTREM DOKUMEN" in profile
    assert "Direksi" in profile
    assert "Rp 7.500.000" in profile

def test_zero_dictionary_foreign_language_profiling():
    """Memverifikasi profiling statistik berhasil pada bahasa asing (Jerman/Spanyol) tanpa kamus kata kunci."""
    german_table = """
Zeile | Stadt | Umsatz
1 | Berlin | 8.500.000,00
2 | Hamburg | 6.200.000,00
3 | München | 9.100.000,00
4 | Köln | 4.800.000,00
    """
    profile = build_numeric_macro_profile(german_table, "deutschland_umsatz.csv")
    assert profile is not None
    assert "Maksimum Global" in profile
    assert "München" in profile
    assert "9.100.000,00" in profile
    assert "Minimum Global" in profile
    assert "Köln" in profile

def test_english_narrative_claim_profiling():
    """Memverifikasi ekstraksi klaim numerik naratif berbahasa Inggris."""
    english_narrative = """
Financial Performance 2024:
Total operating revenue reached $45.2 billion in fiscal year 2024.
Capital expenditure amounted to $12.8 billion during the period.
Research and development expenditure was valued at $3.5 billion.
    """
    profile = build_numeric_macro_profile(english_narrative, "Annual_Report.pdf")
    assert profile is not None
    assert "KLAIM KUANTITATIF & EKSTREM DOKUMEN" in profile
    assert "$45.2 billion" in profile or "45.2 billion" in profile
    assert "$12.8 billion" in profile or "12.8 billion" in profile
