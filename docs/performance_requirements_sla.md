# 📋 Enterprise AI Performance Requirements & SLA Specification

> **Catatan: dokumen historis.** Isi dokumen ini ditulis pada tahap awal pengembangan. Angka, target, dan klaimnya bukan hasil
> pengukuran terkini dan sebagian tidak lagi sesuai kode. Untuk hasil yang berlaku lihat [evaluasi.md](evaluasi.md); untuk
> perilaku sistem saat ini lihat [architecture.md](architecture.md) dan [operasional.md](operasional.md).

Dokumen ini mendefinisikan standar kebutuhan non-fungsional (*Non-Functional Requirements / NFR*), Service Level Agreement (SLA), dan metrik evaluasi untuk ekosistem Full-Stack AI, RAG, dan Autonomous Agent.

---

## 1. Target Latensi (Responsiveness / SLA)

| Metrik | Deskripsi | Target SLA (p95) | Strategi Arsitektur |
| :--- | :--- | :--- | :--- |
| **TTFT** *(Time to First Token)* | Waktu dari request dikirim hingga token pertama tiba di antarmuka | **< 1.0 – 1.5 detik** *(< 400ms jika cache hit)* | Server-Sent Events (SSE) streaming asinkron, tanpa blocking worker. |
| **Retrieval Latency (RAG)** | Durasi pencarian semantik vektor di Qdrant + FlashRank | **< 200 – 400 ms** | Index HNSW Qdrant + Reranker ONNX lokal teroptimasi. |
| **Total End-to-End Latency** | Waktu selesai seluruh jawaban RAG standar | **< 3.0 – 5.0 detik** | Context window hemat (top-k=2..3), streaming token real-time. |
| **Agentic Workflow Latency** | Durasi multi-step tool calling (Python, SQL, API) | **< 15.0 – 20.0 detik** *(Max 5 iterasi)* | Timeout per langkah (5s), auto-bailout jika terjadi infinite loop. |
| **Ingestion Pipeline** | Kecepatan indexing dokumen PDF / teks | Background Async Job | Diproses di luar request-reply thread (antrean worker). |

---

## 2. Throughput, Konkurensi & Skalabilitas

* **Concurrent Streaming Capacity**: Backend FastAPI + `uvloop` mempertahankan ratusan koneksi streaming SSE terbuka tanpa memblokir CPU.
* **Peak Traffic Handling**: Target minimal 100 concurrent users dengan error rate < 1%.
* **Container Lifecycle**: Podman multi-stage container siap auto-scale secara stateless.

---

## 3. Efisiensi Biaya & Penggunaan Token

* **Context Window Budgeting**: Pembatasan ketat `top_k=2` hingga `top_k=5` untuk mencegah context overflow.
* **Auto-Unload RAM**: Parameter `keep_alive: "2m"` otomatis membebaskan model dari memori saat idle.
* **Strict Schema Outputs**: Memaksa LLM menghasilkan JSON tervalidasi Pydantic v2 agar tidak membuang token untuk kalimat basa-basi.

---

## 4. Kualitas & Akurasi (AI Functional Metrics)

Metrik diukur secara berkala menggunakan framework **Ragas**:

* **Faithfulness / Groundedness**: **100% (Skor 1.0)** pada domain dokumen resmi perusahaan (Zero-Hallucination).
* **Answer Relevancy**: Target **> 0.85** terhadap pertanyaan pengguna.
* **Tool Calling Precision**: **100%** keberhasilan validasi parameter skema fungsi Python.

---

## 5. Keandalan & Ketahanan (Availability & Resilience)

* **Uptime Target**: 99.5% - 99.9% availability.
* **Multi-Model Fallback**: Jika model utama mengalami lonjakan latensi atau timeout > 5 detik, sistem otomatis mengalihkan request ke model cadangan yang lebih ringan secara transparan.
* **Telemetri & Tracing**: Integrasi langsung dengan **LangSmith** dan header standar W3C **`Server-Timing`**.
