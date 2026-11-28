"""Isolasi tenant lewat API key terikat tenant, endpoint khusus admin, dan rate limit per tenant.

Semua layanan diganti fake lewat dependency_overrides: test ini tidak menyentuh koleksi atau cache live.
"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_rag_service, get_user_profile_memory_service
from app.core.config import settings
from app.main import app
from app.schemas.common import LatencyBreakdown
from app.schemas.rag import IngestResponse, RAGQueryResponse

KEY_A = "tenant-a-key-0123456789"
KEY_B = "tenant-b-key-0123456789"
ADMIN = "admin-key-0123456789abcd"


class FakeRAG:
    def __init__(self):
        self.queries = []
        self.ingests = []
        self.deletes = []

    async def query_rag_graph(self, req):
        self.queries.append(req.tenant_id)
        return (
            RAGQueryResponse(question=req.question, answer="ok", sources=[]),
            LatencyBreakdown(total_ms=1.0),
        )

    async def delete_source(self, source, tenant_id):
        self.deletes.append((source, tenant_id))
        return 3 if source == "ada.pdf" else 0

    async def ingest_documents(self, req):
        self.ingests.append([d.metadata for d in req.documents])
        return IngestResponse(total_ingested=len(req.documents), collection_name="fake")


class FakeProfileMemory:
    def __init__(self):
        self.calls = []

    def get_facts(self, owner):
        self.calls.append(owner)
        return []

    def build_profile_directive(self, owner):
        return ""


@pytest.fixture
def env(monkeypatch):
    fake = FakeRAG()
    mem = FakeProfileMemory()
    monkeypatch.setattr(settings, "API_KEY", ADMIN)
    monkeypatch.setattr(settings, "API_KEYS", {KEY_A: "tenant-a", KEY_B: "tenant-b"})
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_AI_PER_MINUTE", 1000)
    app.dependency_overrides[get_rag_service] = lambda: fake
    app.dependency_overrides[get_user_profile_memory_service] = lambda: mem
    yield fake, mem
    app.dependency_overrides.clear()


def client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_missing_or_wrong_key_is_rejected_on_query(env):
    async with client() as c:
        assert (await c.post("/api/v1/rag/query", json={"question": "halo dunia"})).status_code == 401
        r = await c.post("/api/v1/rag/query", json={"question": "halo dunia"}, headers={"X-API-Key": "salah"})
        assert r.status_code == 401


@pytest.mark.asyncio
async def test_tenant_key_forces_its_tenant_and_blocks_others(env):
    fake, _ = env
    async with client() as c:
        h = {"X-API-Key": KEY_A}
        assert (await c.post("/api/v1/rag/query", json={"question": "halo dunia"}, headers=h)).status_code == 200
        assert fake.queries[-1] == "tenant-a"  # tenant diisi dari kunci, bukan dari klien

        same = await c.post("/api/v1/rag/query", json={"question": "halo dunia", "tenant_id": "tenant-a"}, headers=h)
        assert same.status_code == 200

        other = await c.post("/api/v1/rag/query", json={"question": "halo dunia", "tenant_id": "tenant-b"}, headers=h)
        assert other.status_code == 403
        assert fake.queries == ["tenant-a", "tenant-a"]  # permintaan lintas tenant tidak pernah sampai ke layanan


@pytest.mark.asyncio
async def test_admin_key_may_choose_any_tenant(env):
    fake, _ = env
    async with client() as c:
        r = await c.post("/api/v1/rag/query", json={"question": "halo dunia", "tenant_id": "tenant-b"},
                         headers={"X-API-Key": ADMIN})
        assert r.status_code == 200 and fake.queries == ["tenant-b"]


@pytest.mark.asyncio
async def test_json_ingest_is_forced_to_key_tenant(env):
    fake, _ = env
    body = {"documents": [{"content": "isi dokumen satu", "metadata": {"source": "a.txt"}},
                          {"content": "isi dokumen dua", "metadata": {"source": "b.txt", "tenant_id": "tenant-a"}}]}
    async with client() as c:
        ok = await c.post("/api/v1/rag/ingest", json=body, headers={"X-API-Key": KEY_A})
        assert ok.status_code == 200
        assert all(m["tenant_id"] == "tenant-a" for m in fake.ingests[-1])

        bad = {"documents": [{"content": "isi dokumen tiga", "metadata": {"source": "c.txt", "tenant_id": "tenant-b"}}]}
        assert (await c.post("/api/v1/rag/ingest", json=bad, headers={"X-API-Key": KEY_A})).status_code == 403
        assert len(fake.ingests) == 1


@pytest.mark.asyncio
async def test_cross_tenant_endpoints_are_admin_only(env):
    async with client() as c:
        h = {"X-API-Key": KEY_A}
        assert (await c.get("/api/v1/rag/metrics", headers=h)).status_code == 403
        assert (await c.post("/api/v1/rag/taxonomy/cluster", json={"words": ["a", "b"]}, headers=h)).status_code == 403
        assert (await c.post("/api/v1/rag/eval/benchmark", headers=h)).status_code == 403
        assert (await c.get("/api/v1/feedback/stats", headers=h)).status_code == 403
        assert (await c.post("/api/v1/ai/agent", json={"question": "halo dunia"}, headers=h)).status_code == 403


@pytest.mark.asyncio
async def test_profile_memory_is_namespaced_per_tenant(env):
    _, mem = env
    async with client() as c:
        await c.get("/api/v1/memory/profile/budi", headers={"X-API-Key": KEY_A})
        await c.get("/api/v1/memory/profile/budi", headers={"X-API-Key": KEY_B})
        await c.get("/api/v1/memory/profile/budi", headers={"X-API-Key": ADMIN})
    assert mem.calls[:2] == ["tenant-a:budi", "tenant-b:budi"]  # user_id sama, profil berbeda
    assert mem.calls[2] == "budi"


@pytest.mark.asyncio
async def test_rate_limit_is_per_tenant_not_shared(env, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_AI_PER_MINUTE", 2)
    key_x, key_y = "tenant-x-key-0123456789", "tenant-y-key-0123456789"  # tenant unik: bucket limiter hidup selama proses
    monkeypatch.setattr(settings, "API_KEYS", {key_x: "tenant-x", key_y: "tenant-y"})
    async with client() as c:
        body = {"question": "halo dunia"}
        a = [(await c.post("/api/v1/rag/query", json=body, headers={"X-API-Key": key_x})).status_code for _ in range(3)]
        b = (await c.post("/api/v1/rag/query", json=body, headers={"X-API-Key": key_y})).status_code
        assert a == [200, 200, 429]
        assert b == 200  # tenant lain tidak ikut terkena batas


@pytest.mark.asyncio
async def test_random_key_header_cannot_evade_ip_limit(env, monkeypatch):
    monkeypatch.setattr(settings, "API_KEYS", {})
    monkeypatch.setattr(settings, "API_KEY", None)
    monkeypatch.setattr(settings, "RATE_LIMIT_AI_PER_MINUTE", 2)
    async with client() as c:
        codes = [(await c.post("/api/v1/rag/query", json={"question": "halo dunia"},
                               headers={"X-API-Key": f"acak-{i}", "X-Forwarded-For": f"9.9.9.{i}"})).status_code
                 for i in range(4)]
    assert codes.count(429) >= 1  # header acak/XFF palsu tidak membuat bucket baru


@pytest.mark.asyncio
async def test_open_mode_keeps_working_without_keys(monkeypatch):
    fake = FakeRAG()
    monkeypatch.setattr(settings, "API_KEY", None)
    monkeypatch.setattr(settings, "API_KEYS", {})
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)
    app.dependency_overrides[get_rag_service] = lambda: fake
    try:
        async with client() as c:
            r = await c.post("/api/v1/rag/query", json={"question": "halo dunia", "tenant_id": "x"})
            assert r.status_code == 200 and fake.queries == ["x"]
    finally:
        app.dependency_overrides.clear()


def test_api_keys_config_is_validated():
    from pydantic import ValidationError
    from app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(API_KEYS={"pendek": "tenant-a"})
    with pytest.raises(ValidationError):
        Settings(API_KEYS={"kunci-cukup-panjang-123": "tenant salah!"})


@pytest.mark.asyncio
async def test_delete_document_is_bound_to_key_tenant_and_404_when_missing(env):
    fake, _ = env
    async with client() as c:
        ok = await c.delete("/api/v1/rag/documents", params={"source": "ada.pdf"}, headers={"X-API-Key": KEY_A})
        assert ok.status_code == 200 and fake.deletes[-1] == ("ada.pdf", "tenant-a")
        assert ok.json()["data"]["chunks_deleted"] == 3

        cross = await c.delete("/api/v1/rag/documents", params={"source": "ada.pdf", "tenant_id": "tenant-b"}, headers={"X-API-Key": KEY_A})
        assert cross.status_code == 403 and len(fake.deletes) == 1

        missing = await c.delete("/api/v1/rag/documents", params={"source": "nihil.pdf"}, headers={"X-API-Key": KEY_A})
        assert missing.status_code == 404

        assert (await c.delete("/api/v1/rag/documents", params={"source": "ada.pdf"})).status_code == 401
