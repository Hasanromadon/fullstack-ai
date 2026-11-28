import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app

@pytest.mark.asyncio
async def test_ui_root_endpoint():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/")
        assert response.status_code == 200
        assert "Enterprise AI Gateway" in response.text

@pytest.mark.asyncio
async def test_extract_validation_failure_on_short_text():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Teks kurang dari 10 karakter harus ditolak Pydantic dengan status 422
        response = await client.post("/api/v1/ai/extract", json={"text": "pendek"})
        assert response.status_code == 422
