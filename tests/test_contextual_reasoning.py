import pytest
import asyncio
from langchain_core.messages import HumanMessage, AIMessage
from app.services.query_rewriter import ContextualQueryRewriter
from app.services.rag.prompt_builder import RAGPromptBuilder
from app.services.rag.orchestrator import RAGService
from app.schemas.rag import RAGQueryRequest


@pytest.mark.asyncio
async def test_query_rewriter_entity_and_comparative_resolution():
    """Memverifikasi bahwa ContextualQueryRewriter berhasil mengekstrak entitas konkret untuk pertanyaan komparatif."""
    rewriter = ContextualQueryRewriter()
    history = [
        HumanMessage(content="berikan aku data umk 2026"),
        AIMessage(content="Dokumen resmi DAFTAR-UMK-TAHUN-2026.pdf mencakup daftar Upah Minimum 2026."),
        HumanMessage(content="umk tertinggi?"),
        AIMessage(content="Daerah dengan UMK tertinggi tahun 2026 adalah Kota Bekasi sebesar Rp 5.999.443,00."),
        HumanMessage(content="terendah?"),
        AIMessage(content="Daerah dengan UMK terendah tahun 2026 adalah Kabupaten Subang sebesar Rp 3.737.482,00.")
    ]

    rewritten = await rewriter.rewrite_if_needed("selisihnya?", history)
    
    # Kueri mandiri harus menyebutkan entitas komparasi secara eksplisit
    assert "Kota Bekasi" in rewritten or "Bekasi" in rewritten
    assert "Kabupaten Subang" in rewritten or "Subang" in rewritten
    assert "selisih" in rewritten.lower()
    # Harus bersih dari label prefix
    assert not rewritten.lower().startswith("pertanyaan mandiri:")


@pytest.mark.asyncio
async def test_query_rewriter_pronoun_resolution():
    """Memverifikasi bahwa ContextualQueryRewriter menggantikan kata ganti dengan subjek yang benar."""
    rewriter = ContextualQueryRewriter()
    history = [
        HumanMessage(content="Berapa plafon kacamata per tahun?"),
        AIMessage(content="Plafon kacamata sebesar Rp 5.000.000 per tahun.")
    ]

    rewritten = await rewriter.rewrite_if_needed("Itu diajukannya kemana?", history)
    assert "kacamata" in rewritten.lower()
    assert not rewritten.lower().startswith("pertanyaan mandiri:")


def test_rag_prompt_builder_contains_arithmetic_guidance():
    """Memverifikasi bahwa system prompt RAG secara eksplisit mengizinkan perhitungan matematika dan komparasi."""
    prompt_builder = RAGPromptBuilder()
    prompt_template = prompt_builder.get_prompt_template()
    template_str = prompt_template.messages[0].prompt.template
    
    assert "KOMPARASI & PERHITUNGAN MATEMATIKA" in template_str
    assert "presisi" in template_str


@pytest.mark.asyncio
async def test_e2e_multiturn_arithmetic_calculation():
    """Memverifikasi skenario 4-turn nyata di mana 'selisihnya?' menghasilkan perhitungan aritmatika Rp 2.261.961."""
    rag = RAGService()
    await rag.ensure_initialized()
    session_id = rag.memory_service.get_or_create_session()

    # Pre-populate 3 turn awal
    rag.memory_service.add_interaction(
        session_id,
        "berikan aku data umk 2026",
        "Dokumen resmi DAFTAR-UMK-TAHUN-2026.pdf mencakup daftar UMK 2026. Kota Bekasi: Rp 5.999.443,00. Kabupaten Subang: Rp 3.737.482,00."
    )
    rag.memory_service.add_interaction(
        session_id,
        "umk tertinggi?",
        "Daerah yang memiliki UMK tertinggi pada tahun 2026 adalah Kota Bekasi dengan nilai UMK sebesar Rp 5.999.443,00."
    )
    rag.memory_service.add_interaction(
        session_id,
        "terendah?",
        "Daerah yang memiliki UMK terendah pada tahun 2026 adalah Kabupaten Subang dengan nilai UMK sebesar Rp 3.737.482,00."
    )

    req = RAGQueryRequest(question="selisihnya?", session_id=session_id)
    resp, lat = await rag.query_rag(req)

    # Verifikasi bukan refusal
    assert "Informasi tidak ditemukan" not in resp.answer
    assert lat.confidence_score >= 0.40
    # Verifikasi hasil perhitungan selisih: 5.999.443 - 3.737.482 = 2.261.961
    assert "2.261.961" in resp.answer or "2,261,961" in resp.answer
