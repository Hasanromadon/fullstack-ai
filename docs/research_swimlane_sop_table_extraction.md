# 🔬 Riset & Desain Arsitektur: Ekstraksi Tabel SOP Swimlane & Multi-Tier Hierarchical Tables

> **Catatan: dokumen historis.** Isi dokumen ini ditulis pada tahap awal pengembangan. Angka, target, dan klaimnya bukan hasil
> pengukuran terkini dan sebagian tidak lagi sesuai kode. Untuk hasil yang berlaku lihat [evaluasi.md](evaluasi.md); untuk
> perilaku sistem saat ini lihat [architecture.md](architecture.md) dan [operasional.md](operasional.md).

Dokumen ini memetakan riset mendalam, perbandingan pendekatan industri, dan cetak biru arsitektur (*architectural blueprint*) untuk mengekstrak tabel dokumen SOP alur kerja (PermenPAN-RB No. 35/2012, BPMN, swimlane diagram) dan tabel ber-header bertingkat secara deterministik dan berlatensi rendah.

---

## 1. Identifikasi Masalah & Anatomi Tabel Swimlane

Tabel SOP Administrasi Pemerintahan / Korporasi memiliki 3 karakteristik struktural yang menggagalkan parser OCR teks standar:

```
+-----------------------------------------------------------------------------------------------------------------------+
| No |     AKTIVITAS      |                        PELAKSANA                        |             MUTU BAKU                 |
|    |                    | Petugas | Ka. Subag | Sekretaris | Kadis | Cabdin / UPT | Persyaratan / Perlengkapan | Waktu | Output   |
+----+--------------------+---------+-----------+------------+-------+--------------+----------------------------+-------+----------+
| 1  | Membuat Surat...   |   [ ]-----> < ? > ------> < ? > ----> [ ]        | Surat edaran dari BKD...   | 30 Mnt| Surat... |
| 2  | Menerima surat...  |   [ ]   |           |            |       |              | Surat Permohonan...        | 15 Mnt| Surat... |
+----+--------------------+---------+-----------+------------+-------+--------------+----------------------------+-------+----------+
```

1. **Multi-Tier Hierarchical Header ($N$-Level)**:
   - Baris 1: Kolom induk (`PELAKSANA`, `MUTU BAKU`) dengan `colspan > 1`.
   - Baris 2: Sub-kolom anak (`Petugas`, `Ka. Subag`, `Sekretaris`, `Waktu`, `Output`).
   - *Masalah*: Parser biasa mengabaikan baris 1 atau memperlakukan baris 2 sebagai baris data numerik/teks.
2. **Visual Flowchart Symbols Tanpa Teks (Shape-based Role Indication)**:
   - Pelaksana tugas tidak ditulis sebagai kata, melainkan diwakili oleh **simbol grafis**:
     - Kotak persegi panjang ($\square$) $\rightarrow$ Simbol Tindakan/Proses.
     - Belah ketupat ($\diamond$) $\rightarrow$ Simbol Keputusan/Approval (*Decision Gate: Ya/Tidak*).
     - Garis panah berarah ($\rightarrow$) $\rightarrow$ Delegasi tugas antar-jabatan.
   - *Masalah*: OCR teks hanya mendeteksi huruf/angka, sehingga sel di bawah kolom jabatan terbaca sebagai string kosong `""`. Hubungan *"siapa melakukan apa"* hilang total.
3. **Multi-Line Text Wrapping (Pemisahan Baris Semu)**:
   - Kalimat aktivitas yang panjang membungkus ke baris bawahnya di dalam sel yang sama. Karena ketiadaan garis border bawah yang tegas, layout parser sering menganggapnya sebagai 2 baris tabel berbeda.

---

## 2. Perbandingan Pendekatan Industri

