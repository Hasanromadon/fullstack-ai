# Studi kasus: RAG lokal berbahasa Indonesia dengan model 4B

Ringkasan satu halaman tentang masalah yang dikerjakan, cara hasilnya diukur, apa yang berhasil, dan apa yang tidak.
Angka rinci dan metode ada di [evaluasi.md](evaluasi.md).

## Masalah

Tanya jawab atas dokumen berbahasa Indonesia (regulasi, laporan keuangan, SOP, tabel, pindaian) untuk organisasi yang tidak
boleh mengirim dokumennya ke layanan luar. Batasannya: satu server per organisasi, model kecil (`qwen3.5:4b`, tanpa GPU
khusus), dan jawaban harus bisa ditelusuri ke halaman sumbernya. Jawaban yang salah lebih berbahaya daripada "tidak
ditemukan".

## Pendekatan

- **Parser yang menjaga struktur**: tiap baris tabel menjadi catatan mandiri agar angka tidak lepas dari nama kolomnya;
  halaman dua kolom dibaca kolom demi kolom; halaman pindaian lewat OCR lokal.
- **Retrieval hibrida** (dense + sparse, RRF), lalu reranker cross-encoder dan fusi skor leksikal.
- **Gerbang kepercayaan**: bila bukti lemah, menolak menjawab.
- **Pemeriksa angka (Self-RAG)**: angka di jawaban harus ada di konteks dan tidak tertukar labelnya.
- **Isolasi tenant** pada kunci API, pencarian, dan kuota laju.

## Cara mengukur

Empat set uji kecil (23-28 pertanyaan), dua di antaranya dari dokumen yang belum pernah dilihat saat pengembangan, ditambah
pertanyaan di luar cakupan yang harus ditolak. Satu run per set; selisih 1-2 pertanyaan dianggap noise. Set yang pernah dipakai
untuk menyetel tidak dipakai untuk menyimpulkan perbaikan. Detail dan batasannya ada di [evaluasi.md](evaluasi.md).

| Set | Jawaban benar | Retrieval |
|---|---|---|
| `fresh_sop_pdp` (belum pernah dilihat) | 23/24 | 23/24 |
| `fresh_legal_tax` | 20/23 | 21/23 |
| `old_tuned_gov_edu` (pernah disetel) | 20/23 | 23/23 |
| `heldout_gov_en` (dokumen besar dan sulit) | 12/23 | 19/23 |

Pertanyaan di luar cakupan ditolak 4/4 pada semua set.

## Yang tidak berhasil

Percobaan yang diukur lalu **tidak dipakai**:

- **LLM 27B**: 14/23 dibanding 12/23 pada set tersulit. Selisih dalam noise, jadi ukuran model bukan penyebab utama kegagalan.
- **Embedding bge-m3**: +1 jawaban dan +2 retrieval pada satu set, datar di lainnya, lebih berat, dan memaksa ingest ulang.
- **Parser berbasis tata letak (Docling)**: kehilangan 2 dari 5 jawaban pada satu dokumen dan sekitar 35 kali lebih lambat; parser
  yang ada sudah memuat jawaban pada halaman yang gagal.
- **Ekspansi potongan tetangga**: memperbaiki daftar yang terbelah antar-chunk, tetapi hasilnya campuran pada model 4B.
  Tersedia opsional, mati bawaan.

## Satu bug yang menarik

Sebuah jawaban yang benar dan persis sama dengan dokumen ("USD100.000") ditolak oleh pemeriksa angka. Retrieval-nya benar
(bukti di peringkat 1); penyebabnya ada di verifikasi: PDF memotong kalimat di tengah, sehingga nama entitas ("Bjorka") ada di
baris sebelum angkanya, dan pemeriksa hanya mencari label pada baris yang sama. Perbaikannya membolehkan baris sambungan
kalimat meminjam label dari baris sebelumnya, tanpa melonggarkan baris tabel (yang tetap tidak boleh meminjam label dari
baris lain). Dibuktikan dengan tes yang merah sebelum dan hijau sesudah perbaikan, termasuk tes bahwa entitas karangan tetap
ditolak.

## Kapasitas

Pada Mac Apple M5 16 GB dengan model 4B: satu penanya menghasilkan 0,14 pertanyaan/detik (latensi median 7,4 detik). Empat
penanya bersamaan menghasilkan 0,25 pertanyaan/detik, dengan latensi median 17,2 detik dan akurasi yang sama. Inferensi LLM
adalah antrean yang menjadi sempit. Angka ini hanya berlaku untuk mesin tersebut.

## Keterbatasan

Set uji kecil dan disusun sendiri, belum ada dokumen atau pengguna dari organisasi sebenarnya, belum diuji di Linux dan di
server tanpa GPU, dan belum ditinjau pihak independen. Kesalahan yang tersisa kebanyakan ada di generasi jawaban model kecil,
bukan di retrieval. Langkah berikutnya yang paling berharga adalah mengukur pada dokumen nyata di mesin target.
