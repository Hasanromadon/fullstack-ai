import re
from typing import Dict

# Regex Pola Identitas & Kependudukan Resmi Indonesia (Standar Dukcapil & DJP)
INDONESIAN_PII_PATTERNS: Dict[str, str] = {
    # 1. NIK KTP (16 Digit):
    # - 2 digit Provinsi (11 s.d. 92)
    # - 2 digit Kab/Kota
    # - 2 digit Kecamatan
    # - 6 digit Tgl Lahir (DDMMYY), wanita +40 pada tanggal (01-31 pria, 41-71 wanita, bulan 01-12)
    # - 4 digit nomor urut unik (0001-9999)
    "NIK": r"\b(?:[1-9][1-9])\d{4}(?:0[1-9]|[12]\d|3[01]|4[1-9]|5\d|6\d|7[01])(?:0[1-9]|1[0-2])\d{2}\d{4}\b",

    # 2. NPWP Format Lama (15 Digit: XX.XXX.XXX.X-XXX.XXX atau unformatted 15 digit angka)
    "NPWP_LEGACY": r"\b\d{2}\.\d{3}\.\d{3}\.\d{1}-\d{3}\.\d{3}\b|\b\d{15}\b",

    # 3. Nomor Telepon Seluler Indonesia (+62 8xx atau 08xx, 10 hingga 13 digit)
    # Mencakup Telkomsel, Indosat Ooredoo, XL Axiata, Smartfren, Tri
    "PHONE_ID": r"(?:\+62|62|0)8[1-9][\d\s\-]{7,12}\b",

    # 4. Nomor BPJS Kesehatan (13 Digit, sering berawalan 000) & BPJS Ketenagakerjaan (11 Digit)
    "BPJS_KESEHATAN": r"\b000\d{10}\b",
    "BPJS_KETENAGAKERJAAN": r"\b[1-9]\d{10}\b",

    # 5. Plat Nomor Kendaraan Bermotor Indonesia (Kode Wilayah 1-2 huruf, 1-4 angka, 1-3 huruf seri)
    # Contoh: B 1234 ABC, D 9999 XYZ, DK 888 AA, AB 123 CD
    "PLAT_KENDARAAN": r"\b(?:[A-Z]{1,2})\s+[1-9]\d{0,3}\s+(?:[A-Z]{1,3})\b",

    # 6. Paspor Republik Indonesia (1 Huruf Kapital diikuti 7 Digit Angka)
    # Contoh: A1234567, B7654321
    "PASPOR_ID": r"\b[A-Z]\d{7}\b",
}