| Kriteria Evaluasi | Pendekatan A: Heavy VLM (GPT-4o / Qwen2-VL) | Pendekatan B: Pure Computer Vision + Spatial Geometric Alignment (Dipilih) |
| :--- | :--- | :--- |
| **Ketergantungan Infrastruktur** | Membutuhkan GPU vRAM besar (16GB+) atau Cloud API eksternal. | **Zero Cloud Dependency & Local-First** (Memanfaatkan OpenCV & NumPy bawaan). |
| **Latensi Pemrosesan** | 2.500 ms – 5.000 ms per halaman. | **< 25 ms per halaman** (100x lebih cepat). |
| **Presisi Nilai & Token Hallucination** | Berisiko halusinasi pada angka menit/jam atau teks klausul kecil. | **100% Deterministik**: Teks OCR asli dipadukan dengan koordinat spasial tanpa re-generasi teks. |
| **Biaya Komputasi (Cost)** | Tinggi (biaya token berulang per halaman). | **Nol (0 Token)** pada fase ekstraksi layout. |
| **Dukungan Multi-Tenant & Privacy** | Data sensitif (SOP internal / data ASN) keluar ke API luar. | **100% On-Premise / Local Privacy**. |

---

## 3. Cetak Biru Solusi: Spatial Hybrid Geometric Engine

```mermaid
flowchart TD
    A["Raw Document Image / PDF Page"] --> B["RuleMap & Cell Grid Detection (OpenCV)"]
    B --> C{"Apakah Header Bertingkat?"}
    C -- "Ya" --> D["Multi-Tier Header Normalizer (table_records.py)"]
    C -- "Tidak" --> E["Standard Header Mapping"]
    
    D --> F["Cell ROI Cropping & Spatial Intersection"]
    E --> F
    
    F --> G["Visual Shape Detector (sop_swimlane_detector.py)"]
    G --> H{"Sel Berisi Simbol Grafis?"}
    H -- "Kontur Kotak" --> I["Isi Sel: '[Aktif/Tindakan]'"]
    H -- "Kontur Belah Ketupat" --> J["Isi Sel: '[Persetujuan/Keputusan]'"]
    H -- "Teks OCR Asli" --> K["Pertahankan Teks Asli"]
    
    I --> L["Row Continuation & Wrapping Merger"]
    J --> L
    K --> L
    
    L --> M["Canonical Self-Contained Record Generation ('rows_to_records')"]
    M --> N["Indexed to Qdrant Vector & Sparse Store"]
```

---

## 4. Tahapan Rinci Implementasi (Enterprise Implementation Plan)

### Tahap 1: Multi-Tier Header Hierarchical Fusion Engine
* **Modul**: `app/services/table_records.py`
* **Logika**:
  - Deteksi dua baris non-numerik berurutan di awal tabel.
  - Forward-fill horizontal pada baris induk (`PELAKSANA` mengisi sel hingga batas `MUTU BAKU`).
  - Bentuk label komposit: `{Induk} - {Anak}` (misal: `PELAKSANA - Petugas`, `MUTU BAKU - Waktu`).

### Tahap 2: Spasial Shape-to-Role Visual Detector
* **Modul**: `app/services/sop_swimlane_detector.py` (Baru)
* **Logika**:
  - Untuk setiap sel kosong yang berada pada kolom pelaksana / swimlane:
    - Ekstrak kontur poligon tertutup menggunakan `cv2.findContours`.
    - Klasifikasi rasio aspek dan bentuk geometri (persegi vs belah ketupat).
    - Jika kontur valid terdeteksi, tandai sel tersebut dengan peran kolom yang bersangkutan.

### Tahap 3: Row Wrap Continuation & Multi-Line Assembly
* **Modul**: `app/services/layout_tables.py` & `table_records.py`
* **Logika**:
  - Identifikasi baris yang tidak memiliki nomor urut dan kolom metriknya kosong.
  - Gabungkan teks aktivitas ke baris sebelumnya secara otomatis.

### Tahap 4: Pengujian E2E & Validasi Regresi Penuh
* **Modul**: `tests/test_sop_swimlane_parser.py` (Baru)
* **Verifikasi**:
  - Menguji langsung gambar `media_1795274869435_44b0f68b.png`.
  - Memverifikasi pertanyaan: *"Siapa pelaksana aktivitas nomor 4?"* $\rightarrow$ Petugas.
  - Menjalankan `.venv/bin/pytest -q` untuk memastikan 251 pengujian yang ada tetap 100% hijau.
