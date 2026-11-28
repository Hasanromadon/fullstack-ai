# local-rag-id

[![CI](https://github.com/Hasanromadon/local-rag-id/actions/workflows/ci.yml/badge.svg)](https://github.com/Hasanromadon/local-rag-id/actions/workflows/ci.yml)

![Demo: pertanyaan pertama diproses penuh, parafrasenya dijawab dari cache semantik](docs/demo.gif)

*Demo dipercepat 1,5 kali, memakai dokumen contoh bawaan. Pertanyaan pertama diproses penuh (5,4 detik); parafrasenya dijawab dari cache semantik dalam 10 ms. Jawaban selalu menyertakan rujukan halaman.*

RAG (retrieval-augmented generation) berbahasa Indonesia yang berjalan lokal, ditujukan untuk model kecil
(bawaan: `qwen3.5:4b` lewat Ollama). Pengguna mengunggah dokumen (PDF, Office, gambar, CSV), lalu bertanya; jawaban
harus berpijak pada dokumen, disertai rujukan halaman, dan ditolak bila bukti tidak cukup.

Dirancang untuk pola satu server per organisasi: data, indeks, dan model tetap di server itu. Semua komponen utama
(LLM, embedding, reranker, OCR, vector DB) bisa berjalan tanpa layanan cloud; LLM API yang kompatibel dengan OpenAI
tersedia sebagai opsi, bukan keharusan.

## Status

Proyek aktif dan dipakai dalam eksperimen, belum diuji pada beban produksi nyata. Hal yang perlu diketahui sebelum
memakainya:

- Akurasi diukur pada set uji kecil (23-28 pertanyaan per set, satu run). Selisih 1-2 pertanyaan adalah noise. Lihat
  [Hasil terukur](#hasil-terukur) dan [docs/evaluasi.md](docs/evaluasi.md).
- Model 4B kadang salah membaca konteks yang sudah benar. Retrieval lebih andal daripada generasi jawaban.
- Pengujian dilakukan di macOS (Apple Silicon). Validasi di Linux belum dilakukan.
- Dokumen pada folder `docs/` yang berupa laporan riset atau simulasi bersifat historis; angkanya bukan hasil
  pengukuran terkini. Sumber yang berlaku ada di bagian dokumentasi di bawah.

## Fitur

- **Ingest berbagai format**: PDF (teks, tabel bergaris dan tanpa garis, dua kolom, halaman hasil pindai via OCR lokal),
  DOCX, XLSX, PPTX, HTML, CSV, gambar, Markdown, TXT. Tiap baris tabel menjadi catatan mandiri agar angka tidak terlepas
  dari nama kolomnya. Ingest berjalan di worker ARQ terpisah.
- **Retrieval hibrida**: vektor dense + sparse digabung dengan Reciprocal Rank Fusion, lalu reranking cross-encoder
  (bge-reranker-v2-m3 ONNX, atau FlashRank sebagai bawaan tanpa unduhan) dan fusi skor leksikal.
- **Gerbang kepercayaan (CRAG)**: bila bukti lemah, sistem menolak dengan "informasi tidak ditemukan" alih-alih menebak.
  Pemeriksaan Self-RAG memastikan angka di jawaban ada di konteks dan tidak tertukar labelnya.
- **Sitasi dan koordinat**: setiap sumber membawa nomor halaman dan kotak pembatas (`bbox`) untuk disorot di penampil PDF.
- **Multi-tenant**: kunci API terikat tenant; dokumen, pencarian, dan kuota laju dipisah per tenant.
- **Cache semantik** (Qdrant) dan **memori percakapan** multi-turn (Redis) untuk penyelesaian kata ganti.
- **Guardrail** (`libs/enterprise_guardrails`): deteksi prompt injection (langsung maupun tidak langsung lewat dokumen),
  eskalasi bertahap lintas giliran, dan penyamaran data pribadi Indonesia (NIK, NPWP, BPJS, nomor ponsel, dan sejenisnya).
- **Agen ReAct** sederhana dengan batas iterasi, ekspor berkas audit (JSON/XLSX/HTML), dan antarmuka web (React) yang
  disajikan langsung oleh API bila `frontend/dist` dibangun.
- **Operasional**: pembatas laju, backup/restore terjadwal, pemeriksaan kesiapan (`scripts/preflight.py`), dan harness
  benchmark yang bisa diulang.

## Arsitektur singkat

```
Unggah berkas ──> parser (tata letak, tabel, OCR) ──> chunk + metadata ──> Qdrant (dense + sparse)
                                                                              │
Pertanyaan ──> guardrail ──> cache semantik ──> retrieval hibrida ──> reranker + fusi skor
                                                                              │
                         jawaban + sitasi <── LLM <── gerbang kepercayaan <───┘
```

Rincian modul ada di [docs/architecture.md](docs/architecture.md) dan [docs/ingestion-pipeline.md](docs/ingestion-pipeline.md).

## Hasil terukur

Model `qwen3.5:4b` lokal, embedding `nomic-embed-text`, reranker bge-reranker-v2-m3, Mac Apple M5 16 GB, satu run per set.
Penilai otomatis tidak sempurna (parafrase benar bisa dinilai salah), jadi baca sebagai indikasi.

| Set uji | Jawaban benar | Retrieval | Catatan |
|---|---|---|---|
| `fresh_sop_pdp` | 23/24 | 23/24 | Dokumen yang belum pernah dilihat saat pengembangan; draf otomatis yang disaring, belum diperiksa manusia |
| `fresh_legal_tax` | 20/23 | 21/23 | KUHP, deck PMK 168, laporan SDSN |
| `old_tuned_gov_edu` | 20/23 | 23/23 | Pipeline pernah disetel pada set ini, jadi bukan ukuran generalisasi |
| `heldout_gov_en` | 12/23 | 19/23 | Dokumen besar dan sulit (LAKIN, LKPP, IPCC, Stanford, survei LLM) |

Pertanyaan di luar cakupan ditolak dengan benar pada semua set (4/4 pada set terbaru). Latensi median sekitar 8-12 detik
per pertanyaan pada konfigurasi di atas. Dengan 4 pertanyaan bersamaan, throughput naik sekitar 1,8 kali dan latensi
median menjadi sekitar 17 detik. Angka kapasitas hanya berlaku untuk mesin pengukur.

Beberapa hal yang sudah dicoba dan **tidak** dipakai karena tidak terbukti membantu: model 27B (selisih dalam noise),
embedding bge-m3 (marginal, lebih berat), ekspansi potongan tetangga (hasil campuran, tersedia opsional), dan parser
berbasis tata letak Docling. Detailnya ada di [docs/evaluasi.md](docs/evaluasi.md).

## Mulai cepat

### Prasyarat

- Python 3.11
- [Ollama](https://ollama.com/) di port 11434
- Qdrant dan Redis (disediakan oleh `compose.yaml`, lewat Podman atau Docker)
- RAM 16 GB disarankan; reranker bge menambah sekitar 0,6 GB

### Langkah

```bash
# 1. Model
ollama pull qwen3.5:4b
ollama pull nomic-embed-text

# 2. Dependensi
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3. Konfigurasi: salin contoh lalu isi API_KEY
cp .env.example .env

# 4. (Disarankan) reranker bge, lalu atur RERANKER_BACKEND=bge_onnx dan RERANKER_ONNX_DIR di .env
.venv/bin/python scripts/fetch_reranker.py data/models/bge-reranker-v2-m3

# 5. Qdrant dan Redis
podman compose up -d qdrant redis        # atau: docker compose up -d qdrant redis

# 6. Periksa kesiapan, lalu jalankan
.venv/bin/python scripts/preflight.py
.venv/bin/uvicorn app.main:app --port 8000
```

Dokumentasi interaktif API ada di `http://localhost:8000/docs`. Untuk menjalankan seluruh stack (API dan worker ingest)
di kontainer: `podman compose up -d`. Panduan pemasangan, backup, dan pemeliharaan satu server ada di
[docs/operasional.md](docs/operasional.md).

### Contoh pemakaian

Format yang didukung unggahan: PDF, DOCX, XLSX, PPTX, HTML, CSV, PNG/JPG/WebP/TIFF/BMP, Markdown, TXT.

```bash
# Unggah dokumen (diproses di latar belakang)
curl -X POST localhost:8000/api/v1/rag/ingest/file \
  -H "X-API-Key: $API_KEY" -F "file=@dokumen.pdf" -F "tenant_id=perusahaan-a"

# Cek status job
curl -H "X-API-Key: $API_KEY" localhost:8000/api/v1/rag/ingest/jobs/<job_id>

# Daftar dokumen terindeks (kunci admin tanpa tenant_id melihat semua tenant) dan hapus satu dokumen
curl -H "X-API-Key: $API_KEY" "localhost:8000/api/v1/rag/documents?tenant_id=perusahaan-a"
curl -X DELETE -H "X-API-Key: $API_KEY" "localhost:8000/api/v1/rag/documents?source=dokumen.pdf&tenant_id=perusahaan-a"

# Tanya
curl -X POST localhost:8000/api/v1/rag/query \
  -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{"question": "Berapa lama kurun waktu evaluasi SOP?", "top_k": 3, "tenant_id": "perusahaan-a"}'
```

Bila `API_KEY` dan `API_KEYS` kosong, API terbuka tanpa autentikasi: gunakan hanya untuk pengembangan lokal.
Kunci terikat tenant diatur lewat `API_KEYS` (lihat `.env.example`).

### Antarmuka web

```bash
cd frontend && pnpm install && pnpm build   # menghasilkan frontend/dist
```

API menyajikan `frontend/dist` di `/` bila folder itu ada. Untuk pengembangan: `pnpm dev`.

## Konfigurasi

Semua pengaturan ada di `app/core/config.py` dan dapat diubah lewat variabel lingkungan atau `.env`. Yang paling sering
disentuh:

| Variabel | Fungsi |
|---|---|
| `LLM_PROVIDER`, `DEFAULT_MODEL`, `LLM_BASE_URL`, `LLM_API_KEY` | Ollama lokal (bawaan) atau API kompatibel OpenAI |
| `EMBEDDING_MODEL`, `EMBEDDING_DIMENSION` | Mengganti embedding memakai koleksi Qdrant terpisah; dokumen perlu di-ingest ulang |
| `RERANKER_BACKEND`, `RERANKER_ONNX_DIR` | `flashrank` (bawaan) atau `bge_onnx` (lebih akurat, perlu unduhan) |
| `API_KEY`, `API_KEYS` | Kunci admin dan kunci per tenant |
| `MIN_RAG_CONFIDENCE_THRESHOLD`, `CRAG_LOWER_THRESHOLD` | Ambang gerbang kepercayaan; kalibrasi per korpus |
| `NEIGHBOR_EXPAND_TOP` | Ekspansi potongan tetangga (mati bawaan) |
| `RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_AI_PER_MINUTE` | Kuota permintaan |

Bila `LLM_PROVIDER=openai_compatible`, potongan dokumen dikirim ke penyedia itu. Pakai hanya bila kebijakan data Anda
mengizinkannya.

## Pengujian dan benchmark

```bash
.venv/bin/pytest -q          # butuh Qdrant, Redis, dan Ollama yang hidup; penuh sekitar 2-3 menit
RAG_OFFLINE_TESTS=1 .venv/bin/pytest -q   # tanpa layanan (yang dijalankan CI): melewati tes di tests/requires_services.txt
```

Benchmark kualitas yang bisa diulang (memakai koleksi sementara, tidak menyentuh data live):

```bash
.venv/bin/python scripts/benchmark.py --golden benchmarks/golden/fresh_sop_pdp.json --docs /folder/dokumen --show-failures
```

Dokumen uji tidak disertakan karena hak redistribusi; cara menyusun set baru ada di
[benchmarks/README.md](benchmarks/README.md).

## Dokumentasi

| Dokumen | Isi |
|---|---|
| [docs/operasional.md](docs/operasional.md) | Pemasangan, backup/restore, kalibrasi gerbang, pemantauan |
| [docs/architecture.md](docs/architecture.md) | Arsitektur dan alur request |
| [docs/ingestion-pipeline.md](docs/ingestion-pipeline.md) | Ekstraksi PDF, tabel, dan OCR |
| [docs/studi-kasus.md](docs/studi-kasus.md) | Ringkasan satu halaman: masalah, hasil, dan apa yang tidak berhasil |
| [docs/evaluasi.md](docs/evaluasi.md) | Metode dan hasil evaluasi, termasuk percobaan yang gagal |
| [benchmarks/README.md](benchmarks/README.md) | Menjalankan dan menyusun benchmark |

Dokumen riset dan laporan lain di `docs/` (jurnal rekayasa, riset standar industri, matriks kasus, simulasi, SLA) adalah
catatan historis; beberapa angkanya berasal dari simulasi atau target, bukan pengukuran terkini.

## Struktur proyek

```
app/         API (FastAPI), layanan RAG, parser, worker ingest
libs/        guardrail mandiri (injeksi, PII)
frontend/    antarmuka React + Vite
scripts/     benchmark, backup/restore, preflight, utilitas evaluasi
benchmarks/  set uji (golden) dan hasil
deploy/      unit systemd dan launchd
docs/        dokumentasi
tests/       suite pengujian
```

## Keamanan

Kunci API, isolasi tenant, pembatas laju, dan guardrail ada, tetapi belum ditinjau oleh pihak independen. Jangan membuka
layanan ke internet tanpa reverse proxy, TLS, dan `API_KEY` terisi. Laporkan kerentanan secara privat kepada pemilik
repositori, bukan lewat issue publik.

## Kontribusi

Issue dan pull request diterima. Sebelum mengirim perubahan pada retrieval, skor, atau parser, jalankan benchmark pada
set yang belum dipakai untuk menyetel dan sertakan hasilnya; selisih 1-2 pertanyaan pada set kecil adalah noise.

## Tentang proyek

Proyek ini diprakarsai oleh Hasan Romadon untuk kebutuhan tanya jawab dokumen berbahasa Indonesia yang berjalan lokal.
Dikembangkan dengan bantuan asisten AI; arah, keputusan, dan peninjauan ada pada penulis.

## Lisensi

MIT. Lihat [LICENSE](LICENSE).
