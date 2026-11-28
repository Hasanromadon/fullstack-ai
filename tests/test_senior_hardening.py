import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.core.config import settings
from app.services.agent_service import SqliteOrderRepository, SqliteInventoryRepository
from app.services.rag_service import load_default_corpus
from app.services.query_rewriter import ContextualQueryRewriter

@pytest.mark.asyncio
async def test_correlation_id_generated_and_returned():
    """Memastikan setiap HTTP request mendapatkan X-Request-ID unik di response header."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/api/v1/health")
        assert res.status_code == 200
        assert "x-request-id" in res.headers
        assert len(res.headers["x-request-id"]) >= 10

@pytest.mark.asyncio
async def test_correlation_id_preserved_from_upstream():
    """Memastikan X-Request-ID dari upstream reverse proxy (Nginx/Cloudflare) dipertahankan."""
    custom_id = "trace-custom-upstream-999"
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/api/v1/health", headers={"X-Request-ID": custom_id})
        assert res.status_code == 200
        assert res.headers["x-request-id"] == custom_id

@pytest.mark.asyncio
async def test_rate_limiting_enforcement():
    """Memastikan rate limiter menolak request berlebih dengan status 429 dan Retry-After."""
    original_enabled = settings.RATE_LIMIT_ENABLED
    original_limit = settings.RATE_LIMIT_PER_MINUTE
    original_trust = settings.TRUST_PROXY_HEADERS
    try:
        settings.RATE_LIMIT_ENABLED = True
        settings.RATE_LIMIT_PER_MINUTE = 3  # Set limit sangat rendah untuk testing
        # X-Forwarded-For hanya dipercaya bila diaktifkan; tanpa ini semua request uji berbagi satu bucket IP
        # dengan test lain dan hasilnya bergantung urutan test.
        settings.TRUST_PROXY_HEADERS = True
        
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            client_ip_headers = {"X-Forwarded-For": "203.0.113.195"}
            
            # 3 request pertama harus berhasil
            for _ in range(3):
                r = await client.get("/api/v1/feedback/stats", headers=client_ip_headers)
                assert r.status_code == 200

            # Request ke-4 harus ditolak dengan 429
            r_blocked = await client.get("/api/v1/feedback/stats", headers=client_ip_headers)
            assert r_blocked.status_code == 429
            assert "Retry-After" in r_blocked.headers
            data = r_blocked.json()
            assert data["success"] is False
            assert "Rate limit exceeded" in data["message"]
    finally:
        settings.RATE_LIMIT_ENABLED = original_enabled
        settings.RATE_LIMIT_PER_MINUTE = original_limit
        settings.TRUST_PROXY_HEADERS = original_trust

def test_externalized_seeds_corpus_loaded():
    """Memastikan DEFAULT_CORPUS dimuat dari file eksternal data/seeds/company_policies.json."""
    corpus = load_default_corpus()
    assert len(corpus) >= 4
    texts = [doc.page_content for doc in corpus]
    assert any("Kebijakan Cuti Karyawan" in t for t in texts)
    assert any("Fasilitas Asuransi Kesehatan" in t for t in texts)

def test_sqlite_persistent_repositories():
    """Memastikan SQLite Order & Inventory Repository mampu menginisialisasi DB dan query SQL."""
    order_repo = SqliteOrderRepository(db_path=":memory:")
    item = order_repo.find_by_id("ORD-101")
    assert item is not None
    assert item.order_id == "ORD-101"
    assert "JNE" in (item.status or "")

    inv_repo = SqliteInventoryRepository(db_path=":memory:")
    inv = inv_repo.find_by_sku("LAPTOP-M5")
    assert inv is not None
    assert inv.sku == "LAPTOP-M5"
    assert inv.stock == 14

@pytest.mark.asyncio
async def test_query_rewriter_lazy_initialization():
    """Memastikan ContextualQueryRewriter tidak menginisialisasi ChatOllama jika histori percakapan < 2."""
    rewriter = ContextualQueryRewriter()
    assert rewriter._llm is None
    assert rewriter._chain is None

    # Panggil dengan histori kosong (turn pertama)
    res = await rewriter.rewrite_if_needed("Apa itu PPh 21?", history=[])
    assert res == "Apa itu PPh 21?"
    
    # LLM dan Chain harus tetap None (Zero allocation overhead)
    assert rewriter._llm is None
    assert rewriter._chain is None
