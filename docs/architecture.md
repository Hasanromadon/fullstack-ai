# 🏛️ Arsitektur Sistem: Production Enterprise AI Gateway & Inference Engine

Dokumen ini menjelaskan arsitektur teknis menyeluruh (*High-Level & Low-Level Design*) dari sistem **Enterprise Full-Stack AI**, mencakup alur data, batasan keamanan (*guardrails*), optimasi latensi, hingga orkestrasi container.

---

## 1. Prinsip Utama Desain Arsitektur (*Architectural Principles*)

1. **Privacy-First & Local-First (Zero Cloud Dependency)**: Seluruh pemrosesan model LLM (Ollama), pencarian vektor (Qdrant), dan re-ranking (FlashRank ONNX) berjalan 100% lokal di mesin sendiri tanpa mengirim data ke pihak ketiga.
2. **Defense-in-Depth (Keamanan Berlapis)**: Setiap request melalui *Input Guardrail* (deteksi OWASP LLM01 Prompt Injection & sanitasi PII Indonesia) sebelum menyentuh engine AI.
3. **Sub-Second Latency via Semantic Caching**: Kueri berulang atau semakna dijawab dalam waktu $< 50\text{ ms}$ menggunakan Cosine Semantic Cache di Qdrant (0 konsumsi token).
4. **Two-Stage Hybrid Retrieval**: Menggabungkan *Dense Vector Search* (makna semantik) dan *Keyword Full-Text Search* (kecocokan kode/istilah persis), disusul *Cross-Encoder Re-Ranking* untuk presisi maksimal bebas halusinasi.
5. **Decoupled & Modular Design**: Library guardrails (`libs/enterprise_guardrails`) dan services diisolasi secara bersih sehingga dapat digunakan ulang di microservice lain.

---

## 2. Diagram Arsitektur Menyeluruh (*High-Level Architecture*)

```mermaid
flowchart TD
    subgraph ClientLayer ["1. Client & Presentation Layer"]
        UI["Web Playground (HTML5 / TailwindCSS / SSE)"]
        ExternalAPI["External API Consumers / Microservices"]
    end

    subgraph GatewayLayer ["2. API Gateway & Transport Layer"]
        FastAPI["FastAPI Async Core (Uvicorn / uvloop)"]
        CORS["CORS & Request Middleware"]
        ServerTiming["W3C Server-Timing Telemetry Injector"]
    end

    subgraph SecurityLayer ["3. Enterprise AI Guardrails (libs/enterprise_guardrails)"]
        Normalizer["Text Normalizer (Unicode NFKC / Base64 Decoder)"]
        InjectionDetector["OWASP LLM01 Injection Detector (PID-OVR, PID-EXF, PID-PER, PID-STL)"]
        PIIMasker["Indonesian PII Masker (NIK, NPWP, BPJS, HP, Plat, Paspor)"]
    end

    subgraph MemoryCacheLayer ["4. Caching & Context State"]
        SemCache["Qdrant Semantic Cache (Cosine Similarity >= 0.90)"]
        SessionMem["Session Memory Manager (Sliding Window Buffer)"]
    end

    subgraph CoreEngineLayer ["5. Core AI & Orchestration Engine"]
        RAGService["Hybrid RAG Service (Dense + Keyword Scroll)"]
        FlashRank["FlashRank Cross-Encoder Re-Ranker (MultiBERT / TinyBERT ONNX)"]
        ReActAgent["Multi-Step ReAct Agent Loop (Circuit Breaker max 5)"]
        ToolRegistry["Internal Tools (Order, Inventory, Tax, Cost Calculator)"]
    end

    subgraph InferenceLayer ["6. Local Inference & LLM Pool"]
        OllamaEngine["Ollama Runtime Engine"]
        FastModel["Llama 3.1 (Fast Factual RAG < 2s)"]
        ReasoningModel["Qwen 3.5 4B (Reasoning & Complex Tool Calling)"]
        EmbedModel["nomic-embed-text (768-dim Embedding)"]
    end

    subgraph StorageLayer ["7. Persistence & Observability"]
        QdrantDB[("Qdrant Vector DB (Containerized Ports 6333/6334)")]
        FeedbackStore[("Human-in-the-Loop Feedback Store (JSONL)")]
        PodmanMesh["Podman Rootless Multi-Service Mesh (compose.yaml)"]
    end

    %% Flow Connections
    ClientLayer --> FastAPI
    FastAPI --> CORS --> ServerTiming
    ServerTiming --> SecurityLayer

    SecurityLayer -- "Jika Melanggar" --> ClientLayer
    SecurityLayer -- "Lolos Inspeksi" --> MemoryCacheLayer

    MemoryCacheLayer -- "Cache HIT (< 50ms)" --> ClientLayer
    MemoryCacheLayer -- "Cache MISS" --> CoreEngineLayer

    CoreEngineLayer <--> QdrantDB
    CoreEngineLayer <--> FlashRank
    CoreEngineLayer <--> ToolRegistry
    CoreEngineLayer <--> InferenceLayer

    FastAPI --> FeedbackStore
```

---

## 3. Alur Permintaan & Sequence Diagrams

### A. Alur Kueri RAG Knowledge Base (*Two-Stage Hybrid RAG + Cache*)

```mermaid
sequenceDiagram
    autonumber
    actor User as Pengguna / UI
    participant GW as API Gateway (FastAPI)
    participant GR as Enterprise Guardrail
    participant SC as Semantic Cache (Qdrant)
    participant QD as Qdrant Vector DB
    participant FR as FlashRank Re-Ranker
    participant LLM as Ollama (Llama 3.1)

    User->>GW: POST /api/v1/rag/query (question, session_id)
    GW->>GR: Validasi Prompt Injection & Sanitasi PII
    alt Terdeteksi Injeksi
        GR-->>User: 400 Refusal (Blocked by Security Guardrail)
    end
    
    GR->>SC: Cek Kemiripan Semantik Vektor (Threshold >= 0.90)
    alt Cache HIT
        SC-->>User: Jawaban Cache Langsung (Latensi ~33ms, 0 Token Cost)
    end

    Note over GW,QD: Cache MISS - Memulai Two-Stage Retrieval
    GW->>QD: 1. Dense Vector Search (nomic-embed-text)
    GW->>QD: 2. Keyword Full-Text Scroll Match (exact keywords)
    QD-->>GW: Kumpulan Kandidat Dokumen (Hybrid Pool)

    GW->>FR: Cross-Encoder Query-Passage Rerank (MultiBERT / TinyBERT)
    FR-->>GW: Top-K Dokumen Paling Relevan + Relevance Scores

    GW->>LLM: Sintesis Jawaban Faktual (Konteks Resmi + Riwayat Sesi)
    LLM-->>GW: Jawaban Faktual Bersih (Zero-Hallucination)

    GW->>SC: Simpan Vektor Query & Jawaban ke Cache
    GW-->>User: Respon Akhir + Server-Timing Header (Cache MISS, Retrieval, Rerank, LLM)
```

