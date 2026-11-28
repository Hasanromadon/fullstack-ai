"""Pengisian ulang field turunan pada koleksi yang sudah ada (hanya payload; tanpa embedding ulang)."""
import logging
from dataclasses import dataclass
from typing import Any, Dict, List

from qdrant_client import AsyncQdrantClient
from qdrant_client.models import PayloadSchemaType, SetPayload, SetPayloadOperation

from app.services.rag.index_schema import INDEX_SCHEMA_VERSION, derive_fields, schema_of

logger = logging.getLogger(__name__)


@dataclass
class BackfillResult:
    scanned: int = 0
    outdated: int = 0
    updated: int = 0


async def backfill_collection(
    client: AsyncQdrantClient, collection: str, apply: bool = False, scroll_batch: int = 500, write_batch: int = 200
) -> BackfillResult:
    """Isi `section_ref` dan `index_schema` pada potongan bersekema lama. Tanpa `apply` hanya menghitung (baca saja).

    Idempoten: potongan yang sudah bersekema terkini dilewati. Field lain di `metadata` tidak disentuh
    (set_payload dengan key="metadata" menggabungkan, tidak menimpa).
    """
    result = BackfillResult()
    pending: List[Any] = []

    async def flush() -> None:
        if pending:
            await client.batch_update_points(collection_name=collection, update_operations=list(pending))
            result.updated += len(pending)
            pending.clear()

    offset = None
    while True:
        points, offset = await client.scroll(collection, limit=scroll_batch, offset=offset, with_payload=["metadata"], with_vectors=False)
        for p in points:
            result.scanned += 1
            meta: Dict[str, Any] = (p.payload or {}).get("metadata") or {}
            if schema_of(meta) >= INDEX_SCHEMA_VERSION:
                continue
            result.outdated += 1
            if apply:
                pending.append(SetPayloadOperation(set_payload=SetPayload(payload=derive_fields(meta), points=[p.id], key="metadata")))
                if len(pending) >= write_batch:
                    await flush()
        if offset is None:
            break
    if apply:
        await flush()
        try:
            await client.create_payload_index(collection_name=collection, field_name="metadata.section_ref", field_schema=PayloadSchemaType.KEYWORD)
        except Exception as exc:  # indeks sudah ada atau server menolak: bukan kegagalan pengisian
            logger.debug(f"payload index metadata.section_ref: {exc}")
    return result
