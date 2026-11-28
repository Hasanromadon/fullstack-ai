"""Pengelola siklus hidup dan inisialisasi koleksi Qdrant untuk sistem RAG."""

import asyncio
import logging
from typing import Any, List
from langchain_core.documents import Document
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    PayloadSchemaType,
    Distance, VectorParams, TextIndexParams, TokenizerType,
    SparseVectorParams, Modifier, PointVectors
)

from app.core.config import settings
from app.services.rag.sparse import encode_sparse
from app.services.rag.corpus_loader import DEFAULT_CORPUS

logger = logging.getLogger(__name__)


async def upsert_sparse_vectors(
    async_client: AsyncQdrantClient,
    collection_name: str,
    retriever: Any,
    chunks: List[Document]
) -> None:
    """Menambahkan vektor sparse ke chunk yang baru disimpan jika koleksi mendukung sparse."""
    if not settings.HYBRID_SPARSE_ENABLED:
        return
    if not await retriever.has_sparse_config():
        return

    points = []
    for doc in chunks:
        doc_id = getattr(doc, "id", None) or (doc.metadata.get("chunk_id") if doc.metadata else None)
        if not doc_id:
            continue
        sv = encode_sparse(doc.page_content)
        if not sv.indices:
            continue
        points.append(PointVectors(
            id=doc_id,
            vector={settings.SPARSE_VECTOR_NAME: sv}
        ))

    if points:
        try:
            await async_client.update_vectors(
                collection_name=collection_name,
                points=points
            )
        except Exception as e:
            logger.warning(f"Gagal memperbarui sparse vectors pada {collection_name}: {e}")


async def ensure_collection_initialized(
    async_client: AsyncQdrantClient,
    collection_name: str,
    vector_store: Any,
    retriever: Any,
    taxonomy_service: Any,
) -> bool:
    """Inisialisasi koleksi Qdrant dan seeding secara asinkron tanpa memblokir constructor."""
    try:
        exists = await async_client.collection_exists(collection_name)
        if not exists:
            sparse_cfg = None
            if settings.HYBRID_SPARSE_ENABLED:
                sparse_cfg = {
                    settings.SPARSE_VECTOR_NAME: SparseVectorParams(modifier=Modifier.IDF)
                }
            await async_client.create_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(size=settings.EMBEDDING_DIMENSION, distance=Distance.COSINE),
                sparse_vectors_config=sparse_cfg
            )

        try:
            await async_client.create_payload_index(
                collection_name=collection_name,
                field_name="page_content",
                field_schema=TextIndexParams(
                    type="text",
                    tokenizer=TokenizerType.WORD,
                    lowercase=True
                )
            )
        except Exception:
            pass

        for field in ("metadata.tenant_id", "metadata.source", "metadata.section_ref"):
            try:
                await async_client.create_payload_index(
                    collection_name=collection_name, field_name=field, field_schema=PayloadSchemaType.KEYWORD
                )
            except Exception:
                pass

        collection_info = await async_client.get_collection(collection_name)
        if collection_info.points_count == 0:
            await asyncio.to_thread(vector_store.add_documents, DEFAULT_CORPUS)
            await upsert_sparse_vectors(async_client, collection_name, retriever, DEFAULT_CORPUS)
            await asyncio.to_thread(taxonomy_service.extract_and_register_from_documents, DEFAULT_CORPUS)

        return True
    except Exception as e:
        logger.warning(f"Error during RAGService async initialization: {e}")
        return False