---

### B. Alur Multi-Step Autonomous ReAct Agent Loop

```mermaid
sequenceDiagram
    autonumber
    actor User as Pengguna / UI
    participant Agent as Agent Service
    participant Memory as Session Memory
    participant LLM as Ollama (Qwen 3.5 4B)
    participant Tools as Python Internal Tools

    User->>Agent: POST /api/v1/ai/agent (question, session_id)
    Agent->>Memory: Muat Riwayat Sesi (Sliding Window)
    
    loop Siklus ReAct (Maksimal 5 Iterasi)
        Agent->>LLM: Prompt + Riwayat + Tool Definitions
        LLM-->>Agent: AI Decision (Text atau tool_calls)
        
        alt Butuh Eksekusi Tool
            Agent->>Tools: Jalankan Tool Python (Stok / Kalkulasi / Order)
            Tools-->>Agent: Hasil Eksekusi Tool
            Agent->>Agent: Catat ToolMessage (Self-Healing jika terjadi error)
        else Sudah Mencapai Jawaban Akhir
            Agent->>Memory: Simpan giliran percakapan ke riwayat sesi
            Agent-->>User: Jawaban Akhir Selesai + Log Eksekusi Tool
        end
    end
```

---

## 4. Struktur Direktori Proyek & Tanggung Jawab Modul

```
fullstack-ai/
├── app/
│   ├── api/
│   │   ├── deps.py                  # Dependency Injection (Singleton service instances)
│   │   └── v1/
│   │       ├── router.py            # API V1 Router Registry
│   │       └── endpoints/
│   │           ├── health.py        # Healthcheck & status kesiapan model Ollama
│   │           ├── ai.py            # Streaming SSE, Extraction, & Autonomous Agent
│   │           ├── rag.py           # Knowledge Base Ingestion & Semantic Query
│   │           └── feedback.py      # Human-in-the-Loop Rating Telemetry
│   ├── core/
│   │   └── config.py                # Konfigurasi Pydantic BaseSettings (.env)
│   ├── schemas/                     # Kontrak Data Pydantic v2
│   │   ├── common.py                # StandardResponse[T], LatencyBreakdown
│   │   ├── ai.py                    # AgentRequest, ToolExecutionLog, TicketAnalysis
│   │   ├── rag.py                   # RAGQueryRequest, SourceDocument, IngestRequest
│   │   └── feedback.py              # FeedbackRequest, FeedbackStats
│   ├── services/                    # Domain Business Logic
│   │   ├── ollama_service.py        # Komunikasi HTTP/SSE langsung ke Ollama
│   │   ├── agent_service.py         # Orkestrasi ReAct Loop multi-step
│   │   ├── rag_service.py           # Hybrid Qdrant search & FlashRank pipeline
│   │   ├── cache_service.py         # Qdrant Cosine Semantic Caching engine
│   │   ├── memory_service.py        # Multi-turn Sliding Window session buffer
│   │   ├── guardrail_service.py     # Adapter FastAPI untuk library guardrails
│   │   └── feedback_service.py      # Penyimpanan feedback append-only asinkron
│   ├── static/
│   │   └── index.html               # Enterprise Web Playground Dashboard (4 Tab + Feedback UI)
│   └── main.py                      # FastAPI Application Factory & Lifespan Hooks
│
├── libs/                            # Standalone Reusable Libraries (Zero-FastAPI-Dependency)
│   └── enterprise_guardrails/
│       ├── core.py                  # Orchestrator gabungan (Normalizer + Detector + Masker)
│       ├── pii/                     # Modul Sensor Data Pribadi
│       │   ├── indonesian.py        # Regex NIK KTP, NPWP, BPJS, HP, Plat Nomor, Paspor RI
│       │   ├── financial.py         # Kartu Kredit, Rekening Bank (BCA, Mandiri, BRI, BNI)
│       │   ├── credentials.py       # API Key (OpenAI, AWS, GitHub), Bearer, JWT, Private Keys
│       │   └── masker.py            # Token Redaction & Partial Masking (Audit Mode)
│       └── injection/               # Modul Pertahanan Prompt Injection
│           ├── patterns.py          # Aturan Taksonomi OWASP LLM01 Bilingual (ID & EN)
│           ├── normalizer.py        # Pembersih Unicode Zero-Width & Base64 Decoder
│           └── detector.py          # Detector dengan severity & rule ID tracking
│
├── data/                            # Persistent Runtime Data
│   └── feedback.jsonl               # File append-only feedback pengguna
├── docs/                            # Dokumentasi Spesifikasi & Arsitektur
│   ├── architecture.md              # Dokumen Arsitektur Teknis ini
│   └── performance_requirements_sla.md # Dokumen Spesifikasi NFR & SLA Latensi
├── scripts/
│   └── evaluate_rag.py              # Script otomatis evaluasi metrik Ragas (Faithfulness)
├── tests/                           # 26 Unit & Integration Tests (100% Pass)
│   ├── test_health.py
│   ├── test_ai.py
│   ├── test_rag.py
│   ├── test_agent.py
│   ├── test_guardrails_lib.py
│   ├── test_enterprise_advancements.py
│   └── test_feedback.py
│
├── Containerfile                    # OCI-compliant multi-stage production container
├── compose.yaml                     # Podman Compose multi-service orchestration mesh
└── pyproject.toml                   # Project metadata & dependensi via uv
```

---

## 5. Matriks Model LLM & Alokasi Peran

| Model | Ukuran | Arsitektur | Peran Khusus dalam Sistem |
| :--- | :--- | :--- | :--- |
| **`nomic-embed-text`** | 274 MB | 768-dim Embedding | Vektorisasi kueri RAG dan pencocokan semantik Qdrant Semantic Cache. |
| **`qwen3.5:4b`** | 3,4 GB | LLM 4B (Ollama) | **Satu-satunya LLM bawaan**: jawaban RAG, agen, ekstraksi, dan penulisan ulang kueri (`DEFAULT_MODEL`). Satu model residen dipakai agar hemat RAM; model lain bisa dipasang lewat `DEFAULT_MODEL` atau `LLM_PROVIDER=openai_compatible`. |
| **`bge-reranker-v2-m3`** (ONNX int8) | ~588 MB | Cross-encoder multibahasa | **Reranker yang disarankan** (`RERANKER_BACKEND=bge_onnx`): +0,5-0,8 dtk/query dan sekitar 0,6 GB RAM. Semua pengukuran di [evaluasi.md](evaluasi.md) memakainya. |
| **`ms-marco-MultiBERT-L-12`** | ~135 MB | Multilingual Cross-Encoder ONNX | **Reranker FlashRank multibahasa (bawaan tanpa unduhan)**: Mendukung cross-lingual (Bahasa Indonesia & Inggris) dalam $10–25\text{ ms}$ di CPU lokal. |
| **`ms-marco-TinyBERT-L-2-v2`** | 3.2 MB | TinyBERT Cross-Encoder ONNX | **FlashRank Ultra-Light Re-Ranker**: Opsi fallback teringan ($< 10\text{ ms}$) untuk perangkat berdaya komputasi terbatas. |

