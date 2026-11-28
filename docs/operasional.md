# Operasional satu server (satu perusahaan mitra)

Panduan singkat memasang, memeriksa, dan memelihara satu deployment. Semua perintah dari folder proyek.

## 1. Setup pertama
1. `cp .env.example .env`, isi `API_KEY` (atau `API_KEYS` untuk kunci per tenant), dan atur `RERANKER_BACKEND`.
2. Tarik model: `ollama pull qwen3.5:4b && ollama pull nomic-embed-text`.
3. (Opsional, lebih akurat) reranker bge: `.venv/bin/python scripts/fetch_reranker.py data/models/bge-reranker-v2-m3`, lalu
   `RERANKER_BACKEND=bge_onnx` dan `RERANKER_ONNX_DIR=<path absolut>` di `.env`.
4. Jalankan stack: `podman compose up -d`.
5. Periksa: `.venv/bin/python scripts/preflight.py` (kode keluar 1 bila ada yang GAGAL).

## 2. Backup dan pemulihan
- Backup: `.venv/bin/python scripts/backup.py` menghasilkan `backups/<waktu>/` berisi snapshot Qdrant, dump Redis, file data, dan
  `manifest.json` (sha256). Menyimpan 7 backup terakhir (`--keep`). `semantic_cache` tidak dibackup (cache).
- Jadwal harian: systemd `deploy/systemd/fullstack-ai-backup.{service,timer}` (Linux) atau
  `deploy/launchd/com.fullstackai.backup.plist` (macOS). Ganti `/opt/fullstack-ai` dengan path proyek.
- Salin folder `backups/` ke disk/lokasi lain secara berkala; backup di disk yang sama tidak melindungi dari disk rusak.
- Pulihkan koleksi: `.venv/bin/python scripts/restore.py backups/<waktu>`. Koleksi yang sudah ada tidak ditimpa tanpa
  `--overwrite`; uji pemulihan ke nama lain dengan `--as <nama>`. Checksum diverifikasi sebelum unggah.
- Redis dipulihkan manual (lihat instruksi yang dicetak restore.py): AOF didahulukan daripada dump saat start.
- Latih pemulihan sekali per server sebelum dianggap aman.

## 3. Layanan otomatis setelah reboot
- Linux: `deploy/systemd/fullstack-ai.service` (compose naik saat boot). Podman rootless perlu `loginctl enable-linger <user>`.
- macOS: `deploy/launchd/com.fullstackai.api.plist` untuk API (KeepAlive), dengan Qdrant/Redis tetap lewat compose.
- Ganti `/opt/fullstack-ai` dengan path proyek. Unit systemd belum diuji di mesin pengembangan (macOS).

## 4. Onboarding dokumen mitra
- Upload dokumen lewat API/frontend. Dokumen di-ingest ke koleksi tenant; hapus dengan
  `DELETE /api/v1/rag/documents?source=<nama-file>` (cache jawaban dari dokumen itu ikut dibersihkan).
- Pakai nilai ambang bawaan. Bila jawaban sering ditolak padahal datanya ada (atau sering menjawab di luar dokumen),
  kalibrasi: `scripts/calibrate_gate.py <folder_dokumen> <pertanyaan.json> --show-failures` (minimal ±25 pertanyaan berlabel).

## 5. Memantau
- `GET /api/v1/rag/metrics` (kunci admin): `refusal_rate` (naik tajam = ambang terlalu ketat atau dokumen kurang),
  `avg_retrieval_ms`/`avg_rerank_ms`/`avg_llm_ms`, `audit_corrections`, `stream_queries`.
- Beban: pada uji, 16 permintaan paralel selesai tanpa error (terlama 35 dtk); latensi naik ±3 dtk per permintaan antre.

## 6. Pengaturan yang perlu disesuaikan per server
Nilai di bawah terukur pada satu mesin (Mac, CPU saja, model qwen3.5:4b); di perangkat keras lain latensinya belum diukur.
Ukur dengan `scripts/benchmark.py` (lihat `benchmarks/README.md`) sebelum mengubah bawaan untuk satu mitra.

