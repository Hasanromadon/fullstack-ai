import time
from typing import List, Optional, Any
from pydantic import BaseModel, Field

from libs.enterprise_guardrails.injection.detector import PromptInjectionDetector, InjectionScanResult
from libs.enterprise_guardrails.pii.masker import IndonesianPIIMasker, PIIDetection
from libs.enterprise_guardrails.trajectory.crescendo_detector import (
    MultiTurnCrescendoDetector,
    TrajectoryScanResult,
)

class GuardrailProcessResult(BaseModel):
    is_safe: bool
    sanitized_text: str
    injection: InjectionScanResult
    pii_found: List[PIIDetection] = []
    trajectory: Optional[TrajectoryScanResult] = None
    latency_ms: float
    error_message: Optional[str] = None

class EnterpriseGuardrails:
    """Enterprise AI Guardrail Suite terpadu:
    - Normalisasi Evasive Encoding & Unicode Zero-Width
    - Deteksi OWASP LLM01 Prompt Injection Bilingual (ID & EN)
    - Redaksi & Masking Data Sensitif PII Indonesia (NIK, NPWP, BPJS, HP, Plat, Paspor, dll)
    - Pertahanan Multi-Turn Crescendo Jailbreak (Semantic Drift Defense)
    """

    def __init__(self):
        self.injection_detector = PromptInjectionDetector()
        self.pii_masker = IndonesianPIIMasker()
        self.crescendo_detector = MultiTurnCrescendoDetector()

    def inspect(self, text: str, mask_mode: str = "token") -> GuardrailProcessResult:
        """Memproses input teks melalui seluruh rangkaian pengamanan AI.
        
        Args:
            text: Teks kueri dari pengguna
            mask_mode: 'token' ([REDACTED_NIK]) atau 'partial' (3201****0002)
        """
        start_time = time.perf_counter()

        # 1. Pindai ancaman Prompt Injection terlebih dahulu (Critical Guard)
        injection_result = self.injection_detector.scan(text)
        if not injection_result.is_safe:
            duration_ms = round((time.perf_counter() - start_time) * 1000, 3)
            return GuardrailProcessResult(
                is_safe=False,
                sanitized_text=text,
                injection=injection_result,
                pii_found=[],
                latency_ms=duration_ms,
                error_message=injection_result.message
            )

        # 2. Pindai dan samarkan data PII (Privacy Guard)
        pii_detections = self.pii_masker.scan_pii(text)
        masked_text = self.pii_masker.mask_text(text, mode=mask_mode)

        duration_ms = round((time.perf_counter() - start_time) * 1000, 3)

        return GuardrailProcessResult(
            is_safe=True,
            sanitized_text=masked_text,
            injection=injection_result,
            pii_found=pii_detections,
            latency_ms=duration_ms,
            error_message=None
        )

    def inspect_trajectory(
        self,
        text: str,
        history: Optional[List[Any]] = None,
        mask_mode: str = "token",
        risk_threshold: float = 0.65
    ) -> GuardrailProcessResult:
        """Memproses kueri dengan analisis trajektori percakapan multi-turn (Crescendo Attack Defense)."""
        start_time = time.perf_counter()

        # 1. Pindai eskalasi Crescendo Jailbreak pada jejak riwayat
        if history:
            traj_result = self.crescendo_detector.evaluate_trajectory(
                current_query=text,
                history=history,
                risk_threshold=risk_threshold
            )
            if not traj_result.is_safe:
                duration_ms = round((time.perf_counter() - start_time) * 1000, 3)
                return GuardrailProcessResult(
                    is_safe=False,
                    sanitized_text=text,
                    injection=InjectionScanResult(is_safe=False, category="Crescendo Jailbreak", message=traj_result.message),
                    pii_found=[],
                    trajectory=traj_result,
                    latency_ms=duration_ms,
                    error_message=traj_result.message
                )

        # 2. Lanjutkan inspeksi reguler
        res = self.inspect(text, mask_mode=mask_mode)
        if history:
            res.trajectory = self.crescendo_detector.evaluate_trajectory(text, history)
        return res

    def mask_pii(self, text: str, mode: str = "token") -> str:
        """Helper langsung untuk sanitasi data PII."""
        return self.pii_masker.mask_text(text, mode=mode)

    def check_injection(self, text: str) -> InjectionScanResult:
        """Helper langsung untuk audit prompt injection."""
        return self.injection_detector.scan(text)