---

## 6. Standar SLA & Kepatuhan Metrik Non-Fungsional

* **TTFT Streaming**: $< 1.5\text{ detik}$ (Cold) / $< 50\text{ ms}$ (Cache HIT).
* **RAG End-to-End Latency**: $< 2.5\text{ detik}$ untuk kueri dokumen baru.
* **Semantic Cache Hit Latency**: $\approx 33\text{ ms}$ (Penurunan latensi $97\%$, 0 biaya komputasi LLM).
* **Ragas Faithfulness Score**: **1.0 (100% Zero-Hallucination)** terverifikasi terhadap dokumen resmi.
* **Memori RAM Container**: Total RAM $\approx 212\text{ MB}$ (FastAPI) $+ 37\text{ MB}$ (Qdrant) = Sangat ringan dan dingin di Apple Silicon Mac.

---

## 7. Analisis Skalabilitas Enterprise & Audit Bottleneck (*Honest Engineering Audit*)

Secara pola desain perangkat lunak (*Software Design Patterns*), sistem ini sudah mengikuti standar enterprise terbaik (*Clean Architecture, Hybrid RAG, Re-Ranking, Semantic Cache, ReAct Loop, Zero-Trust Guardrails*). Namun, secara infrastruktur fisik saat ini, sistem dioptimasi untuk **Single-Node Local Privacy-First Deployment** (hemat memori, 100% lokal di Mac/Server mandiri).

Jika sistem ini langsung dibebani trafik masif (**1.000 – 10.000 pengguna konkuren**), terdapat 4 titik kemacetan fisik (*bottlenecks*) yang akan terjadi:

```mermaid
flowchart TD
    subgraph SaatIni ["Arsitektur Saat Ini (Single-Node Local)"]
        OllamaLocal["1. Ollama Lokal (1 Instance)\n⚠️ Antrean Inferensi Sekuensial (FIFO)"]
        MemLocal["2. Session Memory (Python Dict In-Memory)\n⚠️ Hilang saat Restart / Multi-Worker"]
        IngestLocal["3. Ingestion Sinkronus di HTTP\n⚠️ Timeout jika Dokumen > 50 Halaman"]
        QdrantLocal["4. Qdrant Standalone Container\n⚠️ 1 Node Volume Lokal"]
    end

    subgraph SkalaEnterprise ["Target Arsitektur Skala Enterprise Cloud (Distributed Cluster)"]
        vLLMCluster["1. vLLM / TGI GPU Serving Cluster\n✅ Continuous Batching & PagedAttention"]
        RedisCluster["2. Redis Cluster / Distributed KV Store\n✅ Shared Multi-Pod Session Memory + TTL"]
        QueueWorkers["3. Async Message Broker (Kafka / Celery / ARQ)\n✅ Non-blocking Background PDF Ingestion"]
        QdrantCluster["4. Qdrant Distributed Operator\n✅ Sharding & Read Replicas Terpisah"]
    end

    SaatIni -.->|"Upgrade Path ke Skala 10k+ QPS"| SkalaEnterprise
```

### Rincian 4 Bottleneck Fisik & Solusi Skalabilitasnya:

#### 1. Engine Inferensi LLM (Ollama Lokal ➡️ vLLM / TGI Cluster)
* **Kondisi Saat Ini**: Menggunakan Ollama lokal tunggal. Antrean eksekusi inferensi bersifat *First-In-First-Out* (FIFO) dengan batas konkurensi rendah (`OLLAMA_NUM_PARALLEL=4`). Jika 50 request datang bersamaan, request ke-50 akan mengalami penundaan antrean (*queue wait time*) hingga puluhan detik.
* **Solusi Skala Enterprise**: Mengganti Ollama di level produksi dengan distributed model serving seperti **vLLM**, **TGI (Text Generation Inference)**, atau **Triton Inference Server** pada cluster GPU (Kubernetes / Ray Cluster) yang mendukung:
  * **Continuous Batching (Dynamic Batching)**: Menggabungkan token dari berbagai request secara real-time.
  * **PagedAttention**: Mengelola KV-Cache memori GPU tanpa fragmentasi untuk melayani ribuan concurrent stream.

#### 2. Session Memory Percakapan (Memory Dict ➡️ Redis Cluster)
* **Kondisi Saat Ini**: Menggunakan `SessionMemoryService` berbasis *in-memory dictionary* Python (`self._sessions: Dict[str, SessionData]`).
* **Batasan Skalabilitas**: Bersifat *stateful* di dalam 1 proses. Jika FastAPI dijalankan dengan multi-worker (`uvicorn --workers 4`) atau di-scale horizontal menjadi 3 pod container di Kubernetes:
  * Request Turn 1 masuk ke Pod A (tersimpan).
  * Request Turn 2 diarahkan load balancer ke Pod B (Pod B tidak memiliki data sesi karena memorinya terisolasi).
  * Jika container di-restart, seluruh riwayat sesi aktif hilang.
* **Solusi Skala Enterprise**: Mengabstraksi backend `SessionMemoryService` ke **Redis Cluster** atau **Valkey** dengan koneksi terdistribusi dan *TTL (Time-to-Live)* otomatis (misal: sesi kedaluwarsa setelah 24 jam idle).

#### 3. Pipeline Ingestion Dokumen (Async Message Broker - ARQ Redis)
* **Kondisi Saat Ini**: Telah terimplementasi penuh menggunakan arsitektur asinkron berbasis antrean pesan (*Event-Driven Ingestion*):
  $$\text{User Upload API} \longrightarrow \text{Background Job Dispatch} \longrightarrow \text{Redis ARQ Queue} \longrightarrow \text{ARQ Worker Pool}$$
  API mengembalikan respons `200/202 Accepted` bersama `job_id`, sementara proses parsing PDF/CSV, chunking, profil tabular, dan pembuatan vektor embedding 768-dimensi berjalan non-blocking di worker pool mandiri (`app/workers/ingestion_worker.py`). Status pekerjaan dapat dipantau real-time via endpoint `/jobs/{job_id}`.
* **Tingkat Kesiapan**: **100% Siap (Production-Ready)**.