| Pengaturan | Bawaan | Pengaruh |
|---|---|---|
| `HYBRID_DENSE_CANDIDATES`, `HYBRID_SPARSE_CANDIDATES` | 50 | Kolam kandidat sebelum rerank. 20 → 50 menambah sekitar 2 detik rerank per pertanyaan di CPU tetapi memulihkan sekitar 2-3 dari 23 pertanyaan pada dokumen yang belum dituning. Turunkan di server lemah, naikkan `candidate_k` permintaan hanya bersama keduanya (kolam tidak lebih besar dari prefetch tiap cabang) |
| `MAX_UPLOAD_MB` | 10 | Batas ukuran satu berkas. Laporan resmi bisa 30 MB atau lebih; seluruh isi berkas dibaca ke memori, jadi naikkan sesuai RAM |
| `NEIGHBOR_EXPAND_TOP` | 0 (mati) | Tambahkan potongan sebelum/sesudah N hasil teratas agar daftar atau klausul yang terbelah di batas potongan terbaca utuh. Pada model 4B hasil benchmark campuran dan latensi naik 2-3 detik; nyalakan (mis. 2) hanya di server bermodel lebih besar, lalu ukur dengan `scripts/benchmark.py` |
| `LLM_PROVIDER` / `DEFAULT_MODEL` | ollama / qwen3.5:4b | `openai_compatible` menghubungkan ke vLLM di server GPU atau API hosted lewat `LLM_BASE_URL`. Prompt disetel untuk model 4B: jalankan benchmark ulang setelah mengganti model |
| `RERANKER_BACKEND` | bge_onnx | Bagian paling lambat di CPU; GPU atau reranker yang lebih ringan adalah tuas latensi terbesar |

Setelah memperbarui kode, periksa `scripts/preflight.py`: peringatan "skema indeks" berarti sebagian potongan di koleksi dibuat
sebelum field baru ada (mis. pencarian "Pasal N" tidak aktif untuknya). Backup dulu (`scripts/backup.py`), lalu
`scripts/backfill_index.py --collection <nama>` (dry-run), lalu ulangi dengan `--apply --allow-live` untuk koleksi live.

## Memilih LLM
- Bawaan: Ollama lokal (`LLM_PROVIDER=ollama`, `DEFAULT_MODEL=qwen3.5:4b`). Seluruh data tetap di server.
- Opsi API yang kompatibel dengan OpenAI: `LLM_PROVIDER=openai_compatible`, `LLM_BASE_URL`, `LLM_API_KEY`, `DEFAULT_MODEL`.
  Potongan dokumen dikirim ke penyedia itu; pakai hanya bila kebijakan data mitra mengizinkannya. Embedding, reranker, dan
  ingest tetap berjalan lokal. Simpan kunci hanya di `.env` (tidak ikut git), dan cabut kunci yang pernah terpapar.
- Pengukuran model 27B tidak menunjukkan keunggulan yang melampaui noise pada set kita ([evaluasi.md](evaluasi.md)).

## Mengukur kapasitas
`scripts/benchmark.py --concurrency N` mengajukan N pertanyaan bersamaan pada koleksi sementara dan mencetak throughput.
Jalankan di mesin yang sama dengan produksi; angka dari mesin lain tidak dapat dipindahkan. Pada Mac M5 16 GB dengan 4B,
konkurensi 4 memberi sekitar 1,8 kali throughput dengan latensi median sekitar 2,3 kali lebih lama.

## Memilih embedding
Bawaan `nomic-embed-text` (768 dimensi). Mengganti model atau dimensi (`EMBEDDING_MODEL`, `EMBEDDING_DIMENSION`) memakai
koleksi Qdrant bernama berbeda, sehingga dokumen harus di-ingest ulang. bge-m3 pernah diukur dan tidak memberi keunggulan yang
jelas pada set kita.

## Cache semantik dan nama koleksi
Cache semantik mengikuti koleksi dokumen: dengan `QDRANT_COLLECTION` bawaan (`enterprise_knowledge`) cache bernama
`semantic_cache`; dengan koleksi lain, cache bernama `semantic_cache_<nama_koleksi>`, dan versi embedding non-bawaan ikut
ditambahkan ke namanya. Jawaban cache satu koleksi tidak pernah dipakai koleksi lain, sehingga server uji pada koleksi sementara
tidak menyentuh cache produksi. Mengganti `QDRANT_COLLECTION` pada deployment yang sudah berjalan berarti mulai dengan cache
kosong (cache otomatis dibangun ulang).

## Status layanan dan worker ingest
`GET /api/v1/health` menentukan status dari Ollama, Qdrant, dan Redis. Ia juga melaporkan `worker_connected` (denyut worker ARQ di
Redis, diperbarui tiap 20 detik) sebagai informasi saja: worker yang mati **tidak** membuat health menjadi 503, karena kueri tetap
berjalan, tetapi unggahan berkas tidak akan diproses. Antarmuka web menampilkan "Perlu perhatian" bila worker mati.
