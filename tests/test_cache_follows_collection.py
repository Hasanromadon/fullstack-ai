"""Cache semantik mengikuti koleksi dokumen: mengganti QDRANT_COLLECTION tidak boleh memakai cache koleksi lain (atau cache live)."""
from app.core.config import Settings, settings
from app.services.cache_service import SemanticCacheService


class _NoTaxonomy:
    """Pengganti TaxonomyService agar test tidak menyentuh Redis."""


def test_default_collection_keeps_the_plain_cache_name():
    assert Settings().resolved_cache_collection_name == "semantic_cache"


def test_custom_collection_gets_its_own_cache():
    cfg = Settings(QDRANT_COLLECTION="enterprise_knowledge_demo")
    assert cfg.resolved_cache_collection_name == "semantic_cache_enterprise_knowledge_demo"


def test_cache_name_combines_embedding_version_and_collection():
    cfg = Settings(EMBEDDING_MODEL="bge-m3", EMBEDDING_DIMENSION=1024, QDRANT_COLLECTION="acme_kb")
    assert cfg.resolved_cache_collection_name == "semantic_cache_bge_m3_1024_acme_kb"


def test_unusual_characters_in_the_collection_name_are_sanitised():
    cfg = Settings(QDRANT_COLLECTION="acme kb/2026")
    assert cfg.resolved_cache_collection_name == "semantic_cache_acme_kb_2026"


def test_cache_service_built_the_way_the_api_builds_it_follows_the_override(monkeypatch):
    monkeypatch.setattr(settings, "QDRANT_COLLECTION", "enterprise_knowledge_demo")
    svc = SemanticCacheService(taxonomy_service=_NoTaxonomy())  # sama dengan get_cache_service() di app/api/deps.py
    assert svc.collection_name == "semantic_cache_enterprise_knowledge_demo"
    assert svc.collection_name != "semantic_cache"
