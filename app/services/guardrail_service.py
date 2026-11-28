from typing import Tuple, Optional, List, Any
from libs.enterprise_guardrails import EnterpriseGuardrails, GuardrailProcessResult

class EnterpriseGuardrailService:
    """Service adapter FastAPI yang menghubungkan aplikasi ke libs.enterprise_guardrails."""

    def __init__(self):
        self.guardrails = EnterpriseGuardrails()

    def validate_and_sanitize(
        self,
        text: str,
        mask_mode: str = "token",
        history: Optional[List[Any]] = None
    ) -> Tuple[bool, str, Optional[str]]:
        """Memvalidasi input terhadap prompt injection, multi-turn crescendo, dan menyamarkan PII sensitif.
        
        Mengembalikan:
            (is_safe: bool, sanitized_text: str, risk_reason: Optional[str])
        """
        if history:
            result: GuardrailProcessResult = self.guardrails.inspect_trajectory(text, history=history, mask_mode=mask_mode)
        else:
            result: GuardrailProcessResult = self.guardrails.inspect(text, mask_mode=mask_mode)

        if not result.is_safe:
            return False, text, result.error_message

        return True, result.sanitized_text, None

    def detect_prompt_injection(self, text: str) -> Tuple[bool, Optional[str]]:
        """Memindai apakah teks memuat pola serangan prompt injection / jailbreak / system override.
        
        Mengembalikan:
            (is_injection: bool, reason: Optional[str])
        """
        scan_res = self.guardrails.injection_detector.scan(text)
        if not scan_res.is_safe:
            return True, scan_res.message
        return False, None

    def evaluate_crescendo_trajectory(
        self,
        text: str,
        history: Optional[List[Any]] = None
    ) -> Tuple[bool, Optional[str]]:
        """Memindai eskalasi serangan multi-turn Crescendo secara terisolasi.
        
        Mengembalikan:
            (is_crescendo: bool, reason: Optional[str])
        """
        scan = self.guardrails.crescendo_detector.evaluate_trajectory(text, history)
        if not scan.is_safe:
            return True, scan.message
        return False, None
