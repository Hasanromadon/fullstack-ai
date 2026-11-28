"""Versi skema indeks: field turunan, penilaian, dan pengisian ulang payload pada koleksi Qdrant sementara."""
import uuid

import pytest
import pytest_asyncio
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from app.core.config import settings
from app.services.rag.index_migration import backfill_collection
from app.services.rag.index_schema import INDEX_SCHEMA_VERSION, assess, derive_fields, schema_of


def test_derive_fields_adds_section_ref_only_for_pasal_headings():
    assert derive_fields({"heading_path": "Bab I > Pasal 14A"}) == {"index_schema": INDEX_SCHEMA_VERSION, "section_ref": "pasal 14a"}
    assert derive_fields({"heading_path": "Bab I - Umum"}) == {"index_schema": INDEX_SCHEMA_VERSION}
    assert derive_fields({}) == {"index_schema": INDEX_SCHEMA_VERSION}


def test_schema_of_treats_missing_marker_as_v1():
    assert schema_of({}) == 1 and schema_of(None) == 1 and schema_of({"index_schema": "x"}) == 1
    assert schema_of({"index_schema": INDEX_SCHEMA_VERSION}) == INDEX_SCHEMA_VERSION


def test_assess_counts_outdated_chunks():
    r = assess([{"index_schema": INDEX_SCHEMA_VERSION}, {}, {"heading_path": "x"}])
    assert (r.total, r.current, r.outdated) == (3, 1, 2) and r.outdated_ratio == pytest.approx(2 / 3)
    assert assess([]).outdated_ratio == 0.0


@pytest_asyncio.fixture
async def col():
    client = AsyncQdrantClient(url=settings.QDRANT_URL)
    name = f"ab_idx_{uuid.uuid4().hex[:8]}"
    await client.create_collection(collection_name=name, vectors_config=VectorParams(size=4, distance=Distance.COSINE))
    yield client, name
    try:
        await client.delete_collection(name)
    finally:
        await client.close()


async def _payloads(client, name):
    pts, _ = await client.scroll(name, limit=100, with_payload=True)
    return {p.payload["page_content"]: p.payload["metadata"] for p in pts}


@pytest.mark.asyncio
async def test_backfill_dry_run_counts_without_writing(col):
    client, name = col
    await client.upsert(name, points=[
        PointStruct(id=str(uuid.uuid4()), vector=[1, 0, 0, 0], payload={"page_content": "a", "metadata": {"heading_path": "Bab I > Pasal 1", "source": "k.pdf"}}),
        PointStruct(id=str(uuid.uuid4()), vector=[0, 1, 0, 0], payload={"page_content": "b", "metadata": {"source": "k.pdf"}}),
    ])
    r = await backfill_collection(client, name, apply=False)
    assert (r.scanned, r.outdated, r.updated) == (2, 2, 0)
    assert "section_ref" not in (await _payloads(client, name))["a"]


@pytest.mark.asyncio
async def test_backfill_apply_fills_fields_keeps_others_and_is_idempotent(col):
    client, name = col
    await client.upsert(name, points=[
        PointStruct(id=str(uuid.uuid4()), vector=[1, 0, 0, 0], payload={"page_content": "a", "metadata": {"heading_path": "Bab I > Pasal 1", "source": "k.pdf", "page": 3}}),
        PointStruct(id=str(uuid.uuid4()), vector=[0, 1, 0, 0], payload={"page_content": "b", "metadata": {"source": "k.pdf"}}),
        PointStruct(id=str(uuid.uuid4()), vector=[0, 0, 1, 0], payload={"page_content": "c", "metadata": {"index_schema": INDEX_SCHEMA_VERSION, "source": "k.pdf"}}),
    ])
    r = await backfill_collection(client, name, apply=True)
    assert (r.scanned, r.outdated, r.updated) == (3, 2, 2)
    meta = await _payloads(client, name)
    assert meta["a"]["section_ref"] == "pasal 1" and meta["a"]["index_schema"] == INDEX_SCHEMA_VERSION
    assert meta["a"]["source"] == "k.pdf" and meta["a"]["page"] == 3 and meta["a"]["heading_path"] == "Bab I > Pasal 1"  # tidak ditimpa
    assert "section_ref" not in meta["b"] and meta["b"]["index_schema"] == INDEX_SCHEMA_VERSION
    again = await backfill_collection(client, name, apply=True)
    assert (again.outdated, again.updated) == (0, 0)


def test_backfill_script_refuses_to_write_live_collection_without_flag():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("backfill_index", Path(__file__).resolve().parent.parent / "scripts" / "backfill_index.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.is_live(settings.QDRANT_COLLECTION) and mod.is_live(settings.QDRANT_CACHE_COLLECTION)
    assert not mod.is_live("ab_idx_temp")
