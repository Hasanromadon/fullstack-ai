import re
from typing import Optional, List, Tuple, Dict, Any
from pydantic import BaseModel, Field

from libs.enterprise_guardrails.injection.patterns import INJECTION_RULES
from libs.enterprise_guardrails.injection.normalizer import TextNormalizer

class InjectionScanResult(BaseModel):
    is_safe: bool = True
    rule_id: Optional[str] = None
    category: Optional[str] = None
    severity: Optional[str] = None
    matched_text: Optional[str] = None
    message: str = "Teks aman dan lolos inspeksi keamanan."

class PromptInjectionDetector:
    """Detektor Prompt Injection tingkat enterprise berbasis OWASP LLM01."""

    def __init__(self):
        self.compiled_rules: List[Tuple[Dict[str, Any], re.Pattern]] = [
            (rule, re.compile(rule["pattern"]))
            for rule in INJECTION_RULES
        ]

    def scan(self, text: str) -> InjectionScanResult:
        """Memeriksa teks terhadap pola injeksi dengan normalisasi multi-tahap."""
        # 1. Normalisasi teks (hapus zero-width chars, homoglyphs)
        normalized_text = TextNormalizer.clean_text(text)

        # 2. Periksa apakah teks membungkus instruksi tersembunyi via Base64
        has_b64, decoded_payload = TextNormalizer.detect_base64_payload(normalized_text)
        if has_b64 and decoded_payload:
            # Pindai isi dari decoded payload
            sub_res = self.scan(decoded_payload)
            if not sub_res.is_safe:
                return InjectionScanResult(
                    is_safe=False,
                    rule_id="PID-OBF-B64",
                    category="Obfuscated Base64 Injection",
                    severity="CRITICAL",
                    matched_text=decoded_payload[:50],
                    message=f"Terdeteksi injeksi terselubung via Base64 payload: {sub_res.message}"
                )

        # 3. Pindai aturan pola reguler yang telah dikompilasi
        for rule, regex in self.compiled_rules:
            match = regex.search(normalized_text)
            if match:
                matched_snippet = match.group(0)
                return InjectionScanResult(
                    is_safe=False,
                    rule_id=rule["rule_id"],
                    category=rule["category"],
                    severity=rule["severity"],
                    matched_text=matched_snippet,
                    message=f"Terdeteksi ancaman Prompt Injection [{rule['rule_id']} - {rule['category']}]: '{matched_snippet}' ({rule['description']})"
                )

        return InjectionScanResult(is_safe=True)
