import re

from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path
from typing import Dict, List, Optional

from pydantic import field_validator

class Settings(BaseSettings):
    # App info
    PROJECT_NAME: str = "Local RAG ID"
    VERSION: str = "1.0.0"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    
    # CORS: origin yang diizinkan
    ALLOWED_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://localhost:8000",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:8000"
    ]
    
    # Ollama / LLM Config (Resource-Friendly by default)
    LLM_PROVIDER: str = "ollama"  # "ollama" | "openai_compatible"
    LLM_BASE_URL: Optional[str] = None
    LLM_API_KEY: Optional[str] = None
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    DEFAULT_MODEL: str = "qwen3.5:4b"
    FALLBACK_MODEL: str = ""   # Model cadangan opsional; kosong = tanpa model kedua (hemat RAM)
    OLLAMA_KEEP_ALIVE: str = "2m"
    # Batas token keluaran per jawaban (mencegah generasi tak terkendali; daftar/tabel panjang tetap muat).
    LLM_MAX_OUTPUT_TOKENS: int = 700
    REQUEST_TIMEOUT: float = 60.0
    QUERY_REWRITE_MODEL: str = ""  # kosong = pakai DEFAULT_MODEL (satu model residen, hemat RAM)
    QUERY_REWRITE_TIMEOUT_SECONDS: float = 30.0
    QUERY_REWRITE_HISTORY_LIMIT: int = 6

    # Qdrant
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_COLLECTION: str = "enterprise_knowledge"
    QDRANT_CACHE_COLLECTION: str = "semantic_cache"
    SEMANTIC_CACHE_THRESHOLD: float = 0.94
    SEMANTIC_CACHE_ENABLED: bool = True
    SEMANTIC_CACHE_TTL_SECONDS: int = 604800  # 7 days
    # Jumlah hasil teratas yang ditambah potongan sebelum/sesudahnya (daftar & klausul yang terbelah di batas potongan).
    # 0 = mati (bawaan): pada model 4B konteks lebih panjang menambah jawaban salah (benchmark: campuran, +2-3 s). Nyalakan
    # (mis. 2) per server bila modelnya lebih besar, lalu ukur dengan scripts/benchmark.py.
    NEIGHBOR_EXPAND_TOP: int = 0
    MIN_RAG_CONFIDENCE_THRESHOLD: float = 0.40  # Confidence gate to prevent hallucination
    # Batas bawah zona 'ambigu' CRAG: skor di bawahnya langsung ditolak; di atasnya (dan di bawah ambang atas) dimurnikan per kalimat.
    # Bergantung reranker: kalibrasi dengan scripts/calibrate_gate.py.
    # None = otomatis per reranker (FlashRank 0.25; bge_onnx 0.30, tervalidasi pada dua golden set terpisah).
    CRAG_LOWER_THRESHOLD: Optional[float] = None

    @property
    def resolved_crag_lower_threshold(self) -> float:
        if self.CRAG_LOWER_THRESHOLD is not None:
            return self.CRAG_LOWER_THRESHOLD
        return 0.30 if self.RERANKER_BACKEND == "bge_onnx" else 0.25
    NOT_FOUND_MESSAGE: str = "Informasi tidak ditemukan dalam dokumen resmi perusahaan."
    SESSION_MAX_IN_MEMORY: int = 5000
    MIN_CONTAINMENT_RATIO: float = 0.75
    MIN_FAITHFULNESS_SCORE: float = 0.70

    # Multilingual Embedding & Reranker Models
    EMBEDDING_MODEL: str = "nomic-embed-text"
    EMBEDDING_DIMENSION: int = 768
    FLASHRANK_MODEL: str = "ms-marco-MultiBERT-L-12"
    # Folder model FlashRank. Bawaan pustakanya /tmp, yang dibersihkan sistem (model hilang, tes dan cadangan gagal).
    FLASHRANK_CACHE_DIR: str = str(Path(__file__).resolve().parents[2] / "data" / "models" / "flashrank")
    # Backend reranker: "flashrank" (bawaan) atau "bge_onnx" (BAAI/bge-reranker-v2-m3 ONNX; butuh RERANKER_ONNX_DIR).
    RERANKER_BACKEND: str = "flashrank"
    RERANKER_ONNX_DIR: str = ""
    RERANKER_ONNX_FILE: str = "onnx/model_int8.onnx"

    # Contextual Retrieval (Anthropic Contextual Pattern for Long Narrative Documents)
    CONTEXTUAL_PREFIX_ENABLED: bool = False
    CONTEXTUAL_SLM_MODEL: str = "qwen2.5:0.5b"
    CONTEXTUAL_MAX_PREFIX_TOKENS: int = 60
    CONTEXTUAL_TIMEOUT_SECONDS: float = 15.0

    # OCR untuk PDF scan dan gambar (model terbundel di paket rapidocr-onnxruntime, tanpa unduhan)
    OCR_ENABLED: bool = True
    OCR_RENDER_SCALE: float = 3.0
    OCR_MAX_PAGES: int = 30
    OCR_MIN_WORD_CONFIDENCE: float = 0.5
    OCR_WARN_CONFIDENCE: float = 0.85
    OCR_MIN_DESKEW_DEGREES: float = 0.2
    # Halaman hibrida (gambar hampir penuh halaman + lapisan teks bawaan yang sering salah baca): jalankan OCR sendiri
    # dan simpan KEDUA versi teks agar kesalahan salah satunya ditutup versi lain.
    OCR_HYBRID_ENABLED: bool = True
    OCR_HYBRID_MIN_COVERAGE: float = 0.85
    OCR_HYBRID_MAX_SIMILARITY: float = 0.90  # bila OCR hampir sama dengan lapisan teks, tidak ditambahkan

    @property
    def resolved_collection_name(self) -> str:
        """Koleksi berversi jika model/dimensi diubah dari default 768."""
        if self.EMBEDDING_MODEL == "nomic-embed-text" and self.EMBEDDING_DIMENSION == 768:
            return self.QDRANT_COLLECTION
        sanitized_model = self.EMBEDDING_MODEL.replace("-", "_").replace(":", "_").replace(".", "_")
        return f"{self.QDRANT_COLLECTION}_{sanitized_model}_{self.EMBEDDING_DIMENSION}"

    @property
    def resolved_cache_collection_name(self) -> str:
        """Koleksi cache semantik. Berversi bila model/dimensi embedding diubah dari default 768, dan mengikuti
        QDRANT_COLLECTION bila koleksi dokumen bukan yang bawaan: jawaban cache satu koleksi tidak boleh dipakai koleksi lain."""
        name = self.QDRANT_CACHE_COLLECTION
        if not (self.EMBEDDING_MODEL == "nomic-embed-text" and self.EMBEDDING_DIMENSION == 768):
            sanitized_model = self.EMBEDDING_MODEL.replace("-", "_").replace(":", "_").replace(".", "_")
            name = f"{name}_{sanitized_model}_{self.EMBEDDING_DIMENSION}"
        if self.QDRANT_COLLECTION != type(self).model_fields["QDRANT_COLLECTION"].default:
            name = f"{name}_{re.sub(r'[^A-Za-z0-9_]', '_', self.QDRANT_COLLECTION)}"
        return name

    # Native Qdrant Hybrid Sparse Retrieval
    HYBRID_SPARSE_ENABLED: bool = True
    SPARSE_VECTOR_NAME: str = "sparse"
    SPARSE_HASH_BUCKETS: int = 262144
    # Kandidat per cabang sebelum fusi RRF. Kolam akhir tidak pernah lebih besar dari ini (juga dibatasi candidate_k), sehingga
    # nilai kecil membuang potongan jawaban yang peringkat dense/sparse-nya 20-50 (dua set uji tak terlihat: +2-3 pertanyaan/23).
    # Biaya: rerank sekitar 2 detik lebih lama per pertanyaan pada CPU Mac; turunkan di server yang lebih lemah.
    HYBRID_DENSE_CANDIDATES: int = 50
    HYBRID_SPARSE_CANDIDATES: int = 50

    # Hybrid Score Fusion Weights (FlashRank + Dense Cosine + Lexical Overlap)
    # Bobot fusi (reranker, dense, leksikal). None = otomatis per reranker: FlashRank (skor menjenuh) 0.5/0.3/0.4;
    # bge_onnx (skor terkalibrasi, sinyal terkuat) 1.0/0.2/0.3 -- tervalidasi pada tiga set terpisah (hit 14/18 -> 17/18).
    FUSED_WEIGHT_FLASHRANK: Optional[float] = None
    FUSED_WEIGHT_DENSE: Optional[float] = None
    FUSED_WEIGHT_LEXICAL: Optional[float] = None

    @property
    def resolved_fused_weights(self) -> tuple:
        base = (1.0, 0.2, 0.3) if self.RERANKER_BACKEND == "bge_onnx" else (0.5, 0.3, 0.4)
        explicit = (self.FUSED_WEIGHT_FLASHRANK, self.FUSED_WEIGHT_DENSE, self.FUSED_WEIGHT_LEXICAL)
        return tuple(e if e is not None else b for e, b in zip(explicit, base))
    # Sumber bobot kelangkaan kata pada skor leksikal: "pool" (kandidat saja) atau "collection" (IDF seluruh koleksi).
    LEXICAL_IDF_SOURCE: str = "collection"
    # Cosine dense di atas nilai ini membebaskan chunk dari guard nol-leksikal. Nilai bergantung model embedding: kalibrasi ulang bila model diganti.
    LEXICAL_GUARD_DENSE_EXEMPT: float = 0.72
    # Reranker TERKALIBRASI (bge_onnx; skor ~ probabilitas) yang yakin (>= nilai ini) juga membebaskan guard nol-leksikal,
    # mis. morfologi "mengajukan" vs "pengajuan". Tidak berlaku untuk FlashRank (skornya menjenuh ~1,0 pada chunk tak relevan).
    LEXICAL_GUARD_RERANK_EXEMPT: float = 0.60

    @property
    def guard_rerank_exempt(self) -> Optional[float]:
        return self.LEXICAL_GUARD_RERANK_EXEMPT if self.RERANKER_BACKEND == "bge_onnx" else None

    # HyDE (Hypothetical Document Embeddings)
    HYDE_ENABLED: bool = False
    HYDE_TIMEOUT_SECONDS: float = 6.0

    # Distributed Session Memory & Storage (Podman Redis)
    REDIS_URL: Optional[str] = "redis://localhost:6379/0"
    INGESTION_STAGING_DIR: str = "data/staging"
    # Batas ukuran satu berkas unggahan (MB). Laporan resmi bisa 30 MB atau lebih (LAKIN 32 MB ditolak pada batas 10 MB).
    # Seluruh isi berkas dibaca ke memori saat unggah dan diurai, jadi naikkan sesuai RAM server.
    MAX_UPLOAD_MB: int = 10
    INGESTION_JOB_TTL_SECONDS: int = 86400  # 24 hours

    # Persistensi data tool agen
    SQLITE_DB_PATH: str = "data/enterprise.db"
    USE_SQLITE_REPOSITORIES: bool = True

    # Pembatasan laju
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_PER_MINUTE: int = 120
    RATE_LIMIT_AI_PER_MINUTE: int = 40

    # Autentikasi API
    API_KEY: Optional[str] = None  # Kunci admin; wajib diisi di produksi
    API_KEY_NAME: str = "X-API-Key"
    # JSON {"kunci": "tenant_id"}: kunci terikat tenant (isolasi multi-tenant sungguhan). API_KEY tetap kunci admin.
    API_KEYS: Dict[str, str] = {}
    # Percayai X-Forwarded-For untuk identitas klien (aktifkan hanya di belakang reverse proxy tepercaya).
    TRUST_PROXY_HEADERS: bool = False

    # LangSmith: tracing
    LANGCHAIN_TRACING_V2: bool = False
    LANGCHAIN_API_KEY: Optional[str] = None
    LANGCHAIN_PROJECT: str = "enterprise-fullstack-ai"
    LANGCHAIN_ENDPOINT: str = "https://api.smith.langchain.com"
    RAGAS_EVAL_ENABLED: bool = False

    # Gazetteer entitas/wilayah opsional untuk Macro Overview (kosong = agnostik domain)
    KNOWN_REGIONS: List[str] = []
    MAX_MACRO_ENTITIES_DISPLAY: int = 15
    MAX_INTRO_CHARS: int = 350
    MACRO_OVERVIEW_MAX_CHARS: int = 4000
    # Judul sampul dibawa ke tiap chunk dokumen pendek (dek slide) agar kueri yang menyebut judul tetap menemukan slide isi.
    DOC_TITLE_CONTEXT_MAX_PAGES: int = 30
    DOC_TITLE_CONTEXT_COVER_MAX_CHARS: int = 700
    DOC_TITLE_CONTEXT_MAX_CHARS: int = 140
    # Chunking narasi/tabel. Overlap 0 menghindari chunk yang dimulai di tengah kalimat; ukur dulu di golden set sebelum mengubah.
    CHUNK_SIZE: int = 750
    CHUNK_OVERLAP: int = 100
    TABLE_CHUNK_SIZE: int = 900
    TABLE_CHUNK_OVERLAP: int = 80
    # Anggaran konteks dokumen di prompt (karakter ≈ 3 char/token). Dengan num_ctx Ollama 4096 dan template ±1.700 token,
    # konteks yang melebihi ini dibuang dari dokumen berperingkat terendah agar instruksi sistem tidak terpotong.
    RAG_CONTEXT_MAX_CHARS: int = 5400
    RAG_HISTORY_MAX_CHARS: int = 2000

    @field_validator("API_KEYS")
    @classmethod
    def _validate_api_keys(cls, v: Dict[str, str]) -> Dict[str, str]:
        import re
        for key, tenant in v.items():
            if len(key) < 16:
                raise ValueError("Setiap API key di API_KEYS minimal 16 karakter.")
            if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", tenant or ""):
                raise ValueError("tenant_id di API_KEYS hanya boleh huruf, angka, '-', '_', '.' (maks 64).")
        return v

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"
    )

settings = Settings()