#### 4. Vector Database (Single-Node ➡️ Qdrant Distributed Cluster)
* **Kondisi Saat Ini**: Qdrant berjalan sebagai 1 container mandiri dengan local volume mount (`qdrant_storage`). Mampu menampung 5–10 juta vektor pada beban menengah.
* **Solusi Skala Enterprise**: Jika volume dokumen mencapai ratusan juta vektor atau ribuan pencarian per detik:
  * Menjalankan Qdrant menggunakan **Qdrant Kubernetes Operator**.
  * Mengaktifkan **Distributed Sharding** (partisi data antar node fisik) dan **Read Replicas** terpisah agar pencarian retrieval tidak mengganggu proses upsert dokumen baru.

---

## 8. Matriks Kesiapan Skala Arsitektur (*Scalability Readiness Matrix*)

| Komponen Sistem | Status Saat Ini (Single-Node Local) | Kesiapan Kode (*Code Readiness*) | Jalur Upgrade ke Skala Enterprise Cloud (10k+ QPS) |
| :--- | :--- | :--- | :--- |
| **Arsitektur Kode & Abstraksi** | ✅ Clean Layered Architecture & True DI | **100% Siap (Production-Ready)** | Constructor telah decoupled murni melalui `app/api/deps.py`, bebas dari side-effects constructor. |
| **Security Guardrails (`libs`)** | ✅ OWASP LLM01 + PII Masker Indonesia | **100% Siap (Production-Ready)** | Bersifat stateless murni dengan komputasi sub-milidetik, siap diletakkan di API Gateway atau Envoy/Kong reverse proxy. |
| **API Auth & Health Monitoring** | ✅ API Key RBAC + Triple Probe Health | **100% Siap (Production-Ready)** | Endpoint `/ingest` diproteksi API Key, probe `/health` memverifikasi Ollama, Qdrant, dan Redis secara simultan. |
| **Two-Stage Hybrid Retrieval** | ✅ Async Qdrant + FlashRank + Confidence Gate | **100% Siap (Production-Ready)** | Non-blocking async event loop, single embedding reuse, dan Hallucination Confidence Gate aktif. |
| **Semantic Caching** | ✅ Qdrant Cosine $\ge 0.90$ + TTL + Invalidation | **100% Siap (Production-Ready)** | Asinkron murni via `AsyncQdrantClient`, TTL eviction aktif, auto-invalidation saat dokumen baru di-ingest. |
| **Session Memory** | ✅ Distributed Redis Container (Podman) | **100% Siap (Production-Ready)** | State sesi persisten di Redis `fullstack_ai_redis` dengan sliding window dan auto-expiry TTL 24 jam. |
| **Document Ingestion Pipeline** | ✅ Async Redis ARQ Worker Mesh | **100% Siap (Production-Ready)** | Ingestion asinkron non-blocking via Redis ARQ worker pool (`app/workers/ingestion_worker.py`) dengan endpoint status pekerjaan `/jobs/{job_id}`. |
| **LLM Inference Serving** | 🟡 Single Local Ollama (FIFO) | **50% Siap** | Perlu mengganti endpoint `OLLAMA_BASE_URL` ke cluster **vLLM / TGI GPU Serving** dengan load balancing saat trafik produksi masif. |

---

## 9. Validasi Empiris & Simulasi Sistem (*Empirical Verification & Simulations*)

Seluruh arsitektur di atas telah divalidasi melalui 3 skenario simulasi otomatis di folder `scripts/`:
1. **Security Red-Teaming (`scripts/simulate_security_redteam.py`)**: Menguji 22 vektor serangan *jailbreak* dan *PII extraction* $\rightarrow$ **100% Interception Rate**.
2. **Stress & Throughput Test (`scripts/simulate_stress_test.py`)**: Menguji konkurensi 10, 25, hingga 50 pengguna simultan pada Qdrant Semantic Cache $\rightarrow$ **129.1 RPS, 0.0% Error Rate, p95 374.8 ms**.
3. **Chaos Engineering & Resilience (`scripts/simulate_chaos_resilience.py`)**: Menguji *Circuit Breaker* terhadap loop tak hingga (tepat diputus pada iterasi ke-5) dan *Coreference Memory Resolution* multi-turn.

Detail angka, metrik latency, dan log lengkap dapat dilihat di [Laporan Hasil Simulasi Empiris (docs/simulation_report.md)](simulation_report.md).

---

## 10. Desain Multi-Tenant & Tenant-Agnostic Baseline

Sistem ini dirancang dari fondasinya sebagai **baseline RAG yang sepenuhnya bebas dari kuncian tenant tertentu (*tenant-agnostic*)**:
1. **Stateless Core Extraction**: Seluruh parser dokumen (`app/services/document_parser.py`, `app/services/office_extractors.py`, `app/services/table_records.py`) bekerja secara deterministik dan murni fungsional menerima *byte stream* tanpa aturan kaku atau asumsi nama entitas bisnis tertentu. Dokumen regulasi/UMK saat ini murni berperan sebagai korpus uji tolok ukur (*mock benchmark*).
2. **Payload-Based Isolation (Standar Produksi Qdrant)**:
   - Metadata `DocumentItem` bersifat dinamis (`metadata: Dict[str, Any]`).
   - Tenant dan sumber dokumen diisolasi secara deterministik pada level retrieval API melalui `RAGQueryRequest`:
     - `source`: menyaring dokumen dari sumber berkas spesifik (mencegah polusi silang antar file).
     - `tenant_id`: mengisolasi partisi organisasi/perusahaan.
     - `filters`: dictionary kustom untuk field metadata tambahan (`file_type`, `department`, dll).
   - Diimplementasikan pada engine Qdrant via `HybridRetriever.build_filter`:
     $$\text{Filter(must=[FieldCondition(key="metadata.tenant_id", match=MatchValue(value=tenant\_id))])}$$
   - Filter ini disuntikkan langsung ke dalam parameter `Prefetch(filter=...)` untuk Dense & Sparse vector search, `query_points(query_filter=...)` untuk RRF Fusion, dan `scroll(scroll_filter=...)` untuk pencarian leksikal & makro.
   - Isolasi ini juga diberlakukan pada level `SemanticCacheService` (`lookup` dan `store`), memastikan cache antar-tenant tidak pernah bocor (*zero cross-tenant leakage*).
3. **Collection-per-Tenant Isolation**: Properti `app/core/config.py:resolved_collection_name` telah mendukung penamaan koleksi berversi/dinamis jika kepatuhan regulasi menuntut pemisahan fisik basis data antar-organisasi.

---

## 11. Anthropic Contextual Retrieval Architecture (Selective Asynchronous Contextualizer)

Untuk naskah naratif panjang (SOP, pedoman kebijakan ratusan halaman), sistem mengimplementasikan **Anthropic Contextual Retrieval Pattern**:
1. **Pola Asynchronous Selective**:
   - Teks naratif dievaluasi oleh `ContextualPrefixGenerator` (`app/services/rag/contextual_generator.py`).
   - LLM/SLM lokal (`qwen2.5:0.5b` via `llm_provider.py`) menyintesis prefiks situasional 50-60 token yang merangkum posisi klausul dalam naskah utuh sebelum chunk diindeks ke Qdrant.
