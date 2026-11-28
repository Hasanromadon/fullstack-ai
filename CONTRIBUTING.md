# Berkontribusi

Issue dan pull request diterima.

## Menyiapkan lingkungan

Lihat bagian *Mulai cepat* di [README](README.md). Untuk tes penuh Anda butuh Qdrant, Redis, dan Ollama yang hidup:

```bash
.venv/bin/pytest -q
```

Tanpa layanan itu (seperti di CI), jalankan subset yang berdiri sendiri:

```bash
RAG_OFFLINE_TESTS=1 .venv/bin/pytest -q
```

Tes baru yang memanggil Qdrant, Redis, atau Ollama harus ditambahkan ke `tests/requires_services.txt` agar CI tidak gagal.
Frontend: `cd frontend && pnpm install && pnpm lint && pnpm build`.

## Aturan perubahan

- Perubahan pada retrieval, skor, gerbang kepercayaan, atau parser harus disertai hasil benchmark pada set yang belum
  dipakai untuk menyetel (lihat [benchmarks/README.md](benchmarks/README.md)). Selisih 1-2 pertanyaan pada set kecil adalah
  noise: laporkan angkanya apa adanya, termasuk bila perubahan tidak membantu.
- Perbaikan bug sebaiknya disertai tes yang gagal sebelum perbaikan dan lulus sesudahnya.
- Jangan menambahkan dokumen yang hak redistribusinya tidak jelas ke repositori.
- Komentar dan dokumentasi berbahasa Indonesia; tulis singkat dan faktual.
