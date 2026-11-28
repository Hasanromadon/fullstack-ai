import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.core.config import settings

@pytest.mark.asyncio
async def test_health_check_dual_probe():
    """Memastikan /health memvalidasi konektivitas Ollama DAN Qdrant."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/api/v1/health")
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert data["data"]["ollama_connected"] is True
        assert data["data"]["qdrant_connected"] is True
        assert data["data"]["redis_connected"] is True
        assert data["data"]["status"] == "healthy"

@pytest.mark.asyncio
async def test_rag_hallucination_confidence_guard():
    """Memastikan pertanyaan di luar konteks ditolak oleh Confidence Gate tanpa memanggil LLM (llm_ms = 0)."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Pertanyaan tentang resep masakan yang sama sekali tidak ada di SOP kantor
        res = await client.post(
            "/api/v1/rag/query",
            json={"question": "Bagaimana cara dan takaran bumbu membuat opor ayam kampung gurih?"}
        )
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        # Harus mengembalikan penolakan faktual
        assert "Informasi tidak ditemukan dalam dokumen resmi perusahaan" in data["data"]["answer"]
        # LLM tidak boleh dipanggil membabi-buta
        assert data["latency"]["llm_ms"] == 0.0

@pytest.mark.asyncio
async def test_api_key_auth_protection_on_ingest(fake_rag_override):
    """Memastikan endpoint /ingest menolak request jika API Key salah saat diproteksi."""
    original_api_key = settings.API_KEY
    try:
        # Aktifkan proteksi API Key untuk pengujian
        settings.API_KEY = "super-secret-enterprise-key"

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Request tanpa header API Key -> Harus 401
            res_no_key = await client.post(
                "/api/v1/rag/ingest",
                json={"documents": [{"content": "Test SOP", "metadata": {"source": "test.txt"}}]}
            )
            assert res_no_key.status_code == 401
            assert "Akses Ditolak" in res_no_key.json()["detail"]

            # 2. Request dengan API Key yang salah -> Harus 401
            res_wrong_key = await client.post(
                "/api/v1/rag/ingest",
                headers={"X-API-Key": "wrong-key"},
                json={"documents": [{"content": "Test SOP", "metadata": {"source": "test.txt"}}]}
            )
            assert res_wrong_key.status_code == 401

            # 3. Request dengan API Key yang benar -> Harus 200 OK
            res_valid_key = await client.post(
                "/api/v1/rag/ingest",
                headers={"X-API-Key": "super-secret-enterprise-key"},
                json={"documents": [{"content": "Test SOP Resmi", "metadata": {"source": "test.txt"}}]}
            )
            assert res_valid_key.status_code == 200
            assert res_valid_key.json()["success"] is True
    finally:
        # Kembalikan pengaturan semula
        settings.API_KEY = original_api_key

@pytest.mark.asyncio
async def test_redis_session_persistence():
    """Memastikan SessionMemoryService menyimpan data ke Redis dengan TTL."""
    from app.services.memory_service import SessionMemoryService, RedisSessionStore
    import redis

    mem = SessionMemoryService()
    assert isinstance(mem.store, RedisSessionStore)

    session_id = mem.get_or_create_session()
    mem.add_interaction(session_id, "User Question", "AI Response")

    # Ambil langsung dari redis client untuk verifikasi integritas data
    r = redis.Redis.from_url(settings.REDIS_URL)
    key = f"session:{session_id}"
    assert r.exists(key) == 1
    ttl = r.ttl(key)
    assert 0 < ttl <= 86400  # TTL 24 jam
    
    history = mem.get_history_messages(session_id)
    assert len(history) == 2
    assert history[0].content == "User Question"
    assert history[1].content == "AI Response"

