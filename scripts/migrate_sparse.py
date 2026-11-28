"""
Enterprise Migration Tool: Salin koleksi dense Qdrant ke koleksi baru yang mendukung Dense + Sparse (RRF).

Usage:
    python scripts/migrate_sparse.py --source enterprise_knowledge --target enterprise_knowledge_sparse
"""

import sys
import argparse
import logging
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, VectorParams, SparseVectorParams, Modifier,
    PointStruct, SparseVector
)
from app.core.config import settings
from app.services.rag.sparse import encode_sparse

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def migrate(source: str, target: str, qdrant_url: str = settings.QDRANT_URL, dry_run: bool = False) -> None:
    logger.info("=" * 65)
    logger.info("🚀 MIGRASI NATIVE QDRANT HYBRID SPARSE VECTOR")
    logger.info("=" * 65)
    logger.info(f"Source Collection : {source}")
    logger.info(f"Target Collection : {target}")
    logger.info(f"Qdrant URL        : {qdrant_url}")
    logger.info(f"Sparse Field Name : {settings.SPARSE_VECTOR_NAME}")

    if dry_run:
        logger.info("Dry-run aktif. Tidak ada perubahan dilakukan.")
        return

    client = QdrantClient(url=qdrant_url)

    if not client.collection_exists(source):
        logger.error(f"Koleksi sumber '{source}' tidak ditemukan!")
        sys.exit(1)

    src_info = client.get_collection(source)
    # Handle vectors configuration (single dense vector or dict)
    vec_params = src_info.config.params.vectors
    if isinstance(vec_params, dict):
        first_key = list(vec_params.keys())[0]
        dense_size = vec_params[first_key].size
        dense_distance = vec_params[first_key].distance
    else:
        dense_size = vec_params.size
        dense_distance = vec_params.distance

    # Create target collection idempotently
    if not client.collection_exists(target):
        logger.info(f"Membuat koleksi target '{target}' dengan dense ({dense_size}-d) + sparse config...")
        client.create_collection(
            collection_name=target,
            vectors_config=VectorParams(size=dense_size, distance=dense_distance),
            sparse_vectors_config={
                settings.SPARSE_VECTOR_NAME: SparseVectorParams(modifier=Modifier.IDF)
            }
        )
    else:
        logger.info(f"Koleksi target '{target}' sudah ada. Memvalidasi sparse config...")
        tgt_info = client.get_collection(target)
        svp = getattr(tgt_info.config.params, "sparse_vectors", None)
        if not svp or settings.SPARSE_VECTOR_NAME not in svp:
            logger.error(f"Target collection '{target}' ada tetapi tidak memiliki sparse config '{settings.SPARSE_VECTOR_NAME}'.")
            sys.exit(1)

    offset = None
    total_copied = 0

    while True:
        records, next_offset = client.scroll(
            collection_name=source,
            offset=offset,
            limit=100,
            with_vectors=True,
            with_payload=True
        )
        if not records:
            break

        points_to_upsert = []
        for rec in records:
            payload = rec.payload or {}
            text = payload.get("page_content") or payload.get("content", "")

            # Dense vector: handle named or unnamed
            if isinstance(rec.vector, dict):
                dense_vec = rec.vector.get("") or rec.vector.get(list(rec.vector.keys())[0])
            else:
                dense_vec = rec.vector

            sparse_vec: SparseVector = encode_sparse(text) if text else SparseVector(indices=[], values=[])

            vector_dict = {"": dense_vec, settings.SPARSE_VECTOR_NAME: sparse_vec}

            points_to_upsert.append(PointStruct(
                id=rec.id,
                vector=vector_dict,
                payload=payload
            ))

        if points_to_upsert:
            client.upsert(collection_name=target, points=points_to_upsert)
            total_copied += len(points_to_upsert)

        if next_offset is None:
            break
        offset = next_offset

    src_count = client.count(source).count
    tgt_count = client.count(target).count
    logger.info(f"✅ Migrasi Selesai! Poin tersalin: {total_copied} | Sumber: {src_count} | Target: {tgt_count}")


def main():
    parser = argparse.ArgumentParser(description="Migrate dense collection to hybrid sparse+dense")
    parser.add_argument("--source", required=True, help="Source collection name")
    parser.add_argument("--target", required=True, help="Target collection name")
    parser.add_argument("--qdrant-url", default=settings.QDRANT_URL, help="Qdrant URL")
    parser.add_argument("--dry-run", action="store_true", help="Dry run mode")
    args = parser.parse_args()

    migrate(args.source, args.target, args.qdrant_url, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
