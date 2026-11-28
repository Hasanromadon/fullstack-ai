"""Registri Profil & Strategi Industri (Pluggable Industry Profiles).

Memisahkan aturan spesifik industri (hukum, keuangan, SOP, teknis, umum) dari engine inti RAG,
sehingga sistem fleksibel, 100% tenant-agnostic, dan mudah disesuaikan antar sektor industri.
"""

from typing import List, Dict, Optional
from pydantic import BaseModel, Field


class IndustryProfile(BaseModel):
    """Konfigurasi profil industri untuk segmentasi, ekstraksi entitas, dan gaya respons."""
    name: str
    description: str
    chunk_size: int = 750
    chunk_overlap: int = 100
    heading_patterns: List[str] = Field(default_factory=list)
    entity_patterns: List[str] = Field(default_factory=list)
    response_directive: str = "Jawab langsung ke inti dan faktual."


# 1. Definisi Profil Standar Industri

PROFILES: Dict[str, IndustryProfile] = {
    "general": IndustryProfile(
        name="general",
        description="Profil umum enterprise yang tenant-agnostic dan netral domain.",
        chunk_size=750,
        chunk_overlap=100,
        heading_patterns=[
            r'^\s*#{1,6}\s+\S+',
            r'^\s*\d+\.\s+[A-Z].*',
            r'^\s*[A-Z][A-Za-z0-9\s]{2,40}:$',
        ],
        entity_patterns=[
            r'\b[A-Z][a-z0-9]+(?:\s+[A-Z][a-z0-9]+)+\b',
            r'\b[A-Z]{2,}(?:-[0-9A-Z]+)+\b',
        ],
        response_directive="Jawab secara lugas dan objektif.",
    ),
    "legal_regulatory": IndustryProfile(
        name="legal_regulatory",
        description="Profil regulasi pemerintahan, undang-undang, peraturan menteri, dan kontrak legal.",
        chunk_size=850,
        chunk_overlap=120,
        heading_patterns=[
            r'^\s*Pasal\s+[0-9]+[A-Z]?\b',
            r'^\s*BAB\s+[IVXLCDM0-9]+[A-Z]?\b',
            r'^\s*Lampiran\s+[IVXLCDM0-9]+\b',
            r'^\s*Bagian\s+[A-Za-z0-9]+\b',
            r'^\s*Paragraf\s+[0-9]+\b',
        ],
        entity_patterns=[
            r'\b(?:Pasal\s+[0-9]+[A-Z]?|BAB\s+[IVXLCDM0-9]+[A-Z]?|Ayat\s+\([0-9]+\)|Lampiran\s+[IVXLCDM0-9]+)\b',
            r'\b(?:Nomor|No\.)\s+[0-9]+[\w/-]*',
            r'\b(?:UU|PP|Perka|Permen|Kepmen|Perpres)\s+[\w/-]+',
            r'\b[A-Z][a-z0-9]+(?:\s+[A-Z][a-z0-9]+)+\b',
        ],
        response_directive="Untuk dokumen regulasi, sebutkan secara eksplisit nomor pasal, ayat, atau lampiran terkait. Jika memuat batas waktu atau sanksi, sajikan angka pastinya.",
    ),
    "financial_tabular": IndustryProfile(
        name="financial_tabular",
        description="Profil akuntansi, laporan keuangan, neraca, tabel penggajian/UMK, dan anggaran.",
        chunk_size=650,
        chunk_overlap=80,
        heading_patterns=[
            r'^\s*Sheet:\s+.*',
            r'^\s*Tabel\s+[0-9]+.*',
            r'^\s*Laporan\s+[A-Za-z0-9\s]+',
            r'^\s*Kategori:\s+.*',
        ],
        entity_patterns=[
            r'\b(?:Rp|IDR|USD|EUR)\s*[\d.,]+',
            r'\b[\d.,]+%',
            r'\b(?:Anggaran|Pendapatan|Beban|Laba|Rugi|Pajak|Tarif|Total|Saldo)\b',
            r'\b[A-Z][a-z0-9]+(?:\s+[A-Z][a-z0-9]+)+\b',
        ],
        response_directive="Untuk data keuangan dan tabular, pertahankan presisi angka nominal dan format satuan secara akurat tanpa pembulatan sepihak.",
    ),
    "sop_workflow": IndustryProfile(
        name="sop_workflow",
        description="Profil Prosedur Operasional Standar (SOP), alur kerja, swimlane, dan tata kelola tugas.",
        chunk_size=700,
        chunk_overlap=100,
        heading_patterns=[
            r'^\s*(?:Langkah|Tahap|Step|No\.)\s+[0-9]+.*',
            r'^\s*Aktivitas:\s+.*',
            r'^\s*Pelaksana:\s+.*',
            r'^\s*Mutu Baku:\s+.*',
        ],
        entity_patterns=[
            r'\b(?:Pengguna Jasa|Petugas|Verifikator|Kepala|Operator|Satker)\s+[\w\s]{2,25}',
            r'\b(?:Form|Formulir|Bukti|Surat|Invoice|Kuitansi|NTPN|PKK)\s+[\w\s/.-]{2,20}',
            r'\b\d+\s+(?:Menit|Jam|Hari|Detik)\b',
            r'\b[A-Z][a-z0-9]+(?:\s+[A-Z][a-z0-9]+)+\b',
        ],
        response_directive="Untuk prosedur/SOP, urutkan alur kerja secara kronologis (1, 2, 3...), sebutkan peran aktor pelaksana, serta kelengkapan prasyarat dan output-nya.",
    ),
    "technical_engineering": IndustryProfile(
        name="technical_engineering",
        description="Profil dokumentasi arsitektur perangkat lunak, API, protokol jaringan, dan RFC.",
        chunk_size=700,
        chunk_overlap=90,
        heading_patterns=[
            r'^\s*#{1,6}\s+.*',
            r'^\s*(?:GET|POST|PUT|DELETE|PATCH)\s+/\S+',
            r'^\s*RFC\s+[0-9]+.*',
            r'^\s*Section\s+[0-9]+.*',
        ],
        entity_patterns=[
            r'\b(?:GET|POST|PUT|DELETE|PATCH|HTTP|HTTPS|REST|gRPC|SSE|WebSocket)\b',
            r'\b(?:200 OK|201 Created|400 Bad Request|401 Unauthorized|403 Forbidden|404 Not Found|500 Internal Error)\b',
            r'\b[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)+',
        ],
        response_directive="Untuk dokumentasi teknis, sertakan spesifikasi protokol, endpoint, method, dan kode status secara presisi.",
    ),
}