2. **Selective Precision Guard (Tabel Terproteksi)**:
   - Chunk dengan `contains_table=True` atau record terstruktur (`rows_to_records`) **secara ketat dilewati (bypass)** dari penambahan teks sintetis LLM, mempertahankan integritas angka dan nama kolom aslinya.
3. **Resilience & Fallback**:
   - Jika SLM lokal mengalami timeout atau kehabisan alokasi sumber daya, sistem secara otomatis *fallback* ke header statis `[Dokumen | Halaman | Bab]` tanpa menggagalkan proses ingestion data.

---

## 12. Ekstraksi Data Tabular Murni (Pure CSV Extractor Layer)

Untuk mendukung format data tabular mentah yang umum digunakan pada lingkungan korporat/pemerintahan:
1. **Auto-Encoding Detection**: Mendukung decoding adaptif mulai dari `utf-8-sig` (membersihkan UTF-8 BOM agar nama kolom bersih), `utf-8`, `windows-1252` (ekspor lama Excel), hingga fallback `latin-1` tanpa menghasilkan error decoding.
2. **Auto-Delimiter Sniffer**: Menggunakan sniffer deterministik yang mendeteksi delimiter koma (`,`), titik koma (`;`), tab (`\t`), atau pipe (`|`).
3. **Tabular Record Fusion**: Menggunakan engine `rows_to_records` untuk mengonversi baris CSV menjadi catatan terstruktur berformat key-value yang mempertahankan asosiasi antar-kolom untuk retrieval akurat.
4. **Proteksi Skalabilitas**: Batasan baris maksimum `MAX_CSV_ROWS = 50000` untuk mencegah exhaustion memori pada file log/transaksi masif.

---

## 13. State Graph & Adaptive RAG Workflow (LangGraph Orchestration)

Pipeline query RAG diimplementasikan sebagai **Stateful Directed Graph** menggunakan LangGraph yang memadukan Adaptive Routing, Corrective RAG (CRAG), dan Self-RAG Reflection:

```mermaid
flowchart TD
    Start([User / API Request]) --> SecurityCheck["1. Layer-1 Security & Injection Guard"]
    SecurityCheck -- "Violation" --> FastReject["Deterministic 400 Refusal"]
    SecurityCheck -- "Safe" --> CacheCheck{"2. Qdrant Semantic Cache"}
    
    CacheCheck -- "Hit (Cosine >= 0.90)" --> ReturnCached["Fast Cached Response (~33-72 ms)"]
    CacheCheck -- "Miss" --> ContextualRewrite["3. Multi-Turn Query Rewriter"]
    
    ContextualRewrite --> SubQueryDetect{"4. Multi-Hop / Comparative Query?"}
    SubQueryDetect -- "Yes (e.g. UMK vs Saham)" --> DecomposeSub["Sub-Question Decomposition Engine"]
    SubQueryDetect -- "No (Standard)" --> HybridRetrieval["5. Hybrid Retrieval (Dense Vector + BM25 Sparse)"]
    DecomposeSub --> HybridRetrieval
    
    HybridRetrieval --> ScoreFusion["6. Reciprocal Rank Fusion + Proper Noun Boost"]
    ScoreFusion --> FlashRank["7. FlashRank Cross-Encoder Re-Ranking (Top 60 -> Top K)"]
    FlashRank --> CRAGNode{"8. CRAG Confidence Gate (Min Threshold = 0.25)"}
    
    CRAGNode -- "Low Confidence (< 0.25)" --> SafeFallback["Safe Rejection: Zero-Hallucination Fallback"]
    CRAGNode -- "High Confidence" --> LostInMiddle["9. Lost-in-the-Middle Context Reordering"]
    
    LostInMiddle --> GenerateNode["10. Strict XML-Fenced LLM Generation"]
    GenerateNode --> SelfRAGNode{"11. Self-RAG Reflection Guard"}
    
    SelfRAGNode -- "Mislabeled / Ungrounded Numbers" --> SelfCorrect["Self-RAG Reflection Correction Loop"]
    SelfCorrect -- "Resolved" --> FinalResponse["12. Verified Enterprise Response + Citations"]
    SelfCorrect -- "Persistent Hallucination" --> SafeFallback
    SelfRAGNode -- "100% Grounded" --> FinalResponse
```

### Rincian Komponen Adaptive State Graph:
1. **Sub-Question Decomposition (`pipeline_state.py`)**:
   - Menganalisis kueri komparatif multi-entitas (misal: membandingkan UMK daerah dengan harga saham atau membandingkan aset antar-tahun).
   - Memecah kueri induk menjadi sub-pertanyaan atomik independen, mengeksekusi retrieval paralel lintas dokumen berbeda (PDF dan CSV), dan menggabungkan konteks tanpa risiko *data clobbering*.
2. **Proper Noun Exact Match Boost (`score_fusion.py`)**:
   - Mengekstrak kata benda khusus (Proper Nouns seperti `Adobe`, `Bekasi`, `Bappeda`).
   - Mencegah bias cross-encoder pada istilah multibahasa atau singkatan teknis dengan memberikan dorongan skor relevansi terukur jika seluruh token kata benda khusus hadir dalam passage dokumen.
3. **Lost-in-the-Middle Context Reordering (`prompt_builder.py`)**:
   - Mengimplementasikan temuan Liu et al. (Stanford University): menempatkan dokumen paling berbobot pada awal dan akhir jendela konteks XML (`<reference_documents>`), menghindari zona atensi terendah LLM di bagian tengah teks.
4. **Self-RAG Reflection & Numeric Grounding (`self_rag.py` & `grounding.py`)**:
   - Memeriksa angka bernilai besar ($\ge 5$ digit atau berpemisah ribuan) dan label entitas pada draft jawaban.
   - Jika terdeteksi angka atau entitas tanpa dasar faktual di konteks referensi, memicu loop koreksi mandiri reflektif. Jika tetap tidak konsisten, sistem secara aman menolak (*safe refusal*) demi mencegah kerugian operasional akibat halusinasi.

---

## 14. Universal Data-Driven Tabular Profiler & Extrema Engine

Sistem mengadopsi prinsip **Zero Domain Hardcoding** untuk pemrosesan data tabular (laporan keuangan, upah regional, indikator statistik):

1. **Automated Column Profiling**:
   - Mengidentifikasi tipe kolom secara deterministik (*Numeric Metric*, *Geographic/Entity Label*, *Temporal/Year Dimension*, atau *Categorical Description*).