def test_semantic_cache_divergence_protection():
    """Memastikan pertanyaan dengan polaritas bertolak belakang (tetap vs kontrak) memicu divergensi."""
    from app.services.cache_service import check_semantic_divergence

    q1 = "Apakah karyawan tetap berhak mendapat asuransi kacamata?"
    q2 = "Apakah karyawan kontrak berhak mendapat asuransi kacamata?"
    assert check_semantic_divergence(q1, q2) is True

    q3 = "Apakah saya boleh wfh di hari jumat?"
    q4 = "Apakah saya dilarang wfh di hari jumat?"
    assert check_semantic_divergence(q3, q4) is True

    # Pertanyaan dengan maksud yang searah
    q5 = "Berapa jatah cuti tahunan karyawan baru?"
    q6 = "Berapa hari hak libur tahunan staf baru?"
    assert check_semantic_divergence(q5, q6) is False

def test_content_keyword_stopword_extraction():
    """Memastikan stopwords Indonesia 758 kata dibuang dan kata kunci penting (cuti tahunan) terjaga."""
    from libs.enterprise_guardrails.nlp.stopwords import extract_keywords, TALA_INDONESIAN_STOPWORDS

    assert len(TALA_INDONESIAN_STOPWORDS) >= 750

    # Uji kata tugas kompleks (manakala, hendak, ataupun)
    complex_query = "Apakah ada tunjangan manakala karyawan hendak mengambil cuti tahunan ataupun sakit?"
    extracted = extract_keywords(complex_query)
    assert "manakala" not in extracted
    assert "hendak" not in extracted
    assert "ataupun" not in extracted
    assert "cuti" in extracted
    assert "tahunan" in extracted

def test_nik_false_positive_tracking_filter():
    """Memastikan nomor resi pengiriman 16-digit tidak sengaja disensor sebagai NIK KTP."""
    from libs.enterprise_guardrails.core import EnterpriseGuardrails

    guardrails = EnterpriseGuardrails()

    # Nomor resi pengiriman 16-digit
    text_resi = "Tolong cek status pengiriman resi 3201011508990001 kurir JNE"
    res_resi = guardrails.inspect(text_resi)
    assert "resi 3201011508990001" in res_resi.sanitized_text

    # NIK KTP asli tanpa konteks resi -> wajib dimaskir
    text_nik = "Ini nomor KTP saya 3201011508990001 harap dicatat"
    res_nik = guardrails.inspect(text_nik)
    assert "[REDACTED_NIK]" in res_nik.sanitized_text

def test_semantic_cache_core_entity_retention():
    """Memastikan query yang kehilangan subjek/entitas kunci (misal menghilangkan kata 'WFH')
    tidak salah sasaran menghasilkan false-positive Cache HIT.
    """
    from app.services.cache_service import check_core_entity_retention

    q_cached = "Berapa hari saya boleh WFH dalam seminggu dan bagaimana aturannya?"

    # Kasus 1: User menghilangkan kata "WFH" sama sekali (ambigu, bisa berarti cuti, masuk kantor, dll)
    q_drop = "Berapa hari saya boleh seminggu dan bagaimana aturannya?"
    assert check_core_entity_retention(q_drop, q_cached) is False

    # Kasus 2: User menggunakan sinonim dari klaster entitas yang sama ("kerja remote")
    q_synonym = "Berapa hari saya boleh kerja remote dalam seminggu dan bagaimana aturannya?"
    assert check_core_entity_retention(q_synonym, q_cached) is True

    # Kasus 3: Cuti tahunan vs kehilangan kata cuti
    q_cuti = "Berapa hari jatah cuti tahunan karyawan baru?"
    q_cuti_drop = "Berapa hari jatah tahunan karyawan baru?"
    assert check_core_entity_retention(q_cuti_drop, q_cuti) is False

    # Kasus 4: Cuti vs sinonim libur
    q_cuti_synonym = "Berapa hari jatah libur tahunan karyawan baru?"
    assert check_core_entity_retention(q_cuti_synonym, q_cuti) is True

