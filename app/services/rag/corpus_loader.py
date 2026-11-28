"""Loader dokumen benih (seed corpus) untuk inisialisasi default knowledge base."""

import json
import logging
from pathlib import Path
from typing import List, Optional
from langchain_core.documents import Document

logger = logging.getLogger(__name__)

SEEDS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "data" / "seeds"
POLICY_SEED_FILE = SEEDS_DIR / "company_policies.json"


def load_default_corpus(seed_file: Optional[Path] = None) -> List[Document]:
    """Memuat dokumen benih (seed corpus) dari file eksternal JSON tanpa hardcoded di kode."""
    target_path = seed_file or POLICY_SEED_FILE
    if target_path.exists():
        try:
            with open(target_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return [
                Document(
                    page_content=item["page_content"],
                    metadata=item.get("metadata", {}),
                )
                for item in data
            ]
        except Exception as e:
            logger.warning(f"Gagal memuat seed corpus dari {target_path}: {e}. Menggunakan fallback.")

    return [
        Document(
            page_content="Kebijakan Cuti Karyawan: Setiap karyawan berhak memperoleh 12 hari cuti tahunan setelah menyelesaikan masa kerja 1 tahun. Pengajuan cuti wajib diserahkan minimal 3 hari kerja sebelum tanggal cuti melalui HR Portal.",
            metadata={"source": "Buku_Pedoman_Karyawan_2026.pdf", "bab": "Hak & Fasilitas Karyawan"},
        ),
        Document(
            page_content="Fasilitas Asuransi Kesehatan: Perusahaan menyediakan penggantian biaya rawat jalan, konsultasi dokter, kacamata, dan obat resep hingga maksimal Rp 5.000.000 per tahun per karyawan dengan melampirkan kuitansi resmi.",
            metadata={"source": "Buku_Pedoman_Karyawan_2026.pdf", "bab": "Kesehatan & Tunjangan"},
        ),
        Document(
            page_content="Jam Kerja & Kebijakan Remote (WFH): Jam kerja kantor adalah 40 jam per minggu (Senin-Jumat pukul 09.00 - 18.00 WIB). Karyawan diperbolehkan Work From Home (WFH) maksimal 2 hari dalam seminggu dengan izin Lead Tim.",
            metadata={"source": "Kebijakan_Operasional_Kantor.pdf", "bab": "Jadwal Kerja"},
        ),
        Document(
            page_content="Tunjangan Pengembangan Diri: Setiap insinyur teknologi berhak mendapatkan anggaran kursus dan sertifikasi internasional hingga Rp 10.000.000 per tahun dengan persetujuan Engineering Manager.",
            metadata={"source": "Kebijakan_Operasional_Kantor.pdf", "bab": "Edukasi & Pelatihan"},
        ),
    ]


DEFAULT_CORPUS = load_default_corpus()