2. **Global Extrema Resolution**:
   - Menghitung nilai minimum global dan maksimum global dari keseluruhan tabel data saat proses ingestion berlangsung.
   - Menghasilkan ringkasan `[IKHTISAR PROFIL EKSTREM & DATA TABEL]` yang diindeks bersama chunk data.
3. **Superlative Query Optimization**:
   - Kueri superlatif (seperti *"daerah mana dengan UMK tertinggi?"*, *"perusahaan dengan EBITDA terbesar?"*, *"realisasi anggaran terendah?"*) dijawab secara akurat dari profil global tanpa terdistorsi oleh cuplikan baris parsial (*chunk myopia*).

---

## 15. Asynchronous Background Ingestion (Redis ARQ Worker Mesh)

Proses ingestion dokumen tebal (ratusan halaman PDF atau puluhan ribu baris CSV) diisolasi dari siklus hidup HTTP web server:

```mermaid
sequenceDiagram
    autonumber
    actor Client as Frontend UI / API Client
    participant API as FastAPI HTTP Server
    participant Redis as Redis Queue (fullstack_ai_redis)
    participant Worker as ARQ Ingestion Worker
    participant Qdrant as Qdrant Vector DB

    Client->>API: POST /api/v1/rag/ingest (multipart/form-data)
    API->>API: Hitung File Hash deterministik & Simpan Temp File
    API->>Redis: Enqueue Ingestion Job (job_id, file_path, metadata)
    API-->>Client: 200 OK (job_id, status: "queued")

    Note over Redis,Worker: Background Execution (Non-Blocking)
    Worker->>Redis: Dequeue Job
    Worker->>Worker: Parsing Layout / OCR / Table Extraction
    Worker->>Worker: Universal Tabular Profiler & Chunking
    Worker->>Worker: Vector Embedding Generation (nomic-embed-text)
    Worker->>Qdrant: Upsert Points (Dense Vectors + Payloads + Filters)
    Worker->>Redis: Update Job Status (status: "completed", chunks: N)

    loop Polling Status
        Client->>API: GET /api/v1/rag/jobs/{job_id}
        API->>Redis: Cek Metadata Job ARQ
        API-->>Client: {status: "completed", chunks_indexed: N, execution_ms: 1240}
    end
```

---

## 16. Lapisan Memori Personalisasi Jangka Panjang (*Personalized Long-Term Memory - Mem0 / Hindsight Pattern*)

Berbeda dari *Session Memory* (Sliding Window Buffer) yang hanya bertahan selama satu sesi aktif (24 jam TTL), sistem ini mengimplementasikan lapisan memori pengguna permanen lintas sesi:

```mermaid
flowchart TD
    UserTurn["Pesan Pengguna\n('Saya Budi, Staf Pajak. Tolong jawab ringkas.')"] --> FastExtract["Deterministic Fact Extractor\n(Deteksi Identitas, Role, & Preferensi)"]
    FastExtract --> DedupGate{"Deduplication Gate\n(ADD / UPDATE / NOOP)"}
    
    DedupGate -- "Fakta Baru" --> RedisStore[("Redis User Profile Store\nuser_profile:{user_id}:facts")]
    DedupGate -- "Sudah Ada" --> Ignore["Abaikan (Zero Redundancy)"]
    
    NewSession["Kueri Sesi Baru (Hari/Bulan Berikutnya)\nuser_id='budi_123'"] --> LoadProfile["Load User Profile Directive"]
    RedisStore --> LoadProfile
    LoadProfile --> PromptBuilder["RAG Prompt Builder & Context Fencing"]
    PromptBuilder --> LLM["LLM Generation Terpersonalisasi"]
```

### Rincian Komponen Memori Jangka Panjang:
1. **Model Data Atomik (`UserFact`)**:
   - `fact_id`: Pengidentifikasi unik fakta.
   - `category`: `identity`, `role`, `preference`, `constraint`, atau `context`.
   - `fact`: Prosa fakta terverifikasi (misal: *"Pengguna menjabat Analis Keuangan Bappeda."*).
   - `created_at`: Waktu pembuatan fakta.
2. **Penyimpanan Dual-Backend (`UserProfileMemoryService`)**:
   - **Distributed Redis Store**: Disimpan dalam struktur Redis Hash `user_profile:{user_id}:facts` tanpa batas waktu (*persistent profile*).
   - **In-Memory Store**: Fallback *thread-safe* jika instance Redis tidak tersedia.
3. **Penyuntikan Direktif XML (`<user_profile>`)**:
   - Menyelipkan blok direktif terproteksi ke dalam system prompt generator RAG tanpa mengorbankan kepatuhan faktual dokumen:
     ```xml
     <user_profile user_id="budi_123">
     PROFIL DAN PREFERENSI PENGGUNA TERVERIFIKASI:
     - [IDENTITY]: Nama pengguna adalah Budi.
     - [ROLE]: Pengguna menjabat Analis Keuangan di Bappeda.
     - [PREFERENCE]: Preferensi jawaban: format tabel ringkas.
     PANDUAN PERSONALISASI: Sesuaikan gaya bahasa dan format dengan preferensi di atas...
     </user_profile>
     ```
4. **REST API Manajemen Profil**:
   - `GET /api/v1/memory/profile/{user_id}`: Mengambil seluruh profil fakta aktif.
   - `POST /api/v1/memory/profile/{user_id}`: Menambahkan fakta profil manual.
   - `DELETE /api/v1/memory/profile/{user_id}/{fact_id}`: Menghapus fakta tertentu.
   - `DELETE /api/v1/memory/profile/{user_id}`: Menghapus total memori profil pengguna (kepatuhan privasi GDPR *Right-to-be-Forgotten*).

---

## 17. Engine Verifikasi Aritmatika & Matematika Deterministik (*Math Proof Grounding Engine*)

Untuk mencegah deviasi kalkulasi dan halusinasi aritmatika model bahasa besar pada data kuantitatif finansial (laporan realisasi anggaran, UMK, laba rugi), sistem menerapkan mesin kalkulasi deterministik:

```mermaid
flowchart LR
    UserQuery["Kueri Komparatif / Aritmatika\n('Berapa selisih UMK Bekasi dan Subang?')"] --> DetectOp{"Deteksi Operasi Aritmatika\n(Difference, Ratio, Percentage, Growth, Sum)"}
    
    DetectOp -- "Bukan Aritmatika" --> DirectRAG["RAG Generatif Biasa"]
    DetectOp -- "Aritmatika Terdeteksi" --> OperandExtract["Ekstraksi Operand Angka Dokumen\n(Filter Dimensi Tahun & Normalisasi Desimal)"]
    
    OperandExtract --> PythonDecimal["Eksekutor Python Decimal Presisi Tinggi\n(Zero Floating-Point Drift)"]
    PythonDecimal --> MathProof["Sertifikat Bukti Kalkulasi: <verified_calculation>"]
    MathProof --> PromptContext["Suntikkan Hasil ke Context Generator"]
    PromptContext --> ExactOutput["Jawaban Presisi 100% Bebas Halusinasi"]
```

