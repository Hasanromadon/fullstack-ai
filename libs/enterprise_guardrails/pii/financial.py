from typing import Dict

FINANCIAL_PII_PATTERNS: Dict[str, str] = {
    # 1. Kartu Kredit Internasional (Visa 4xxx, Mastercard 5xxx, Amex 3xxx, JCB 35xx) dengan pemisah spasi/dash
    "CREDIT_CARD": r"\b(?:4[0-9]{12}(?:[0-9]{3})?|5[1-5][0-9]{14}|3[47][0-9]{13}|35\d{14})\b|\b(?:\d{4}[-\s]){3}\d{4}\b",

    # 2. Rekening Bank Populer di Indonesia (berdasarkan label kontekstual atau pola rekening terstruktur)
    # BCA (10 digit), Mandiri (13 digit), BNI (10 digit), BRI (15 digit)
    "BANK_ACCOUNT_LABELED": r"(?i)\b(?:rekening|rek|no\.?\s*rek|bank)\s*(?:bca|mandiri|bni|bri|cimb|danamon|permata)?\s*[:\-]?\s*([0-9]{10,16})\b",

    # 3. Alamat Email
    "EMAIL": r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b",

    # 4. Alamat IPv4 Publik/Privat (Strict standard dotted-decimal tanpa leading zero agar tidak false positive dengan nominal uang bertitik).
    #    Lookahead terakhir melewatkan nomor surat/keputusan pemerintah (mis. 100.3.3.1/937/013/2025, 100.3.3.1/505) yang
    #    bentuknya valid sebagai IPv4; notasi CIDR (/24) dan IP biasa tetap tersamarkan.
    "IP_ADDRESS": r"(?<![0-9.])(?:(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9][0-9]|[0-9])\.){3}(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9][0-9]|[0-9])(?!\.?[0-9])(?!/(?:[0-9]{3,}|[0-9]+/))",
}
