import sys
import argparse
import asyncio
import logging
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from langchain_ollama import OllamaEmbeddings
from langchain_qdrant import QdrantVectorStore
from qdrant_client import AsyncQdrantClient, QdrantClient
from qdrant_client.models import Distance, VectorParams, TextIndexParams, TokenizerType

from app.core.config import settings
from app.services.rag.orchestrator import load_default_corpus

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


async def reingest_collection(
    embedding_model: str,
    dimension: int,
    target_collection: str,
    dry_run: bool = False
):
    logger.info("=" * 65)
    logger.info("🚀 RE-INGESTION KOLEKSI RAG DENGAN EMBEDDING MULTILINGUAL BERVERSI")
    logger.info("=" * 65)
    logger.info(f"Model Embedding   : {embedding_model}")
    logger.info(f"Dimensi Vektor    : {dimension}")
    logger.info(f"Target Koleksi    : {target_collection}")
    logger.info(f"Koleksi Legacy    : {settings.QDRANT_COLLECTION} (TETAP AMAN / TIDAK DISENTUH)")

    if dry_run:
        logger.info("Dry-run aktif. Tidak ada perubahan yang dilakukan.")
        return

    async_client = AsyncQdrantClient(url=settings.QDRANT_URL)
    sync_client = QdrantClient(url=settings.QDRANT_URL)

    exists = await async_client.collection_exists(target_collection)
    if not exists:
        logger.info(f"Membuat koleksi baru: {target_collection} (size={dimension}, distance=COSINE)...")
        await async_client.create_collection(
            collection_name=target_collection,
            vectors_config=VectorParams(size=dimension, distance=Distance.COSINE)
        )
        try:
            await async_client.create_payload_index(
                collection_name=target_collection,
                field_name="page_content",
                field_schema=TextIndexParams(
                    type="text",
                    tokenizer=TokenizerType.WORD,
                    lowercase=True
                )
            )
        except Exception as e:
            logger.debug(f"Payload index creation note: {e}")
    else:
        logger.info(f"Koleksi {target_collection} sudah ada.")

    embeddings = OllamaEmbeddings(
        model=embedding_model,
        base_url=settings.OLLAMA_BASE_URL
    )

    vector_store = QdrantVectorStore(
        client=sync_client,
        collection_name=target_collection,
        embedding=embeddings
    )

    corpus = load_default_corpus()
    logger.info(f"Menyiapkan {len(corpus)} dokumen seed untuk di-ingest...")

    await asyncio.to_thread(vector_store.add_documents, corpus)

    col_info = await async_client.get_collection(target_collection)
    logger.info(f"✅ Re-ingestion berhasil! Total points pada '{target_collection}': {col_info.points_count}")


def main():
    parser = argparse.ArgumentParser(description="Re-ingest documents into versioned Qdrant collection")
    parser.add_argument("--model", type=str, default=settings.EMBEDDING_MODEL, help="Embedding model name")
    parser.add_argument("--dimension", type=int, default=settings.EMBEDDING_DIMENSION, help="Embedding dimension")
    parser.add_argument("--collection", type=str, default=None, help="Target collection name (defaults to resolved_collection_name)")
    parser.add_argument("--dry-run", action="store_true", help="Simulate without applying")
    args = parser.parse_args()

    target_col = args.collection
    if not target_col:
        if args.model == "nomic-embed-text" and args.dimension == 768:
            target_col = settings.QDRANT_COLLECTION
        else:
            sanitized = args.model.replace("-", "_").replace(":", "_").replace(".", "_")
            target_col = f"{settings.QDRANT_COLLECTION}_{sanitized}_{args.dimension}"

    asyncio.run(reingest_collection(
        embedding_model=args.model,
        dimension=args.dimension,
        target_collection=target_col,
        dry_run=args.dry_run
    ))


if __name__ == "__main__":
    main()
