import pytest
from app.core.config import Settings, settings
from flashrank import Ranker, RerankRequest


def test_multilingual_config_defaults_and_versioning():
    # 1. Default configuration checks (backwards compatibility)
    cfg_default = Settings(
        EMBEDDING_MODEL="nomic-embed-text",
        EMBEDDING_DIMENSION=768,
        FLASHRANK_MODEL="ms-marco-TinyBERT-L-2-v2"
    )
    assert cfg_default.resolved_collection_name == cfg_default.QDRANT_COLLECTION
    assert cfg_default.resolved_cache_collection_name == cfg_default.QDRANT_CACHE_COLLECTION

    # 2. Multilingual configuration checks (versioned collection)
    cfg_multi = Settings(
        EMBEDDING_MODEL="bge-m3",
        EMBEDDING_DIMENSION=1024,
        FLASHRANK_MODEL="ms-marco-MultiBERT-L-12"
    )
    assert cfg_multi.resolved_collection_name == f"{cfg_multi.QDRANT_COLLECTION}_bge_m3_1024"
    assert cfg_multi.resolved_cache_collection_name == f"{cfg_multi.QDRANT_CACHE_COLLECTION}_bge_m3_1024"


def test_flashrank_multibert_reranking():
    ranker = Ranker(model_name="ms-marco-MultiBERT-L-12", cache_dir=settings.FLASHRANK_CACHE_DIR)
    query = "Berapa jatah klaim kacamata?"
    passages = [
        {"id": 1, "text": "Karyawan berhak klaim kacamata dan rawat jalan hingga Rp 5.000.000 per tahun."},
        {"id": 2, "text": "Jam kerja operasional kantor adalah Senin sampai Jumat pukul 09.00-18.00 WIB."}
    ]
    results = ranker.rerank(RerankRequest(query=query, passages=passages))
    assert len(results) == 2
    # Document 1 (kacamata) must be ranked #1
    assert results[0]["id"] == 1
    assert float(results[0]["score"]) > float(results[1]["score"])


def test_reingest_script_cli_and_dryrun():
    import subprocess
    import sys
    result = subprocess.run(
        [sys.executable, "scripts/reingest_collection.py", "--model", "bge-m3", "--dimension", "1024", "--dry-run"],
        capture_output=True,
        text=True
    )
    assert result.returncode == 0
    assert "Dry-run aktif" in result.stdout or "Dry-run aktif" in result.stderr
