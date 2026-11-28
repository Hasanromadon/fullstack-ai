from typing import List, Optional, Dict, Any
from enum import Enum
from pydantic import BaseModel, Field

class IngestJobStatus(str, Enum):
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"

class IngestJobResponse(BaseModel):
    job_id: str = Field(..., description="ID unik antrean pemrosesan dokumen di background")
    filename: str = Field(..., description="Nama file yang diproses")
    status: IngestJobStatus = Field(default=IngestJobStatus.QUEUED, description="Status eksekusi worker saat ini")
    submitted_at: str = Field(..., description="Waktu submit dokumen (ISO-8601)")
    completed_at: Optional[str] = Field(default=None, description="Waktu penyelesaian proses")
    total_chunks: int = Field(default=0, description="Total potongan chunk yang berhasil diindeks")
    rejected_chunks: int = Field(default=0, description="Jumlah potongan chunk yang ditolak karena anomali keamanan")
    security_warnings: List[str] = Field(default_factory=list, description="Peringatan keamanan jika ada chunk yang terinfeksi")
    error_message: Optional[str] = Field(default=None, description="Pesan error jika status FAILED")

class DocumentItem(BaseModel):
    content: str = Field(..., min_length=5, description="Isi teks dokumen")
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Metadata dokumen (sumber, bab, dll)")

class IngestRequest(BaseModel):
    documents: List[DocumentItem] = Field(..., min_length=1, description="Daftar dokumen yang akan di-vektorisasi")
    industry_profile: Optional[str] = Field(default=None, description="Profil industri/domain spesifik (legal_regulatory, financial_tabular, sop_workflow, technical_docs, general)")

class IngestResponse(BaseModel):
    total_ingested: int
    collection_name: str
    rejected_chunks: int = Field(default=0, description="Jumlah chunk yang ditolak karena memuat payload indirect prompt injection")
    security_warnings: List[str] = Field(default_factory=list, description="Peringatan keamanan jika terdeteksi konten berbahaya saat ingestion")

class SourceDocument(BaseModel):
    content: str
    metadata: Dict[str, Any]
    relevance_score: Optional[float] = Field(default=None, description="Skor relevansi hasil Cross-Encoder Re-Ranking (0.0 - 1.0)")
    page: Optional[int] = Field(default=None, description="Nomor halaman dokumen fisik")
    bbox: Optional[List[float]] = Field(default=None, description="Koordinat visual pada halaman PDF [x0, top, x1, bottom]")

    def __init__(self, **data: Any):
        if "metadata" in data and isinstance(data["metadata"], dict):
            if "page" not in data or data["page"] is None:
                data["page"] = data["metadata"].get("page")
            if "bbox" not in data or data["bbox"] is None:
                data["bbox"] = data["metadata"].get("bbox")
        super().__init__(**data)

class RAGQualityMetrics(BaseModel):
    context_precision: float = Field(default=1.0, ge=0.0, le=1.0, description="Rasio sinyal-ke-derau chunk relevan (Context Precision@K)")
    groundedness_score: float = Field(default=1.0, ge=0.0, le=1.0, description="Skor keselarasan faktual jawaban terhadap dokumen sumber (Faithfulness / Ragas Triad)")
    answer_relevance: float = Field(default=1.0, ge=0.0, le=1.0, description="Skor keterkaitan jawaban terhadap inti pertanyaan (Answer Relevancy)")
    citation_coverage: float = Field(default=0.0, ge=0.0, le=1.0, description="Proporsi kutipan retrieval yang menyertakan metadata sumber; bukan validasi klaim")
    zero_llm_shield: bool = Field(default=False, description="Apakah query diselesaikan tanpa memanggil LLM (menghemat token & daya GPU)")

class RAGQueryRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=4000, description="Pertanyaan yang akan dicari jawabannya di dokumen")
    top_k: int = Field(default=3, ge=1, le=5, description="Jumlah potongan dokumen paling relevan setelah re-ranking")
    candidate_k: int = Field(default=50, ge=2, le=50, description="Jumlah kandidat retrieval kasar dari Qdrant sebelum re-ranking")
    session_id: Optional[str] = Field(default=None, description="ID sesi percakapan untuk multi-turn chat RAG")
    user_id: Optional[str] = Field(default="default_user", description="ID pengguna unik untuk memuat memori personalisasi jangka panjang")
    source: Optional[str] = Field(default=None, description="Filter sumber berkas tertentu (misal: 'sop_kepegawaian.pdf')")
    tenant_id: Optional[str] = Field(default=None, description="Filter tenant / organisasi tertentu untuk isolasi multi-tenant")
    industry_profile: Optional[str] = Field(default=None, description="Profil industri/domain spesifik (legal_regulatory, financial_tabular, sop_workflow, technical_docs, general)")
    filters: Optional[Dict[str, Any]] = Field(default=None, description="Filter metadata kustom tambahan (misal: {'file_type': 'csv'})")
    use_hyde: bool = Field(default=False, description="Aktifkan HyDE (Hypothetical Document Embeddings) untuk retrieval kueri abstrak")

class RAGQueryResponse(BaseModel):
    question: str
    answer: str
    sources: List[SourceDocument]
    cache_hit: bool = Field(default=False, description="Apakah jawaban diambil dari Semantic Cache Qdrant")
    session_id: Optional[str] = Field(default=None, description="ID sesi percakapan aktif")
    user_id: Optional[str] = Field(default=None, description="ID pengguna aktif")
    quality_metrics: Optional[RAGQualityMetrics] = Field(default=None, description="Metrik kualitas evaluasi RAG level produksi (Ragas / TruLens / DeepEval)")
