"""Health melaporkan worker ingest tanpa mengubah status layanan: kueri tetap berjalan walau worker mati."""
import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_ollama_service, get_rag_service
from app.api.v1.endpoints import health
from app.main import app


class _Ollama:
    async def is_healthy(self):
        return True


class _Qdrant:
    async def get_collections(self):
        return []


class _Rag:
    async_client = _Qdrant()


@pytest.fixture
def client_factory(monkeypatch):
    app.dependency_overrides[get_ollama_service] = lambda: _Ollama()
    app.dependency_overrides[get_rag_service] = lambda: _Rag()
    monkeypatch.setattr(health, "_redis_reachable", lambda: True)
    yield lambda: AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_health_reports_a_running_worker(client_factory, monkeypatch):
    monkeypatch.setattr(health, "_worker_alive", lambda: True)
    async with client_factory() as c:
        r = await c.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["data"]["worker_connected"] is True


@pytest.mark.asyncio
async def test_a_dead_worker_is_reported_but_does_not_degrade_the_service(client_factory, monkeypatch):
    monkeypatch.setattr(health, "_worker_alive", lambda: False)
    async with client_factory() as c:
        r = await c.get("/api/v1/health")
    body = r.json()["data"]
    assert r.status_code == 200  # container healthcheck tidak boleh gagal hanya karena worker mati
    assert body["status"] == "healthy" and body["worker_connected"] is False


def test_worker_alive_is_false_when_redis_is_unreachable(monkeypatch):
    monkeypatch.setattr(health.settings, "REDIS_URL", "redis://127.0.0.1:1/0")
    assert health._worker_alive() is False
