"""Modul panduan kontekstual dinamis (Dynamic Context Guidance Engine).

Menganalisis karakteristik struktural dari chunk dokumen yang diretrieve secara runtime
(prosedural, kuantitatif/tabel, multi-sumber, superlatif) untuk menyusun instruksi reasoning
yang adaptif dan domain-agnostik tanpa hardcoding studi kasus tertentu di system prompt.
"""

import re
from typing import List, Dict, Any, Set


class DynamicContextGuidance:
    """Mesin penyusun panduan kontekstual adaptif berdasarkan sinyal struktural dokumen."""

    _PROCEDURAL_PATTERN = re.compile(
        r"(?:\b(?:langkah|tahap|prosedur|alur|pengajuan|permohonan|verifikasi|approval|persetujuan)\b|^\s*\d+[\.\)])",
        re.IGNORECASE | re.MULTILINE
    )

    _QUANTITATIVE_PATTERN = re.compile(
        r"(?:Rp\s?[\d\.,]+|\b\d+(?:[\.,]\d+)?\s?%|\b(?:tarif|besaran|upah|gaji|plafon|anggaran|tabel)\b)",
        re.IGNORECASE
    )

    _SUPERLATIVE_PATTERN = re.compile(
        r"\b(?:tertinggi|terendah|terbesar|terkecil|paling\s+\w+|maksimum|minimum|selisih|perbandingan)\b",
        re.IGNORECASE
    )

    @classmethod
    def analyze_and_build_guidance(
        cls,
        query: str,
        safe_ranked: List[Dict[str, Any]]
    ) -> str:
        """Menganalisis kueri dan cuplikan dokumen untuk menghasilkan direktif runtime adaptif."""
        if not safe_ranked:
            return ""

        guidance_blocks: List[str] = []

        # 1. Deteksi Multi-Sumber (Anti-Frankenstein Context Isolation)
        sources: Set[str] = set()
        for doc in safe_ranked:
            src = doc.get("meta", {}).get("source")
            if src:
                sources.add(str(src))

        if len(sources) > 1:
            sources_list = ", ".join(sorted(sources))
            guidance_blocks.append(
                f"- PERINGATAN INTEGRITAS MULTI-SUMBER: Dokumen referensi berasal dari {len(sources)} dokumen berbeda ({sources_list}). "
                "Jelaskan ketentuan secara terpisah merujuk pada nama dokumen sumber masing-masing. "
                "DILARANG mencampurkan alur atau syarat dari dua dokumen berbeda ke dalam satu kalimat yang sama."
            )

        # 2. Deteksi Dokumen Prosedural / Alur Tahapan
        has_procedural = any(
            cls._PROCEDURAL_PATTERN.search(doc.get("text", ""))
            for doc in safe_ranked
        )
        if has_procedural:
            guidance_blocks.append(
                "- PANDUAN DOKUMEN PROSEDURAL: Teks referensi memuat tahapan atau alur operasional. "
                "Sajikan langkah-langkah secara kronologis sesuai urutan dokumen. "
                "Bedakan secara tegas antara persyaratan bagi pihak pemohon dengan kualifikasi staf pelaksana."
            )

        # 3. Deteksi Data Kuantitatif & Tabel Angka
        has_quantitative = any(
            cls._QUANTITATIVE_PATTERN.search(doc.get("text", ""))
            for doc in safe_ranked
        )
        if has_quantitative:
            guidance_blocks.append(
                "- PANDUAN DATA KUANTITATIF & TABEL: Teks referensi memuat data numerik, nominal, atau tabel resmi. "
                "Kutip angka dan satuan secara presisi tanpa pembulatan tidak sah. "
                "Sadarilah bahwa cuplikan yang diterima adalah sampel dari dokumen induk, jangan mengasumsikan ketiadaan data lain di luar cuplikan."
            )

        # 4. Deteksi Kueri Superlatif / Komparasi Nilai
        if cls._SUPERLATIVE_PATTERN.search(query):
            guidance_blocks.append(
                "- PANDUAN RESOLUSI SUPERLATIF: Pertanyaan menanyakan nilai ekstrem atau perbandingan. "
                "Prioritaskan bagian ikhtisar tabel atau profil ekstrem jika tersedia di konteks. "
                "Sebutkan nilai masing-masing entitas secara eksplisit sebelum menyatakan perbandingan atau perhitungannya."
            )

        if not guidance_blocks:
            return ""

        formatted_items = "\n".join(guidance_blocks)
        return (
            "<contextual_guidance>\n"
            "DIREKTIF STRUKTURAL ADAPTIF (Disusun dinamis berdasarkan karakteristik dokumen saat ini):\n"
            f"{formatted_items}\n"
            "</contextual_guidance>"
        )
