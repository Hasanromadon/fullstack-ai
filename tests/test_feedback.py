import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app

@pytest.mark.asyncio
async def test_submit_feedback_thumbs_up():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/feedback",
            json={
                "query": "Berapa jatah cuti karyawan?",
                "response": "12 hari kerja per tahun.",
                "rating": "thumbs_up",
                "session_id": "test-sess-1",
                "latency_ms": 32.5,
                "tags": ["RAG", "TEST"]
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["data"]["rating"] == "thumbs_up"
        assert data["data"]["id"] is not None

@pytest.mark.asyncio
async def test_submit_feedback_thumbs_down_with_comment():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/feedback",
            json={
                "query": "Cek stok barang XYZ",
                "response": "Barang tidak ditemukan.",
                "rating": "thumbs_down",
                "comment": "Seharusnya ada di gudang Bandung.",
                "session_id": "test-sess-2",
                "tags": ["AGENT", "TEST"]
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["data"]["rating"] == "thumbs_down"
        assert "Bandung" in data["data"]["comment"]

@pytest.mark.asyncio
async def test_feedback_stats_and_recent():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Get stats
        stats_res = await client.get("/api/v1/feedback/stats")
        assert stats_res.status_code == 200
        stats = stats_res.json()["data"]
        assert stats["total_feedback"] >= 2
        assert stats["thumbs_up"] >= 1
        assert stats["thumbs_down"] >= 1
        assert 0.0 <= stats["satisfaction_rate_percent"] <= 100.0

        # Get recent
        recent_res = await client.get("/api/v1/feedback/recent?limit=10")
        assert recent_res.status_code == 200
        records = recent_res.json()["data"]
        assert len(records) >= 2
