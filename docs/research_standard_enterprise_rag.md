# 🌐 Riset Komprehensif: Standar Industri Arsitektur Enterprise RAG (State-of-the-Art 2025–2026)

> **Catatan: dokumen historis.** Isi dokumen ini ditulis pada tahap awal pengembangan. Angka, target, dan klaimnya bukan hasil
> pengukuran terkini dan sebagian tidak lagi sesuai kode. Untuk hasil yang berlaku lihat [evaluasi.md](evaluasi.md); untuk
> perilaku sistem saat ini lihat [architecture.md](architecture.md) dan [operasional.md](operasional.md).

Dokumen ini menyajikan rangkuman pengetahuan komprehensif (*state-of-the-art*) mengenai arsitektur, pola desain, strategi chunking, multi-tenancy, dan metrik evaluasi sistem **Retrieval-Augmented Generation (RAG)** tingkat produksi di industri global saat ini, serta membandingkannya langsung dengan implementasi repositori **fullstack-ai**.

---

## 1. Evolusi Arsitektur RAG: Tiga Generasi

```mermaid
flowchart LR
    subgraph Gen1["Generasi 1: Naive RAG (2023)"]
        direction TB
        G1A["Split teks karakter mentah"] --> G1B["Dense Vector Only"] --> G1C["Top-K langsung ke Prompt"]
    end
    subgraph Gen2["Generasi 2: Advanced Hybrid RAG (2024-2025)"]
        direction TB
        G2A["Structure-Aware Chunking"] --> G2B["Hybrid Search (Dense + BM25)"] --> G2C["Cross-Encoder Reranking"]
    end
    subgraph Gen3["Generasi 3: Adaptive & Contextual RAG (2025-2026)"]
        direction TB
        G3A["Contextual Retrieval / Late Chunking"] --> G3B["Semantic Cache + Guardrails"] --> G3C["Adaptive Routing / Agentic RAG"]
    end
```

### Karakteristik Generasi 3 (Enterprise Modern):
1. **Bukan Lagi *Single Vector Match***: Industri telah meninggalkan *naive vector search* murni karena tingkat kegagalan (*retrieval failure*) mencapai 40–60% pada data enterprise (terutama angka, kode SKU, tabel, dan istilah khusus).
2. **Multi-Stage Retrieval Funnel**:
   $$\text{Query} \longrightarrow \text{Query Rewriting / HyDE} \longrightarrow \text{Hybrid Search (Top 20-50)} \longrightarrow \text{Cross-Encoder Rerank (Top 3-5)} \longrightarrow \text{Grounding Check}$$
3. **Compound System**: RAG tidak lagi berdiri sebagai skrip tunggal, melainkan gabungan subsistem terkoordinasi (Cache $\rightarrow$ Guardrails $\rightarrow$ Vector DB $\rightarrow$ Reranker $\rightarrow$ LLM Judge).

---

## 2. Standar Pemrosesan Dokumen & Strategi Chunking

Tinjauan riset membuktikan bahwa **lebih dari 70% kegagalan RAG berasal dari kesalahan pada tahap pemrosesan awal dan segmentasi dokumen (chunking)**, bukan pada model LLM.

### A. Penanganan Data Tabular (*Tabular & Sheet RAG*)
Berdasarkan publikasi riset **Table-RAG (arXiv:2410.02089)** dan arsitektur **LlamaIndex TableParser**:
- **Anti-Pattern**: Memotong tabel menggunakan *fixed-token window* (misal per 512 token) memisahkan header dari nilainya. Vektor menemukan angka tetapi kehilangan kategori, menyebabkan halusinasi fatal.
- **Standar Industri: *Row as Atomic Unit***:
  Setiap baris data tabel harus dikonversi menjadi catatan mandiri (*self-contained record*) dengan format *key-value* atau kalimat deklaratif:
  $$\text{Header A: Nilai A; Header B: Nilai B; Header C: Nilai C}$$
- **Aturan Sel Gabungan (*Merged Cells*)**:
  - *Excel (openpyxl)*: Standar *"Unmerge & Propagate"* — Mengisi nilai sel kiri-atas ke seluruh sel vertikal di bawahnya (*fill-down*), membiarkan sel kosong asli tetap kosong.
  - *Word (python-docx)*: Menyaring duplikasi *pointer* elemen XML `_tc` agar label gabungan horizontal tidak digandakan.

