import pytest
from app.services.rag.dynamic_context_guidance import DynamicContextGuidance
from app.services.rag.prompt_builder import RAGPromptBuilder


def test_dynamic_guidance_empty_safe_ranked():
    """Jika tidak ada dokumen, direktif dinamis mengembalikan string kosong."""
    res = DynamicContextGuidance.analyze_and_build_guidance("apa kabar?", [])
    assert res == ""


def test_dynamic_guidance_multi_source_detection():
    """Mendeteksi lebih dari 1 dokumen sumber unik dan menyuntikkan peringatan isolasi anti-Frankenstein."""
    docs = [
        {"text": "Aturan cuti tahunan", "meta": {"source": "Buku_Pedoman.pdf"}},
        {"text": "Daftar UMK wilayah", "meta": {"source": "Regulasi_UMK.pdf"}}
    ]
    res = DynamicContextGuidance.analyze_and_build_guidance("apakah ada perbedaan?", docs)
    assert "<contextual_guidance>" in res
    assert "PERINGATAN INTEGRITAS MULTI-SUMBER" in res
    assert "Buku_Pedoman.pdf" in res
    assert "Regulasi_UMK.pdf" in res
    assert "DILARANG mencampurkan alur" in res


def test_dynamic_guidance_procedural_detection():
    """Mendeteksi kata kunci alur/prosedur atau nomor urut langkah dalam teks dokumen."""
    docs = [
        {
            "text": "1. Login ke portal. 2. Ajukan permohonan. 3. Tunggu approval atasan.",
            "meta": {"source": "SOP_Operasional.pdf"}
        }
    ]
    res = DynamicContextGuidance.analyze_and_build_guidance("bagaimana cara mengajukan?", docs)
    assert "PANDUAN DOKUMEN PROSEDURAL" in res
    assert "kronologis" in res
    assert "kualifikasi staf pelaksana" in res


def test_dynamic_guidance_quantitative_and_superlative():
    """Mendeteksi angka rupiah / persentase dan kueri bernuansa superlatif seperti 'tertinggi'."""
    docs = [
        {
            "text": "Tarif UMK Kota Bekasi ditetapkan sebesar Rp 5.999.443,00 dengan kenaikan 6.5%.",
            "meta": {"source": "Daftar_Upah.pdf"}
        }
    ]
    res = DynamicContextGuidance.analyze_and_build_guidance("wilayah mana yang tertinggi nilainya?", docs)
    assert "PANDUAN DATA KUANTITATIF & TABEL" in res
    assert "PANDUAN RESOLUSI SUPERLATIF" in res


def test_prompt_builder_integration_with_dynamic_guidance():
    """Memastikan RAGPromptBuilder menyuntikkan DynamicContextGuidance secara otomatis ke context string."""
    docs = [
        {
            "text": "1. Mengajukan form reimbursement senilai Rp 500.000 via portal untuk persetujuan manager.",
            "meta": {"source": "Pedoman_Keuangan.pdf", "page": 1}
        }
    ]
    context_str = RAGPromptBuilder.build_context_string(
        top_ranked=docs,
        query="bagaimana langkah reimbursement terbesar?"
    )
    assert "<reference_documents>" in context_str
    assert "<contextual_guidance>" in context_str
    assert "PANDUAN DOKUMEN PROSEDURAL" in context_str
    assert "PANDUAN DATA KUANTITATIF & TABEL" in context_str