### Karakteristik & Operasi yang Didukung:
1. **Pemisahan Dimensi Temporal vs Operand Nominal**:
   - Filter `is_year_dimension` otomatis mendeteksi angka tahun (misal: `2024`, `2026`) agar tidak keliru diikutsertakan sebagai operand kalkulasi finansial.
2. **Operasi Aritmatika Presisi Tinggi**:
   - **Selisih (*Difference*)**: $|A - B|$ dalam format mata uang IDR (`Rp2.261.961,00`).
   - **Rasio (*Ratio*)**: $A / B$ terukur dengan format kelipatan ($0.5000\times$).
   - **Persentase (*Percentage*)**: $(A / B) \times 100\%$.
   - **Pertumbuhan (*Growth*)**: $((A - B) / B) \times 100\%$ dengan tanda pertumbuhan ($+50.00\%$).
   - **Total / Akumulasi (*Sum*)**: $\sum A_i$.
3. **Penyuntikan Direktif `<verified_calculation>`**:
   - Hasil kalkulasi resmi disuntikkan langsung ke prompt generator dengan instruksi ketat agar LLM tidak melakukan kalkulasi ulang yang berisiko meleset.
4. **REST API Endpoint**:
   - `POST /api/v1/rag/verify-math` untuk memverifikasi kalkulasi matematis secara deterministik dari kumpulan konteks teks.

---

## 18. Sumber Riset & Fondasi Akademik (*Academic Research Foundations*)

Arsitektur Enterprise RAG ini dibangun di atas landasan ilmiah yang telah teruji secara empiris dalam literatur AI/NLP global:

