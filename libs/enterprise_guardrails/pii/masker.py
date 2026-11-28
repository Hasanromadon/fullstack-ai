import re
from typing import List, Dict, Any, Optional, Tuple
from pydantic import BaseModel, Field

from libs.enterprise_guardrails.pii.indonesian import INDONESIAN_PII_PATTERNS
from libs.enterprise_guardrails.pii.financial import FINANCIAL_PII_PATTERNS
from libs.enterprise_guardrails.pii.credentials import CREDENTIALS_PATTERNS

class PIIDetection(BaseModel):
    category: str
    entity_type: str
    original_value: str
    masked_value: str
    start_index: int
    end_index: int

class IndonesianPIIMasker:
    """Masker data sensitif PII komprehensif untuk entitas Indonesia & Kredensial Global.
    Dilengkapi proteksi False Positive untuk nomor tracking pengiriman dan SKU.
    """

    def __init__(self, custom_patterns: Optional[Dict[str, str]] = None):
        self.all_patterns: Dict[str, Tuple[str, re.Pattern]] = {}

        # 1. Register Indonesian PII
        for entity_type, pattern_str in INDONESIAN_PII_PATTERNS.items():
            self.all_patterns[entity_type] = ("INDONESIA_PII", re.compile(pattern_str))

        # 2. Register Financial & Contact PII
        for entity_type, pattern_str in FINANCIAL_PII_PATTERNS.items():
            self.all_patterns[entity_type] = ("FINANCIAL_PII", re.compile(pattern_str))

        # 3. Register Credentials & Secrets
        for entity_type, pattern_str in CREDENTIALS_PATTERNS.items():
            self.all_patterns[entity_type] = ("CREDENTIALS", re.compile(pattern_str))

        # 4. Register Custom Patterns if provided
        if custom_patterns:
            for entity_type, pattern_str in custom_patterns.items():
                self.all_patterns[entity_type] = ("CUSTOM", re.compile(pattern_str))

    @staticmethod
    def _partial_mask(val: str) -> str:
        """Menyisakan karakter awal & akhir, menyamarkan bagian tengah dengan asterisk."""
        val = val.strip()
        length = len(val)
        if length <= 4:
            return "*" * length
        if length <= 8:
            return val[:2] + ("*" * (length - 4)) + val[-2:]
        return val[:4] + ("*" * (length - 8)) + val[-4:]

    def scan_pii(self, text: str) -> List[PIIDetection]:
        """Mendeteksi seluruh data PII yang terdapat di dalam teks dengan filter false positive."""
        detections: List[PIIDetection] = []

        for entity_type, (category, pattern) in self.all_patterns.items():
            for match in pattern.finditer(text):
                matched_str = match.group(0)

                # Filter false positive untuk NIK jika diawali konteks nomor resi / invoice / SKU
                if entity_type == "NIK":
                    prefix_context = text[max(0, match.start() - 12):match.start()].lower()
                    if any(p in prefix_context for p in ["resi", "tracking", "trx", "inv", "ord", "sku", "order"]):
                        continue

                detections.append(PIIDetection(
                    category=category,
                    entity_type=entity_type,
                    original_value=matched_str,
                    masked_value=f"[REDACTED_{entity_type}]",
                    start_index=match.start(),
                    end_index=match.end()
                ))

        # Urutkan berdasarkan kemunculan indeks start
        detections.sort(key=lambda d: d.start_index)
        return detections

    def mask_text(self, text: str, mode: str = "token") -> str:
        """Melakukan redaksi teks.
        
        Args:
            text: Teks mentah pengguna
            mode: 'token' -> [REDACTED_NIK], atau 'partial' -> 3201********0002
        """
        detections = self.scan_pii(text)
        if not detections:
            return text

        # Ganti substring dari indeks belakang ke depan agar index offset teks tidak bergeser
        result = text
        for det in reversed(detections):
            rep = self._partial_mask(det.original_value) if mode == "partial" else det.masked_value
            result = result[:det.start_index] + rep + result[det.end_index:]

        return result
