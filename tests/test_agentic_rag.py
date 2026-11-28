import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.services.agent_service import search_company_knowledge_base

@pytest.mark.asyncio
async def test_search_company_knowledge_base_tool_direct():
    """Memastikan tool search_company_knowledge_base dapat dipanggil langsung oleh sistem ReAct agent."""
    # Test kueri valid terhadap basis dokumen
    res = await search_company_knowledge_base.ainvoke({"query": "berapa hari jatah cuti tahunan karyawan baru"})
    assert "Temuan Dokumen Resmi" in res or "cuti" in res.lower()
    assert "Referensi Dokumen" in res or "Internal" in res

    # Test validasi input kosong
    res_empty = await search_company_knowledge_base.ainvoke({"query": "   "})
    assert "Validasi Gagal" in res_empty

@pytest.mark.asyncio
async def test_agentic_rag_end_to_end_reasoning():
    """Memastikan Agent dapat memanggil tool RAG untuk membaca aturan perusahaan."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Pertanyaan yang membutuhkan pencarian dokumen SOP kantor
        res = await client.post(
            "/api/v1/ai/agent",
            json={"question": "Berapa hari jatah cuti tahunan resmi menurut aturan kantor?"}
        )
        assert res.status_code == 200
        data = res.json()["data"]
        # Agent harus memanggil tool search_company_knowledge_base
        tool_names = [t["tool_name"] for t in data["tools_used"]]
        assert "search_company_knowledge_base" in tool_names
        assert "cuti" in data["final_reply"].lower()
