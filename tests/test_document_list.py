"""Daftar dokumen terindeks: dikelompokkan per sumber dan tenant; kunci terikat tenant hanya melihat miliknya."""
import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_rag_service
from app.core.config import settings
from app.main import app
from app.schemas.rag import DocumentItem, IngestRequest

ADMIN = "admin-key-0123456789abcd"
KEY_A = "tenant-a-key-0123456789"


def _ingest(rag, source, tenant, pages=1):
    docs = [
        DocumentItem(
            content=f"Isi halaman {p} dokumen {source}. Ketentuan perjalanan dinas dan klaim biaya diatur di sini.",
            metadata={"source": source, "tenant_id": tenant, "page": p, "file_type": "pdf"},
        )
        for p in range(1, pages + 1)
    ]
    return rag.ingest_documents(IngestRequest(documents=docs))


@pytest.mark.asyncio
async def test_list_groups_by_source_and_scopes_to_tenant(temp_rag_service):
    rag = temp_rag_service
    await _ingest(rag, "kebijakan.pdf", "a", pages=2)
    await _ingest(rag, "kontrak.pdf", "a")
    await _ingest(rag, "rahasia-b.pdf", "b")

    only_a = await rag.list_documents("a")
    assert {d["source"] for d in only_a} == {"kebijakan.pdf", "kontrak.pdf"}  # b tidak bocor, penampung kosong tersaring
    kebijakan = next(d for d in only_a if d["source"] == "kebijakan.pdf")
    assert kebijakan["tenant_id"] == "a" and kebijakan["pages"] == 2 and kebijakan["chunks"] >= 2
    assert kebijakan["file_type"] == "pdf"

    everything = await rag.list_documents(None, all_tenants=True)
    assert {(d["source"], d["tenant_id"]) for d in everything} == {
        ("kebijakan.pdf", "a"), ("kontrak.pdf", "a"), ("rahasia-b.pdf", "b"),
    }


@pytest.mark.asyncio
async def test_list_is_empty_after_delete(temp_rag_service):
    rag = temp_rag_service
    await _ingest(rag, "sementara.pdf", "a")
    assert await rag.delete_source("sementara.pdf", "a") > 0
    assert await rag.list_documents("a") == []


class FakeRAG:
    def __init__(self):
        self.calls = []

    async def list_documents(self, tenant_id, all_tenants=False):
        self.calls.append((tenant_id, all_tenants))
        return [{"source": "x.pdf", "tenant_id": tenant_id, "chunks": 4, "pages": 2, "file_type": "pdf"}]


@pytest.fixture
def env(monkeypatch):
    fake = FakeRAG()
    monkeypatch.setattr(settings, "API_KEY", ADMIN)
    monkeypatch.setattr(settings, "API_KEYS", {KEY_A: "tenant-a"})
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)
    app.dependency_overrides[get_rag_service] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


def client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_endpoint_forces_tenant_for_bound_keys(env):
    async with client() as c:
        r = await c.get("/api/v1/rag/documents", headers={"X-API-Key": KEY_A})
        assert r.status_code == 200 and env.calls == [("tenant-a", False)]
        assert r.json()["data"]["documents"][0]["source"] == "x.pdf"

        other = await c.get("/api/v1/rag/documents", params={"tenant_id": "tenant-b"}, headers={"X-API-Key": KEY_A})
        assert other.status_code == 403 and len(env.calls) == 1  # tidak sampai ke layanan


@pytest.mark.asyncio
async def test_endpoint_admin_lists_all_or_one_tenant(env):
    async with client() as c:
        h = {"X-API-Key": ADMIN}
        assert (await c.get("/api/v1/rag/documents", headers=h)).status_code == 200
        assert (await c.get("/api/v1/rag/documents", params={"tenant_id": "tenant-b"}, headers=h)).status_code == 200
        assert env.calls == [(None, True), ("tenant-b", False)]


@pytest.mark.asyncio
async def test_endpoint_requires_a_key(env):
    async with client() as c:
        assert (await c.get("/api/v1/rag/documents")).status_code == 401