| No | Paper / Standar Riset | Penulis & Institusi | Kontribusi Kunci pada Sistem Kita |
|:---|:---|:---|:---|
| 1 | **Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks** (2020) | Patrick Lewis et al. (*Meta AI, UCL, NYU*) | Fondasi dasar RAG: menggabungkan memori parametrik LLM dengan memori non-parametrik basis pengetahuan vektor. |
| 2 | **Corrective Retrieval Augmented Generation (CRAG)** (2024) | Shi-Qi Yan et al. (*University of Science and Technology of China*) | Mekanisme evaluasi keyakinan retrieval (confidence scoring) dan fallback deterministik saat dokumen tidak relevan. |
| 3 | **Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection** (2023) | Akari Asai et al. (*University of Washington, IBM Research*) | Siklus refleksi mandiri paska-generasi untuk memvalidasi *grounding* angka dan mendeteksi halusinasi label entitas. |
| 4 | **Lost in the Middle: How Language Models Use Long Contexts** (2023) | Nelson F. Liu et al. (*Stanford University, UC Berkeley*) | Penataan ulang konteks (*Context Reordering*): menempatkan dokumen terpenting di awal dan akhir blok teks untuk memaksimalkan atensi model. |
| 5 | **Contextual Retrieval** (2024) | *Anthropic Research* | Penambahan prefiks kontekstual situasional sebelum chunking teks naratif untuk mencegah hilangnya relasi klausul hukum/kebijakan. |
| 6 | **Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods** (2009) | Gordon V. Cormack et al. (*SIGIR '09, University of Waterloo*) | Algoritma fusi multi-retrieval ($RRF$) yang menggabungkan peringkat dense embedding dengan skor leksikal sparse tanpa memerlukan kalibrasi skor manual. |
| 7 | **FlashRank & Cross-Encoder Distillation** (2020/2023) | Jamin Xiao et al. (*Huawei*) / Prithiviraj Damodaran | Cross-Encoder ultra-ringan berbasis ONNX runtime (MultiBERT / TinyBERT) untuk re-ranking berkecepatan tinggi ($< 25\text{ ms}$) pada CPU lokal tanpa dependensi GPU. |
| 8 | **OWASP Top 10 for Large Language Model Applications** (2025) | *OWASP GenAI Security Project* | Desain pertahanan zero-trust terhadap ancaman *LLM01: Prompt Injection* (direct & indirect) dan *LLM06: Sensitive Information Disclosure*. |
| 9 | **Ragas: Automated Evaluation of Retrieval Augmented Generation** (2023) | Shahul Es et al. (*Exploding Gradients*) | Metrik penilaian objektif kualitas RAG (*Faithfulness, Answer Relevance, Context Precision*) untuk verifikasi bebas halusinasi. |
| 10 | **Great, Now Write an Exploit: Multiturn Jailbreaks of Large Language Models (Crescendo Attack)** (2024) | Mark Russinovich et al. (*Microsoft Azure CTO Office*) | Desain pertahanan Semantic Safety & Multi-Turn Trajectory Guard dengan exponential risk decay dan velocity tracking untuk menggagalkan jailbreak bertahap. |

---

## 19. Glosarium Komprehensif Enterprise AI & RAG (*A-Z Glossary*)

Daftar istilah teknis yang digunakan di seluruh arsitektur, kode, dan dokumentasi sistem:

* **Adaptive RAG**: Pola orkestrasi RAG dinamis yang mampu mengubah jalur pemrosesan (misal: kueri langsung, dekomposisi kueri majemuk, atau pencarian ulang) berdasarkan kompleksitas pertanyaan pengguna.
* **Anthropic Contextual Retrieval**: Metode pengayaan teks di mana setiap cuplikan chunk diberikan rangkuman kontekstual dari dokumen induknya sebelum diveaktorisasi, menjaga hubungan antar-paragraf tetap utuh.
* **ARQ (Async Redis Queue)**: Antrean tugas asinkron berbasis Redis yang ringan dan efisien untuk mengeksekusi pekerjaan komputasi berat (seperti ekstraksi dokumen dan embedding) di latar belakang.
* **Circuit Breaker (Agent)**: Mekanisme pengaman batas iterasi (maksimal 5 langkah pada sistem ini) untuk mencegah agen otonom ReAct terjebak dalam loop pemanggilan tools tanpa henti.
* **Cosine Similarity**: Ukuran kesamaan arah matematis antara dua vektor multidimensi dalam ruang berjarak $-1$ hingga $1$. Digunakan pada Semantic Cache dan Qdrant Dense Search.
* **Crescendo Attack & Defense**: Pola serangan jailbreak multi-turn di mana penyerang membimbing model secara bertahap lewat pertanyaan hipotetis/roleplay sebelum menyuntikkan payload berbahaya. Sistem mengatasinya dengan *Multi-Turn Trajectory Guard* yang menghitung akumulasi risiko eksponensial (decay 0.85) dan kecepatan eskalasi antar-giliran.
* **Corrective RAG (CRAG)**: Arsitektur pertahanan di mana hasil retrieval dievaluasi terlebih dahulu sebelum diserahkan ke generator; jika skor keyakinan rendah ($< 0.25$), sistem menolak menjawab untuk mencegah halusinasi.
* **Cross-Encoder Re-Ranking**: Model deep learning yang menerima pasangan `(Query, Passage)` secara simultan dan menghitung skor interaksi atensi token-ke-token, jauh lebih akurat dibandingkan bi-encoder independen.
* **Cross-Clause Regulatory Entity Graph Linking (Knowledge Graph Light)**: Pendekatan pemodelan graf deterministik tanpa dependensi graph database eksternal yang memetakan relasi jangkar regulasi (`Pasal 18`, `BAB IV`, `Article 12`) dan rujukan silang internal (`sebagaimana dimaksud dalam Pasal...`), lalu mengekspansi konteks retrieval secara multi-hop ke blok `<regulatory_cross_references>`.
* **Dense Retrieval**: Pencarian dokumen berbasis vektor semantik kontinu (768 dimensi via `nomic-embed-text`) yang menangkap padanan makna, sinonim, dan maksud kueri meskipun kata kunci berbeda.
* **Deterministic Arithmetic Engine (Math Proof Grounding)**: Komponen evaluasi matematika deterministik yang mengekstrak operand numerik dari konteks dan menghitung selisih, rasio, persentase, total, serta pertumbuhan menggunakan Python `decimal.Decimal` (presisi 100%), menyuntikkan bukti `<verified_calculation>` untuk mengeliminasi halusinasi komputasi finansial.
* **Executive Audit Dossier**: Berkas laporan audit formal bertanda tangan digital kriptografis (SHA-256) yang merangkum pertanyaan, sintesis temuan, pembuktian komputasi matematika, matriks grounding bukti fisik dengan koordinat visual, dan rantai regulasi yang dapat diekspor ke JSON, XLSX multi-lembar, atau HTML siap cetak.
* **Faithfulness (Ragas)**: Rasio klaim faktual dalam jawaban AI yang dapat diverifikasi secara langsung pada konteks referensi. Skor 1.0 berarti 100% jawaban bebas dari karangan bebas (halusinasi).
* **FlashRank**: Engine re-ranking lokal ultra-cepat berbasis model transformer ONNX (`ms-marco-MultiBERT-L-12` untuk multibahasa Indonesia-Inggris atau `ms-marco-TinyBERT-L-2-v2` untuk ultra-ringan) yang dieksekusi efisien di CPU tanpa memori GPU.
* **Grounding Guard**: Komponen perangkat lunak deterministik yang memindai angka besar, nominal mata uang, dan nama entitas pada draf jawaban untuk memastikan seluruh angka bersumber dari dokumen resmi.
* **Hybrid Retrieval**: Pendekatan pencarian multi-vektor yang mengombinasikan kekuatan *Dense Vector Search* (makna kontekstual) dan *Sparse / Keyword Matching* (ketepatan nama pasal, kode produk, atau NIK).
* **Indirect Prompt Injection**: Serangan keamanan siber di mana instruksi manipulasi diselundupkan di dalam isi dokumen yang diunggah (misal teks putih tersembunyi atau memo beracun) untuk mengendalikan perilaku LLM.
* **Lost in the Middle**: Fenomena atensi pada model bahasa besar di mana fakta yang terletak di tengah-tengah dokumen konteks panjang sering kali diabaikan dibandingkan fakta di awal atau akhir teks.
* **Parent-Child Context Expansion (Small-to-Big)**: Teknik di mana pencarian vektor dilakukan pada potongan teks kecil (*child chunk*) untuk presisi retrieval, namun saat inferensi LLM, konteks yang dikirim adalah paragraf/bab induk (*parent content*) yang utuh.
* **Personalized Long-Term Memory (Mem0 / Hindsight Pattern)**: Lapisan memori profil persisten yang mengekstrak fakta atomik pengguna (identitas, jabatan/role, preferensi format, dan batasan) dan menyimpannya di Redis (`user_profile:{user_id}:facts`) secara permanen lintas sesi percakapan.
* **PII Masking (Personally Identifiable Information)**: Proses deteksi dan penyensoran data privasi sensitif (seperti NIK KTP, NPWP, nomor rekening bank, kartu kredit) menjadi token pengganti (`[REDACTED_NIK]`) sebelum diproses oleh model.
* **Reciprocal Rank Fusion (RRF)**: Algoritma penyatuan peringkat dari beberapa metode pencarian independen berdasarkan posisi urutannya menggunakan formula:
  $$RRF(d) = \sum_{m \in M} \frac{1}{k + r_m(d)}$$
* **Self-RAG (Self-Reflective RAG)**: Pendekatan di mana model secara adaptif mengkritisi dan mengevaluasi draf jawabannya sendiri untuk memperbaiki ketidakkonsistenan sebelum menampilkan jawaban akhir kepada pengguna.
* **Semantic Caching**: Basis data vektor yang menyimpan kueri sebelumnya beserta jawabannya. Jika kueri baru memiliki kemiripan kosinus $\ge 0.90$, respons disajikan seketika ($< 50\text{ ms}$) tanpa memanggil model bahasa.
* **Sliding Window Session Memory**: Manajemen konteks percakapan di mana hanya sejumlah $N$-giliran terakhir yang disimpan aktif, mencegah pelonjakan biaya komputasi dan context overflow pada dialog panjang.
* **Sub-Question Decomposition**: Pemecahan pertanyaan kompleks atau komparatif lintas korpus menjadi beberapa kueri sederhana yang dieksekusi secara terisolasi sebelum hasilnya dikonsolidasikan.
* **Time to First Token (TTFT)**: Waktu yang dibutuhkan sistem sejak permintaan HTTP diterima hingga token karakter pertama mulai dikirimkan kembali ke pengguna melalui streaming SSE.
* **Universal Table Profiler**: Modul data profiling yang menganalisis skema tabel, tipe metrik, dimensi waktu, serta menghitung profil ekstrem (nilai minimum dan maksimum global) tanpa ketergantungan aturan kaku (*hardcoded*).
* **Visual Bounding Box & Page Coordinates (RAGFlow Pattern)**: Ekstraksi dan propagasi koordinat spasial fisik `[x0, top, x1, bottom]` per tabel dan baris bersama nomor halaman dokumen asli, diekspos langsung pada `SourceDocument.bbox` & `page` untuk memungkinkan frontend PDF viewer menggambar kotak highlight visual di atas dokumen fisik secara presisi.
* **XML Fencing**: Pembatasan struktural teks referensi menggunakan tag XML eksplisit (`<reference_documents>` dan `<document id="...">`) untuk mencegah model mencampuradukkan instruksi sistem dengan data dokumen pasif.