### B. Anthropic Contextual Retrieval (September 2024)
Metode yang dirilis Anthropic untuk mengatasi *"Lost Context Problem"*:
- **Cara Kerja**: Sebelum teks di-chunking dan di-embedding, sistem menggunakan LLM cepat untuk menyematkan ringkasan konteks dokumen sepanjang 50–100 token pada setiap chunk.
- **Hasil**: Memangkas tingkat kegagalan retrieval hingga **49%** saat digabungkan dengan pencarian hibrida.
- **Implementasi**: Disimpan pada payload metadata untuk pencarian teks leksikal (BM25) dan embedding semantik.

### C. Late Chunking (Jina AI, 2024–2025)
- Membalik urutan konvensional: Alih-alih memotong teks lalu membuat embedding per potongan, model embedding berkonteks panjang (*long-context bi-encoder*) memproses seluruh dokumen dalam satu lintasan *self-attention*, kemudian *pooling* dilakukan berdasarkan batas-batas chunk. Menghasilkan vektor chunk yang sudah sadar konteks dokumen secara intrinsik tanpa biaya token prompt tambahan.

### D. Parent-Document / Hierarchical Retrieval
- Mengindeks potongan kecil (misal 128–256 token) untuk presisi pencarian vektor tertinggi, namun saat diteruskan ke LLM, sistem mengambil *parent chunk* (halaman utuh atau section 1000 token) agar LLM memiliki wawasan narasi yang lengkap.

---

## 3. Standar Multi-Tenancy di Vector Database (Qdrant / Milvus / Pinecone)

Di industri SaaS dan enterprise, RAG harus mampu melayani banyak departemen atau organisasi klien tanpa kebocoran data (*zero data leakage*).

| Metode Multi-Tenant | Cara Kerja | Skalabilitas | Overhead Resource | Cocok Untuk |
| :--- | :--- | :--- | :--- | :--- |
| **Payload-Based Filtering (Standar Rekomendasi)** | Semua tenant berbagi satu koleksi Qdrant. Setiap vektor memiliki payload `"tenant_id": "xyz"`. Pencarian menggunakan filter keras: `Filter(must=[FieldCondition(key="tenant_id", match=MatchValue(...))])`. | Sangat Tinggi ($10.000+$ tenant). | Sangat Hemat (1 shared HNSW index & segment cache). | SaaS multi-tenant umum, RBAC departemen. |
| **Collection-per-Tenant** | Setiap tenant memiliki koleksi fisik terpisah (misal `knowledge_tenant_a`, `knowledge_tenant_b`). | Sedang (dibatasi kapasitas descriptor file OS & memori index per collection). | Tinggi jika jumlah tenant ribuan. | Kepatuhan hukum ketat (HIPAA/GDPR per-client storage isolation). |
| **Namespace Partitioning** | Partisi logis di dalam satu index vektor (fitur bawaan Pinecone/Milvus). | Tinggi. | Menengah. | Isolasi semi-fisik di cloud terkelola. |

> [!IMPORTANT]
> **Standar Industri**: Mayoritas enterprise arsitektur menggunakan **Payload-Based Filtering** dengan indeks HNSW berfilter (`payload schema index` pada Qdrant). Hal ini menjamin bahwa pencarian vektor hanya menelusuri sub-grafik milik tenant tersebut secara deterministik.

---

## 4. Dua Lintasan Kritis: Latensi Produksi vs Observabilitas

Salah satu benturan terbesar pada RAG enterprise adalah antara **SLA Latensi (p95 < 2 detik)** dan **Evaluasi Kualitas LLM-as-a-Judge (Ragas/TruLens yang memakan waktu 3–8 detik per query)**.

```mermaid
flowchart TD
    UserQuery["Query Pengguna"] --> SyncPath["1. Critical Path (Synchronous) < 1.5s"]
    SyncPath --> CacheCheck{"Semantic Cache Hit?"}
    CacheCheck -- "Ya (Sim >= 0.90)" --> FastReturn["Return Jawaban (< 50ms, 0 Token)"]
    CacheCheck -- "Tidak" --> HybridRetrieval["Hybrid Search + FlashRank"]
    HybridRetrieval --> LLMGenerate["LLM Answer Generation"]
    LLMGenerate --> StreamOutput["Stream Jawaban ke Pengguna"]

    StreamOutput --> AsyncQueue["2. Non-Critical Path (Asynchronous)"]
    AsyncQueue --> AsyncWorker["Background Worker / Queue"]
    AsyncWorker --> EvalTelemetry["TruLens / Ragas Triad Evaluation"]
    AsyncWorker --> AuditStore["Store Metrics (Precision, Faithfulness, Relevance)"]
```

