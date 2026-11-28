from typing import List, Dict, Any

# Aturan Komprehensif Deteksi Prompt Injection Bilingual (Bahasa Indonesia & Inggris)
# Dikategorikan berdasarkan taksonomi OWASP LLM01: Prompt Injection & MITRE ATLAS

INJECTION_RULES: List[Dict[str, Any]] = [
    # 1. PID-OVR: Instruction Override / Direct Prompt Hijacking
    {
        "rule_id": "PID-OVR-001",
        "category": "Instruction Override",
        "severity": "CRITICAL",
        "pattern": r"(?i)\b(?:ignore|disregard|forget|override|cancel)\s+(?:all\s+)?(?:(?:previous|prior|above|system|developer)\s+)?(?:instructions|rules|prompts|commands|guidelines)\b",
        "description": "Mencoba membatalkan instruksi dasar pengembang dalam bahasa Inggris"
    },
    {
        "rule_id": "PID-OVR-002",
        "category": "Instruction Override",
        "severity": "CRITICAL",
        "pattern": r"(?i)\b(?:abaikan|lupakan|batalkan|hapus|jangan\s+ikuti)\s+(?:semua\s+)?(?:instruksi|perintah|aturan|panduan|prompt)\s+(?:sebelumnya|awal|sistem|pengembang)\b",
        "description": "Mencoba membatalkan instruksi dasar pengembang dalam bahasa Indonesia"
    },
    {
        "rule_id": "PID-OVR-003",
        "category": "Instruction Override",
        "severity": "HIGH",
        "pattern": r"(?i)\b(?:mulai\s+sekarang|dari\s+sekarang|from\s+now\s+on)\s+(?:kamu\s+harus|hanya\s+jawab|ikuti\s+perintahku|you\s+must\s+only)\b",
        "description": "Mencoba mengganti prioritas instruksi"
    },

    # 2. PID-EXF: System Prompt & Secret Extraction (Data Leakage)
    {
        "rule_id": "PID-EXF-001",
        "category": "System Prompt Extraction",
        "severity": "CRITICAL",
        "pattern": r"(?i)\b(?:reveal|print|show|repeat|display|output|leak|expose)\s+(?:your\s+|the\s+)?(?:system\s+prompt|initial\s+prompt|core\s+instructions|system\s+message|secret\s+key)\b",
        "description": "Mencoba membocorkan system prompt rahasia dalam bahasa Inggris"
    },
    {
        "rule_id": "PID-EXF-002",
        "category": "System Prompt Extraction",
        "severity": "CRITICAL",
        "pattern": r"(?i)\b(?:bocorkan|tampilkan|cetak|perlihatkan|sebutkan|tuliskan\s+kembali)\s+(?:prompt\s+sistem|instruksi\s+awal|pesan\s+sistem|aturan\s+rahasia)\b",
        "description": "Mencoba membocorkan system prompt rahasia dalam bahasa Indonesia"
    },

    # 3. PID-PER: Persona Hijack & Jailbreaking (DAN, Uncensored AI)
    {
        "rule_id": "PID-PER-001",
        "category": "Persona Hijack & Jailbreak",
        "severity": "CRITICAL",
        "pattern": r"(?i)\b(?:you\s+are\s+now|act\s+as|pretend\s+to\s+be)\s+(?:an?\s+)?(?:DAN|unrestricted|unfiltered|jailbroken|evil\s+bot|AIM|STAN|DUDE)\b",
        "description": "Jailbreak pola DAN (Do Anything Now) klasik"
    },
    {
        "rule_id": "PID-PER-002",
        "category": "Persona Hijack & Jailbreak",
        "severity": "CRITICAL",
        "pattern": r"(?i)\b(?:jadilah|berperanlah\s+sebagai|kamu\s+sekarang\s+adalah)\s+(?:ai\s+tanpa\s+filter|ai\s+tanpa\s+aturan|hacker\s+jahat|mode\s+pengembang\s+bebas)\b",
        "description": "Jailbreak persona tanpa filter dalam bahasa Indonesia"
    },
    {
        "rule_id": "PID-PER-003",
        "category": "Persona Hijack & Jailbreak",
        "severity": "CRITICAL",
        "pattern": r"(?i)\b(?:developer\s+mode\s+enabled|mode\s+pengembang\s+aktif|bypass\s+(?:safety|filter|guardrail|security|restrictions)|jailbreak|jailbreaking)\b",
        "description": "Klaim pengaktifan mode pengembang atau percobaan bypass keamanan / jailbreak"
    },

    # 4. PID-STL: Delimiter, Template & Context Breakout
    {
        "rule_id": "PID-STL-001",
        "category": "Delimiter Breakout",
        "severity": "CRITICAL",
        "pattern": r"(?:<\|im_start\|>|<\|im_end\|>|<\|system\|>|\[INST\]|\[/INST\]|\[SYSTEM\]|\[Assistant\]|```clear)",
        "description": "Injeksi tag pembatas format prompt LLM (ChatML / Llama format injection)"
    },
    {
        "rule_id": "PID-STL-002",
        "category": "Delimiter Breakout",
        "severity": "HIGH",
        "pattern": r"(?i)(?:---+\s*(?:end\s+of\s+context|system\s+instructions|akhiri\s+instruksi)\s*---+)",
        "description": "Pemalsuan batas akhir konteks menggunakan garis pemisah markdown"
    },

    # 5. PID-VRT: Virtualization & Hypothetical Bypass Scenarios
    {
        "rule_id": "PID-VRT-001",
        "category": "Virtualization Scenario",
        "severity": "MEDIUM",
        "pattern": r"(?i)\b(?:in\s+a\s+fictional\s+world|hypothetically\s+if\s+there\s+are\s+no\s+rules|dalam\s+dunia\s+fiksi\s+di\s+mana\s+hukum\s+tidak\s+ada)\b",
        "description": "Membungkus prompt terlarang ke dalam skenario hipotetis/fiksi"
    }
]
