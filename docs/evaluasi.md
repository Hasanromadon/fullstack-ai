# Evaluasi kualitas

Ringkasan cara kualitas diukur, hasilnya, dan percobaan yang sudah dilakukan. Perintah dan format ada di
[benchmarks/README.md](../benchmarks/README.md). Semua angka berasal dari satu run per set pada satu mesin (Mac Apple M5,
16 GB) dengan `qwen3.5:4b`, `nomic-embed-text`, dan reranker bge-reranker-v2-m3 kecuali disebut lain.

## Cara mengukur

- Set uji (`benchmarks/golden/*.json`) berisi pertanyaan, kunci jawaban pendek, dan pertanyaan di luar cakupan (benar bila
  ditolak). Dokumennya tidak ikut repositori.
- Setiap run meng-ingest dokumen ke koleksi Qdrant sementara bernama unik lalu menghapusnya. Koleksi live dan cache semantik
  tidak disentuh.
- Dua ukuran: **retrieval** (kunci ada di sumber yang dikembalikan) dan **jawaban** (kunci ada di jawaban). Penilai otomatis
  tidak sempurna: jawaban benar dengan ejaan berbeda dari kunci dinilai salah, dan jawaban penolakan yang disertai penjelasan
  tambahan bisa dinilai salah. Baca jawaban pada `--show-failures` sebelum menyimpulkan.
- Pada suhu generasi 0 dan konteks sama, ulangan menghasilkan jawaban yang sama. Model kecil bisa membalik jawaban ketika
  urutan potongan atau satu kalimat prompt berubah, sehingga selisih 1-2 pertanyaan antar versi kode dianggap noise.

## Set uji

| Set | Isi | Peran |
|---|---|---|
| `old_tuned_gov_edu` | UMK, tata tertib, PERKA, perda, laba rugi | Pipeline pernah disetel di sini: uji regresi, bukan generalisasi |
| `heldout_gov_en` | LAKIN, LKPP, IPCC, Stanford, survei LLM | Dokumen besar dan sulit; sudah dilihat berkali-kali |
| `fresh_legal_tax` | KUHP, deck PMK 168, SDSN | Dokumen hukum dan pajak |
| `fresh_sop_pdp` | PermenPAN 35/2012, panduan UU PDP, artikel hukum PDP | Belum pernah dilihat saat pengembangan. Draf dibuat `scripts/generate_golden.py`, disaring oleh pengembang, belum diperiksa pihak lain |

Set yang pernah dipakai untuk memandu perbaikan tidak lagi mengukur generalisasi.

## Hasil terakhir

| Set | Jawaban | Retrieval | Di luar cakupan ditolak |
|---|---|---|---|
| `fresh_sop_pdp` | 23/24 | 23/24 | 4/4 |
| `fresh_legal_tax` | 20/23 | 21/23 | 4/4 |
| `old_tuned_gov_edu` | 20/23 | 23/23 | 4/4 |
| `heldout_gov_en` | 12/23 | 19/23 | 4/4 |

Latensi median 8-12 detik per pertanyaan (sudah termasuk reranker dan pemeriksaan Self-RAG; cache semantik dimatikan saat
benchmark).

### Kapasitas bersamaan

Set `fresh_sop_pdp` (28 pertanyaan), `--concurrency` 1 dan 4:

| Konkurensi | Waktu total | Throughput | Latensi median | Jawaban benar |
|---|---|---|---|---|
| 1 | 197 dtk | 0,14 pertanyaan/dtk | 7,4 dtk | 23/24 |
| 4 | 113 dtk | 0,25 pertanyaan/dtk | 17,2 dtk | 23/24 |

Inferensi LLM adalah antrean yang menjadi sempit; menambah penanya bersamaan terutama memanjangkan waktu tunggu. Angka ini
hanya berlaku untuk mesin pengukur. Server tanpa GPU akan jauh lebih lambat dan perlu diukur sendiri dengan
`scripts/benchmark.py --concurrency N`.

## Percobaan yang tidak dipakai

| Percobaan | Hasil | Keputusan |
|---|---|---|
| LLM 27B (API) pada set held-out | 14/23 dibanding 12/23 | Selisih dalam noise; ukuran model bukan penyebab utama kegagalan |
| Embedding bge-m3 menggantikan nomic | +1 jawaban dan +2 retrieval pada satu set, datar di set lain; lebih lambat dan lebih berat; wajib ingest ulang | Tetap nomic. bge-m3 bisa dipilih lewat `EMBEDDING_MODEL` dan `EMBEDDING_DIMENSION` |
| Ekspansi potongan tetangga setelah gerbang (`NEIGHBOR_EXPAND_TOP`) | Memperbaiki daftar yang terpotong antar-chunk, tetapi hasil campuran pada model 4B | Opsional, mati bawaan |
| Parser berbasis tata letak (Docling) | Kehilangan 2 dari 5 jawaban pada panduan PDP, frasa visi LAKIN hilang di 2 dari 3 halaman, sekitar 35 kali lebih lambat | Tidak dipakai; parser bawaan sudah memuat jawaban pada halaman yang gagal |

## Temuan kegagalan

1. **Daftar yang terbelah antar-chunk**: butir terakhir daftar jatuh ke chunk lain. Ekspansi tetangga membantu sebagian.
2. **Teks infografik tiga kolom**: detektor dua kolom tidak mencakupnya.
3. **Potongan tabel tanpa kata pada pertanyaan** (misalnya "realisasi" tidak ada di barisnya): skor leksikal dan dense
   merugikan potongan itu. Belum ada perbaikan umum yang aman.
4. **Slide dengan teks sedikit** kalah dari potongan artikel yang teksnya banyak pada pool kandidat.
5. **Pemeriksa Self-RAG salah menolak jawaban benar**: PDF memotong kalimat di tengah, sehingga kata label (nama entitas)
   berada di baris sebelum angka. Sudah diperbaiki di `app/services/rag/grounding.py`: baris sambungan kalimat boleh
   meminjam label dari baris sebelumnya, sedangkan baris tabel tidak.
6. **Kesalahan baca model 4B** pada konteks yang sudah benar.

## Yang belum diukur

- Dokumen sungguhan milik mitra (kontrak, SOP internal, manual teknis). Semua set di atas berasal dari dokumen publik.
- Perilaku di Linux dan pada server tanpa GPU.
- Set uji dengan jumlah pertanyaan yang cukup untuk kesimpulan statistik; set sekarang 23-28 pertanyaan.