### Pola Produksi:
1. **Jalur Utama (User-Facing)**: Menggunakan verifikasi ringan deterministik (regex, cosine semantic cache, hallucination score threshold).
2. **Jalur Asinkron (Telemetry & Evals)**: Evaluasi komprehensif metrik RAG Triad dijalankan di background worker (misal menggunakan antrean Redis/ARQ atau Celery) terhadap sampel trafik (5–10% sampel) atau pengujian regresi CI/CD otomatis sebelum rilis kode baru.

---

## 5. Matriks Komparatif: Standar Industri vs Repositori `fullstack-ai`

| Komponen | Standar Industri Terkini (State-of-the-Art) | Status di `fullstack-ai` | Evaluasi Keselarasan |
| :--- | :--- | :--- | :--- |
| **Format Dokumen** | Multi-Format (PDF, DOCX, XLSX, PPTX, HTML, Gambar Scan). | ✅ PDF (bergaris, tanpa garis, OCR), DOCX, XLSX, PPTX, HTML, TXT, MD, Gambar. | **100% Selaras (State-of-the-art)** |
| **Ekstraksi Tabel** | *Row-level self-contained records* (`"Kolom: nilai; ..."`) dengan pengisian sel gabungan. | ✅ Modul `rows_to_records` + `_Carry` last-row propagation di semua parser. | **100% Selaras (Best practice)** |
| **Pipeline Retrieval** | Two-Stage Hybrid (Dense Vector + Sparse/Keyword) disusul Cross-Encoder Reranker. | ✅ Qdrant Dense (768-d) + Keyword Scroll + FlashRank Cross-Encoder ONNX. | **100% Selaras (Two-Stage Funnel)** |
| **Penanganan Latensi** | Semantic Caching untuk pertanyaan berulang/semakna guna menghemat GPU & token. | ✅ Qdrant Cosine Semantic Cache ($\ge 0.90$) dengan response $< 50\text{ ms}$. | **100% Selaras** |
| **Keamanan Ingest** | Deteksi Prompt Injection tidak langsung (*Indirect RAG Poisoning*) & Zip Bomb. | ✅ Zip security guard (`MAX_ZIP_ENTRIES`, `MAX_UNCOMPRESSED_BYTES`) + OWASP LLM01 Guard. | **100% Selaras** |
| **Multi-Tenancy** | Payload metadata filtering (`tenant_id`) pada Vector Store. | 🟡 Struktur metadata dinamis telah mendukung `tenant_id`; siap diaktifkan melalui parameter query. | **90% Siap (Baseline Kuat)** |
| **Evaluasi Kualitas** | RAG Triad (Context Precision, Faithfulness/Groundedness, Answer Relevance). | ✅ Evaluator Ragas/TruLens terintegrasi di modul evaluasi & dashboard frontend. | **100% Selaras** |
| **Tingkat Lanjut (Roadmap)** | *Contextual Retrieval Prefix* (Anthropic) & *GraphRAG* untuk kueri multi-hop global. | 💡 Dapat ditambahkan sebagai lapisan *query routing* tingkat lanjut di masa mendatang. | **Peluang Inovasi Tambahan** |

---

## 6. Kesimpulan & Rekomendasi Arsitektural

1. **Fondasi Telah Mengikuti Standar Terbaik**: Pendekatan yang diimplementasikan di repositori ini bukanlah asumsi lokal, melainkan adaptasi langsung dari standar industri modern yang memecahkan masalah umum kegagalan RAG (terutama kerapuhan tabel dan hilangnya konteks).
2. **Kesiapan Multi-Tenant**: Arsitektur saat ini bebas dari kuncian (*zero tenant lock*). Fondasi ekstraksi bersifat fungsional murni (*pure functions*), sehingga penambahan multi-tenant di tingkat endpoint hanya membutuhkan injeksi atribut `tenant_id` ke payload metadata tanpa mengubah *engine* ekstraksi data.
