import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.services.evaluation_service import RAGEvaluationService
from app.schemas.rag import SourceDocument
from app.core.config import settings

def test_context_precision_calculation():
    """Memastikan Context Precision@K (Ragas / TruLens) memberi bobot tinggi pada chunk relevan di Rank #1."""
    eval_svc = RAGEvaluationService()

    # Skenario 1: Chunk relevan di Rank 1 (Score 0.85) dan Chunk kurang relevan di Rank 2 (Score 0.10)
    sources_ideal = [
        SourceDocument(content="Aturan WFH kantor...", metadata={"source": "A.pdf"}, relevance_score=0.85),
        SourceDocument(content="Aturan Cuti kantor...", metadata={"source": "B.pdf"}, relevance_score=0.10)
    ]
    prec_ideal = eval_svc.compute_context_precision(sources_ideal)
    assert prec_ideal == 1.0

    # Skenario 2: Semua chunk di bawah threshold (0.35)
    sources_bad = [
        SourceDocument(content="Teks acak 1...", metadata={"source": "A.pdf"}, relevance_score=0.05),
        SourceDocument(content="Teks acak 2...", metadata={"source": "B.pdf"}, relevance_score=0.02)
    ]
    prec_bad = eval_svc.compute_context_precision(sources_bad)
    assert prec_bad == 0.0

def test_groundedness_faithfulness_calculation():
    """Memastikan skor Faithfulness / Groundedness mendeteksi keselarasan faktual antara jawaban dan konteks."""
    eval_svc = RAGEvaluationService()

    sources = [
        SourceDocument(
            content="Karyawan diperbolehkan Work From Home (WFH) maksimal 2 hari dalam seminggu dengan izin Lead Tim.",
            metadata={"source": "Kebijakan_Operasional_Kantor.pdf"}
        )
    ]

    # Jawaban jujur dan bersumber langsung dari konteks
    answer_faithful = "Karyawan berhak WFH maksimal 2 hari dalam seminggu setelah disetujui Lead Tim."
    score_faithful = eval_svc.compute_groundedness(answer_faithful, sources)
    assert score_faithful >= settings.MIN_FAITHFULNESS_SCORE

    # Jawaban penolakan saat informasi tidak ditemukan harus dinilai 100% faithful
    answer_refusal = "Informasi tidak ditemukan dalam dokumen resmi perusahaan."
    score_refusal = eval_svc.compute_groundedness(answer_refusal, sources)
    assert score_refusal == 1.0

def test_citation_coverage_calculation():
    """Memastikan Citation Coverage memvalidasi ada/tidaknya metadata sumber resmi."""
    eval_svc = RAGEvaluationService()

    valid_sources = [
        SourceDocument(content="Teks 1", metadata={"source": "Buku_Pedoman.pdf", "bab": "Hak Cuti"}),
        SourceDocument(content="Teks 2", metadata={"source": "SOP_Kerja.pdf", "bab": "Jadwal"})
    ]
    assert eval_svc.compute_citation_coverage(valid_sources) == 1.0

    invalid_sources = [
        SourceDocument(content="Teks tanpa sumber", metadata={})
    ]
    assert eval_svc.compute_citation_coverage(invalid_sources) == 0.0

@pytest.mark.asyncio
async def test_rag_query_embeds_quality_metrics():
    """Memastikan endpoint /api/v1/rag/query mengembalikan objek quality_metrics level produksi."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/rag/query",
            json={"question": "Berapa hari saya boleh WFH dalam seminggu dan bagaimana aturannya?"}
        )
        assert res.status_code == 200
        data = res.json()["data"]

        # Verifikasi keberadaan quality_metrics
        assert "quality_metrics" in data
        metrics = data["quality_metrics"]
        assert "context_precision" in metrics
        assert "groundedness_score" in metrics
        assert "answer_relevance" in metrics
        assert "citation_coverage" in metrics
        assert "zero_llm_shield" in metrics
        assert metrics["groundedness_score"] >= settings.MIN_FAITHFULNESS_SCORE

@pytest.mark.asyncio
async def test_get_rag_metrics_telemetry_endpoint():
    """Memastikan endpoint GET /api/v1/rag/metrics mengembalikan statistik agregat performa RAG."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/api/v1/rag/metrics")
        assert res.status_code == 200
        json_data = res.json()
        assert json_data["success"] is True
        data = json_data["data"]
        assert "total_queries" in data
        assert "cache_hit_rate" in data
        assert "zero_llm_shield_rate" in data
        assert "avg_groundedness" in data
        assert "avg_context_precision" in data
        assert "avg_latency_ms" in data

def test_answer_relevance_zero_floor_and_precision():
    """Memastikan Answer Relevance tidak memiliki artificial floor (misal batas bawah 0.5 buatan).
    Jawaban yang sama sekali tidak relevan harus menghasilkan skor 0.0."""
    eval_svc = RAGEvaluationService()

    # Skenario 1: Pertanyaan dan jawaban sama sekali tidak bertaut secara semantik/entitas
    question = "Berapa jatah cuti tahunan bagi staf baru?"
    irrelevant_answer = "Harga komoditas tembaga dunia mengalami kenaikan tajam."
    score_zero = eval_svc.compute_answer_relevance(question, irrelevant_answer)
    assert score_zero == 0.0, f"Expected 0.0 for completely irrelevant answer, got {score_zero}"

    # Skenario 2: Pertanyaan dengan irisan proporsional terukur
    relevant_answer = "Staf baru berhak atas cuti tahunan setelah 12 bulan bekerja."
    score_rel = eval_svc.compute_answer_relevance(question, relevant_answer)
    assert score_rel > 0.0
    assert 0.0 <= score_rel <= 1.0

@pytest.mark.asyncio
async def test_rag_query_latency_confidence_score():
    """Memastikan latency breakdown menyertakan confidence_score bukti relevansi dokumen teratas."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/rag/query",
            json={"question": "Apakah karyawan tetap berhak atas tunjangan kacamata?"}
        )
        assert res.status_code == 200
        latency = res.json()["latency"]
        assert "confidence_score" in latency
        assert latency["confidence_score"] is not None
        assert 0.0 <= latency["confidence_score"] <= 1.0

def test_redis_session_store_graceful_fallback():
    """Memastikan RedisSessionStore dapat berjalan dengan mode in-memory fallback ketika host Redis tidak dapat dijangkau."""
    from app.services.memory_service import RedisSessionStore

    # Menggunakan port redis yang sengaja tidak ada
    unreachable_redis = RedisSessionStore(redis_url="redis://127.0.0.1:9999/0")
    assert unreachable_redis.client is None

    # Operasi session harus tetap berjalan mulus melalui In-Memory fallback tanpa melempar exception
    sid = unreachable_redis.get_or_create_session()
    assert sid is not None

    unreachable_redis.add_interaction(sid, "User question", "Assistant answer")
    history = unreachable_redis.get_history(sid)
    assert len(history) == 2
    assert history[0]["content"] == "User question"
    assert history[1]["content"] == "Assistant answer"

    assert unreachable_redis.clear_session(sid) is True
    assert len(unreachable_redis.get_history(sid)) == 0