def test_dynamic_taxonomy_redis_and_runtime_addition():
    """Memastikan TaxonomyService mampu menambah klaster baru di runtime ke Redis tanpa hardcode."""
    from app.services.taxonomy_service import TaxonomyService

    tax = TaxonomyService()
    # Tambah klaster baru dinamis (misal istilah legal/compliance baru)
    success = tax.add_cluster(["pesangon", "severance", "kompensasi_phk"])
    assert success is True

    # Verifikasi relasi sinonim
    syns = tax.get_synonyms("pesangon")
    assert "severance" in syns
    assert "kompensasi_phk" in syns

    # Uji containment kueri dengan klaster dinamis ini
    q_old = "Berapa nominal pesangon yang saya peroleh jika mengundurkan diri?"
    q_new_syn = "Berapa nominal severance yang saya peroleh jika mengundurkan diri?"
    q_new_drop = "Berapa nominal yang saya peroleh jika mengundurkan diri?"

    is_valid_syn, ratio_syn, _ = tax.check_entity_containment(q_new_syn, q_old)
    assert is_valid_syn is True

    is_valid_drop, ratio_drop, missing = tax.check_entity_containment(q_new_drop, q_old)
    assert is_valid_drop is False
    assert "pesangon" in missing

@pytest.mark.asyncio
async def test_auto_taxonomy_extraction_during_ingestion():
    """Memastikan ekstraksi otomatis akronim dan bab dokumen saat ingestion berjalan normal."""
    from app.services.taxonomy_service import TaxonomyService
    from langchain_core.documents import Document

    tax = TaxonomyService()
    sample_doc = Document(
        page_content="Kebijakan Perjalanan Dinas Luar Kota (PDLK): Karyawan berhak atas uang saku harian.",
        metadata={"source": "SOP_Perjalanan.pdf", "bab": "Transportasi & Logistik"}
    )
    registered = tax.extract_and_register_from_documents([sample_doc])
    assert len(registered) > 0
    assert "pdlk" in tax.get_synonyms("perjalanan") or "pdlk" in tax.get_synonyms("dinas")

@pytest.mark.asyncio
async def test_taxonomy_rest_api():
    """Memastikan endpoint /taxonomy dan /taxonomy/cluster merespons dengan benar."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. GET /taxonomy
        res = await client.get("/api/v1/rag/taxonomy")
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert data["data"]["total_clusters"] > 0

        # 2. POST /taxonomy/cluster
        res_post = await client.post(
            "/api/v1/rag/taxonomy/cluster",
            json={"words": ["lembur", "overtime", "spl"]}
        )
        assert res_post.status_code == 200
        assert res_post.json()["success"] is True

def test_target_dimension_consistency_guard():
    """Memastikan pertanyaan durasi waktu (Berapa tahun/hari) ditolak jika jawaban cache bertipe uang (Rp)."""
    from app.services.cache_service import check_target_dimension_consistency

    # Kasus Fatal: Pertanyaan durasi waktu dijawab nominal uang
    q_time = "Berapa tahun?"
    a_money = "Rp 5.000.000 per tahun."
    assert check_target_dimension_consistency(q_time, a_money) is False

    # Kasus Valid: Pertanyaan uang dijawab nominal uang
    q_money = "Berapa biaya asuransi kesehatan yang diganti kantor per tahun?"
    assert check_target_dimension_consistency(q_money, a_money) is True

    # Kasus Valid: Pertanyaan waktu dijawab durasi waktu
    q_waktu = "Berapa hari jatah cuti tahunan?"
    a_waktu = "Karyawan berhak atas 12 hari cuti tahunan."
    assert check_target_dimension_consistency(q_waktu, a_waktu) is True

def test_low_entropy_query_rejection():
    """Memastikan kueri buntung / under-specified tidak diizinkan masuk ke cache."""
    from app.services.cache_service import is_cacheable_query

    # Kueri buntung tanpa subjek spesifik -> Ditolak
    assert is_cacheable_query("Berapa tahun?") is False
    assert is_cacheable_query("Berapa per tahun?") is False
    assert is_cacheable_query("Berapa hari?") is False
    assert is_cacheable_query("Kapan?") is False
    assert is_cacheable_query("Berapa biayanya?") is False

    # Kueri lengkap dengan subjek domain nyata -> Diterima
    assert is_cacheable_query("Berapa plafon asuransi rawat jalan per tahun?") is True
    assert is_cacheable_query("Berapa hari saya boleh WFH dalam seminggu?") is True
    assert is_cacheable_query("Berapa jatah cuti tahunan untuk karyawan baru?") is True
