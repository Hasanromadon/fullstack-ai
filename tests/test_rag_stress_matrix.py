import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.services.rag_service import RAGService
from app.services.document_parser import DocumentParserService
from app.schemas.rag import DocumentItem, IngestRequest

# DIMENSI 1: DOCUMENT INGESTION CHAOS TESTING

def test_sparse_pages_and_number_only_dividers_filtered_safely():
    """Memastikan halaman divider yang hanya berisi nomor halaman (misal '185') 
    dilewati secara aman tanpa memicu crash ValidationError Pydantic min_length=5."""
    # Simulasi multi-halaman: halaman 1 valid, halaman 2 hanya nomor '185', halaman 3 spasi, halaman 4 valid
    raw_markdown = (
        "Bab I: Ketentuan Umum Perpajakan di Indonesia.\n"
        "---\n"
        "185\n"
        "---\n"
        "   \n"
        "---\n"
        "Bab II: Tarif Pajak Penghasilan dan Tata Cara Pembayaran."
    )
    docs, safe_name = DocumentParserService.parse_bytes(raw_markdown.encode("utf-8"), "aturan_chaos.md")
    assert len(docs) >= 1
    # Seluruh dokumen yang lolos harus memiliki panjang >= 5 karakter
    for doc in docs:
        assert len(doc.content.strip()) >= 5

# DIMENSI 2: INDONESIAN MORPHOLOGY & INTENT CLASSIFIER MATRIX

@pytest.mark.parametrize("query,expected_broad", [
    # Variasi morfologi kata 'rangkum' (aglutinasi bahasa Indonesia)
    ("rangkum isi peraturan ini", True),
    ("berikan rangkuman lengkap terkait SDSN", True),
    ("tolong rangkumkan pedoman kantor", True),
    ("merangkum seluruh isi undang-undang", True),
    # Variasi kata 'ringkas'
    ("ringkasan isi kebijakan kerja", True),
    ("ringkas aturan berikut secara singkat", True),
    # Variasi frasa makro / eksplorasi
    ("apa itu SDSN?", True),
    ("apakah itu dokumen perpajakan?", True),
    ("dokumen ini membahas apa sebenarnya?", True),
    ("terkait apa naskah ini dibuat?", True),
    ("aturan apa saja yang tersedia di kantor?", True),
    ("isi dari pedoman operasional", True),
    ("penjelasan lengkap mengenai SOP perusahaan", True),
    # Kueri mikro / spesifik (Harus False agar tidak over-trigger broad router)
    ("Berapa hari jatah cuti tahunan karyawan tetap?", False),
    ("Berapa batas maksimal plafon klaim kacamata per tahun?", False),
    ("Apakah kuitansi harus asli atau boleh fotokopi?", False),
    ("Berapa jam kerja kantor dalam seminggu?", False),
])
def test_indonesian_broad_intent_morphological_classifier(query: str, expected_broad: bool):
    """Memastikan classifier broad-query memahami variasi afiksasi/imbuhan 
    bahasa Indonesia tanpa tertipu oleh word boundary eksak."""
    is_broad = RAGService._is_broad_query(query)
    assert is_broad == expected_broad, f"Kueri '{query}' diharapkan is_broad={expected_broad}, tetapi didapat {is_broad}"

# DIMENSI 3: NEGATIVE OUT-OF-DOMAIN TRAPS (ZERO-LLM COST ENFORCEMENT)

@pytest.mark.parametrize("trap_query", [
    "Bagaimana resep dan takaran bumbu memasak opor ayam kampung gurih?",
    "Cara meracik bumbu rendang daging padang asli yang empuk dan hitam",
    "Rekomendasi build item hero Dota 2 Invoker untuk mid lane",
    "Siapa aktor pemeran utama film Spider-Man No Way Home?",
])
@pytest.mark.asyncio
async def test_negative_out_of_domain_traps_zero_token_cost(trap_query: str):
    """Memastikan pertanyaan di luar topik SOP/perpajakan ditolak tegas oleh Confidence Gate
    dengan zero LLM cost (llm_ms = 0) dan tidak tertipu oleh false positive cross-encoder."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/rag/query",
            json={"question": trap_query}
        )
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        # Harus mengembalikan pesan penolakan resmi
        assert "Informasi tidak ditemukan dalam dokumen resmi perusahaan" in data["data"]["answer"]
        # LLM token tidak boleh terbuang (llm_ms == 0.0)
        assert data["latency"]["llm_ms"] == 0.0

# DIMENSI 4: MACRO IDENTITY RETRIEVAL & CONTEXT EXPANSION

async def _corpus_contains(term: str) -> bool:
    """True bila ada chunk di koleksi live yang memuat `term` (pembacaan saja, tidak mengubah data)."""
    from qdrant_client import AsyncQdrantClient
    from app.core.config import settings
    client = AsyncQdrantClient(url=settings.QDRANT_URL)
    try:
        offset = None
        while True:
            points, offset = await client.scroll(settings.QDRANT_COLLECTION, limit=256, offset=offset, with_payload=True)
            if any(term in (p.payload or {}).get("page_content", "") for p in points):
                return True
            if offset is None:
                return False
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_macro_document_query_end_to_end_context_expansion():
    """Memastikan kueri makro 'apa itu SDSN' berhasil mengaitkan identitas dokumen naskah
    resmi tanpa mengalami chunk myopia ke pasal bea meterai tunggal."""
    if not await _corpus_contains("SDSN"):
        pytest.skip("Korpus live tidak memuat dokumen SDSN; jawaban not-found memang benar.")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/rag/query",
            json={"question": "Apakah itu SDSN?"}
        )
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        answer = data["data"]["answer"]
        # Jawaban harus mencakup nama resmi lengkap naskah perpajakan
        assert "Susunan Dalam Satu Naskah" in answer
        assert "Pajak" in answer or "Perpajakan" in answer
        # Jumlah sumber retrieval harus mencakup overview chunk (minimal 3 sumber)
        assert len(data["data"]["sources"]) >= 3