# 2. Registri & Auto-Detection Engine

def get_industry_profile(profile_name: Optional[str] = None) -> IndustryProfile:
    """Mengambil konfigurasi profil industri berdasarkan nama (default: general)."""
    if profile_name and profile_name.lower() in PROFILES:
        return PROFILES[profile_name.lower()]
    return PROFILES["general"]


def register_custom_profile(profile: IndustryProfile) -> None:
    """Mendaftarkan profil industri kustom baru secara dinamis."""
    PROFILES[profile.name.lower()] = profile


def detect_industry_profile(text: str, filename: str = "") -> IndustryProfile:
    """Mendeteksi profil industri yang paling sesuai secara otomatis berdasarkan sinyal konten dan ekstensi berkas."""
    upper = text.upper()
    lower_fn = filename.lower()

    # 1. Sinyal Dokumen Tabular / Keuangan
    if lower_fn.endswith((".xlsx", ".xls", ".csv")) or any(k in upper for k in ["NERACA", "DEBIT", "KREDIT", "ANGGARAN BELANJA", "DAFTAR UMK"]):
        return PROFILES["financial_tabular"]

    # 2. Sinyal Dokumen Regulasi / Hukum
    if any(k in upper for k in ["PERATURAN", "UNDANG-UNDANG", "KEPUTUSAN KEPALA", "LEMBARAN NEGARA", "PASAL 1", "BAB I "]):
        return PROFILES["legal_regulatory"]

    # 3. Sinyal Dokumen SOP / Prosedur Alur Kerja
    if any(k in upper for k in ["SOP", "STANDAR OPERASIONAL PROSEDUR", "MUTU BAKU", "ALUR PROSEDUR", "SWIMLANE"]):
        return PROFILES["sop_workflow"]

    # 4. Sinyal Dokumen Teknis / Rekayasa Software
    if any(k in upper for k in ["API SPECIFICATION", "SWAGGER", "ENDPOINT", "PULL REQUEST", "STATUS CODE 200"]):
        return PROFILES["technical_engineering"]

    return PROFILES["general"]
