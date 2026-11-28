import pytest
from app.services.rag.clause_graph_linking import ClauseGraphLinker
from app.services.rag.prompt_builder import RAGPromptBuilder


def test_extract_clause_anchors():
    """Memastikan ekstraksi anchor pasal/artikel/bab berjalan deterministik."""
    sample_text = """
    Pasal 18
    (1) Pengelola data wajib memberikan notifikasi insiden keamanan dalam kurun waktu 3 x 24 jam.
    (2) Ketentuan teknis diatur lebih lanjut.
    """
    anchors = ClauseGraphLinker.extract_clause_anchors(sample_text)
    assert "Pasal 18" in anchors


def test_extract_cross_references():
    """Memastikan rujukan silang (cross-references) terdeteksi dan tidak menyertakan self-reference."""
    sample_text = """
    Pasal 18
    Pelanggaran terhadap ketentuan sebagaimana dimaksud dalam Pasal 14 ayat (1) dan merujuk pada Pasal 21
    dikenakan sanksi administratif sebagaimana diatur dalam Pasal 18 ayat (2).
    """
    anchors = ClauseGraphLinker.extract_clause_anchors(sample_text)
    refs = ClauseGraphLinker.extract_cross_references(sample_text, self_anchors=anchors)

    assert "Pasal 14" in refs
    assert "Pasal 21" in refs
    # Self-reference ke Pasal 18 harus tereliminasi
    assert "Pasal 18" not in refs


def test_build_clause_graph():
    """Memastikan graf klausul menghasilkan nodes dan edges terarah secara lengkap."""
    chunks = [
        {
            "text": "Pasal 12\nSetiap pengembang wajib memiliki izin usaha.",
            "meta": {"source": "uu_ciptaker.pdf", "page": 4}
        },
        {
            "text": "Pasal 15\nKewajiban sebagaimana dimaksud dalam Pasal 12 dikecualikan untuk UMKM.",
            "meta": {"source": "uu_ciptaker.pdf", "page": 6}
        }
    ]
    graph = ClauseGraphLinker.build_clause_graph(chunks)
    assert graph["total_clauses"] >= 2
    assert graph["total_relations"] >= 1

    edge = graph["edges"][0]
    assert edge["source"] == "Pasal 15"
    assert edge["target"] == "Pasal 12"
    assert edge["relation"] == "references"


def test_expand_regulatory_context_multihop():
    """Memastikan Graph Context Expansion menarik klausul pendukung dari candidate pool."""
    top_ranked = [
        {
            "text": "Pasal 18: Sanksi denda administratif sebagaimana dimaksud dalam Pasal 14 diberikan setelah peringatan ke-3.",
            "meta": {"source": "peraturan_menteri.pdf", "page": 10}
        }
    ]
    candidates = [
        {
            "text": "Pasal 14: Besaran denda administratif ditetapkan paling banyak sebesar Rp 50.000.000 per pelanggaran.",
            "meta": {"source": "peraturan_menteri.pdf", "page": 8}
        },
        {
            "text": "Pasal 99: Ketentuan peralihan.",
            "meta": {"source": "peraturan_menteri.pdf", "page": 50}
        }
    ]

    expansion = ClauseGraphLinker.expand_regulatory_context(top_ranked, candidates)
    assert "Pasal 14" in expansion["expanded_clauses"]
    assert "<regulatory_cross_references>" in expansion["directive"]
    assert "Pasal 14 - Sumber: peraturan_menteri.pdf, Hal. 8" in expansion["directive"]
    assert "Rp 50.000.000" in expansion["directive"]


def test_prompt_builder_integrates_clause_graph():
    """Memastikan RAGPromptBuilder merangkai direktif clause graph bersama user profile dan math engine."""
    top_ranked = [
        {
            "text": "Pasal 20: Persyaratan merujuk pada Pasal 5 ayat (2).",
            "meta": {"source": "regulasi.pdf", "page": 12}
        }
    ]
    candidates = [
        {
            "text": "Pasal 5: Dokumen izin lingkungan dan AMDAL.",
            "meta": {"source": "regulasi.pdf", "page": 3}
        }
    ]

    directive = RAGPromptBuilder.assemble_auxiliary_directives(
        user_id="user_test",
        query="Apa syarat menurut Pasal 20?",
        safe_ranked=top_ranked,
        candidates=candidates
    )

    assert "<regulatory_cross_references>" in directive
    assert "Pasal 5" in directive
