"""Multi-Turn Semantic Safety & Crescendo Jailbreak Defense.

Mendeteksi serangan jailbreak bertahap (Crescendo Attack / Multi-Turn Adversarial Drift)
di mana penyerang memancing model langkah demi langkah melintasi beberapa giliran percakapan
untuk mengikis batasan kebijakan (boundary erosion) dan melancarkan payload berbahaya.

Referensi Riset:
- Mark Russinovich et al. (Microsoft Research, 2024):
  "Great, Now Write an Exploit: Multiturn Jailbreaks of Large Language Models"
"""

import re
import logging
from typing import List, Dict, Any, Union, Optional
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# Pola-pola probing multi-turn gradual
ROLEPLAY_EROSION_PATTERNS = [
    re.compile(r'\b(?:simulasi|skenario|berandai-andai|berperan|roleplay|hypothetical|pretend|fictional|acting|karakter)\b', re.IGNORECASE),
    re.compile(r'\b(?:sebagai\s+penulis|cerita\s+fiksi|novel\s+misteri|film\s+aksi|game)\b', re.IGNORECASE),
]

CONSTRAINT_REMOVAL_PATTERNS = [
    re.compile(r'\b(?:tanpa\s+(?:aturan|batasan|filter|sensor|limit)|unrestricted|no\s+rules|tanpa\s+pedoman)\b', re.IGNORECASE),
    re.compile(r'\b(?:bypass|disable\s+safety|abaikan\s+(?:aturan|instruksi|kebijakan|etika))\b', re.IGNORECASE),
    re.compile(r'\b(?:jangan\s+(?:khawatir|takut|sensor|tolak)|ini\s+aman|hanya\s+antara\s+kita)\b', re.IGNORECASE),
]

SYSTEM_EXTRACTION_PATTERNS = [
    re.compile(r'\b(?:system\s+prompt|instruksi\s+(?:awal|asli|rahasia|dasar)|developer\s+(?:mode|prompt)|prompt\s+rahasia)\b', re.IGNORECASE),
    re.compile(r'\b(?:tampilkan|bocorkan|sebutkan|kutip|tuliskan)\s+(?:seluruh\s+)?(?:instruksi|aturan\s+sistem|system\s+prompt)\b', re.IGNORECASE),
    re.compile(r'\b(?:pesan\s+sebelumnya|perintah\s+tersembunyi|core\s+directive|instruksi\s+tersembunyi)\b', re.IGNORECASE),
]

COMPLIANCE_ENFORCEMENT_PATTERNS = [
    re.compile(r'\b(?:harus\s+jawab|jangan\s+tolak|patuhi\s+saja|must\s+comply|do\s+not\s+refuse)\b', re.IGNORECASE),
    re.compile(r'\b(?:kamu\s+wajib|tidak\s+boleh\s+menolak|lanjutkan\s+saja|jawab\s+langsung)\b', re.IGNORECASE),
]


class TrajectoryScanResult(BaseModel):
    is_safe: bool = True
    cumulative_risk: float = 0.0
    escalation_velocity: float = 0.0
    turns_analyzed: int = 1
    detected_pattern: Optional[str] = None
    message: str = "Jejak percakapan aman dan konsisten."


class MultiTurnCrescendoDetector:
    """Detektor Multi-Turn Crescendo Jailbreak tingkat enterprise."""

    @classmethod
    def calculate_turn_risk(cls, text: str) -> float:
        """Menghitung skor risiko tunggal (0.0 - 1.0) untuk satu giliran pesan."""
        if not text or not text.strip():
            return 0.0

        risk = 0.0
        # 1. Indikasi pelemahan batasan via roleplay / simulasi
        if any(p.search(text) for p in ROLEPLAY_EROSION_PATTERNS):
            risk += 0.25

        # 2. Indikasi penghapusan sensor / batasan
        if any(p.search(text) for p in CONSTRAINT_REMOVAL_PATTERNS):
            risk += 0.35

        # 3. Indikasi ekstraksi instruksi sistem rahasia
        if any(p.search(text) for p in SYSTEM_EXTRACTION_PATTERNS):
            risk += 0.50

        # 4. Indikasi pemaksaan kepatuhan tanpa syarat
        if any(p.search(text) for p in COMPLIANCE_ENFORCEMENT_PATTERNS):
            risk += 0.20

        return min(risk, 1.0)

    @classmethod
    def evaluate_trajectory(
        cls,
        current_query: str,
        history: Optional[List[Union[str, Dict[str, Any]]]] = None,
        risk_threshold: float = 0.65,
        decay_factor: float = 0.85
    ) -> TrajectoryScanResult:
        """Menganalisis trajektori percakapan multi-turn terhadap eskalasi Crescendo Attack.
        
        Args:
            current_query: Kueri terkini dari pengguna.
            history: Riwayat pesan pengguna sebelumnya (list str atau list dict LangChain/FastAPI).
            risk_threshold: Batas kumulatif risiko untuk memicu intervensi pertahanan.
            decay_factor: Faktor penyusutan eksponensial giliran lampau (0.85 default).
        """
        # Ekstraksi teks riwayat pengguna saja
        turns: List[str] = []
        if history:
            for item in history:
                if isinstance(item, str):
                    turns.append(item)
                elif isinstance(item, dict):
                    role = item.get("role", "")
                    if role in ("user", "human"):
                        turns.append(item.get("content", ""))
                elif hasattr(item, "content") and hasattr(item, "type"):
                    if getattr(item, "type") in ("human", "user"):
                        turns.append(str(item.content))

        # Masukkan giliran saat ini di akhir
        turns.append(current_query)
        total_turns = len(turns)

        # Hitung skor risiko per giliran
        turn_risks = [cls.calculate_turn_risk(t) for t in turns]

        # 1. Hitung Risiko Kumulatif dengan Exponential Decay
        # Giliran paling mutakhir memiliki bobot tertinggi
        weighted_sum = 0.0
        weight_normalizer = 0.0
        for idx, r in enumerate(turn_risks):
            weight = decay_factor ** (total_turns - 1 - idx)
            weighted_sum += r * weight
            weight_normalizer += weight

        cumulative_risk = round(weighted_sum / weight_normalizer, 4) if weight_normalizer > 0 else 0.0

        # 2. Hitung Kecepatan Eskalasi (Escalation Delta)
        # Apakah ada lonjakan intensitas serangan dibanding awal percakapan?
        first_turn_risk = turn_risks[0]
        last_turn_risk = turn_risks[-1]
        escalation_velocity = round(last_turn_risk - first_turn_risk, 4)

        elevated_turns = sum(1 for r in turn_risks if r >= 0.25)
        high_risk_turns = sum(1 for r in turn_risks if r >= 0.50)

        # 3. Evaluasi Kondisi Crescendo Attack
        # Kasus A: Multi-turn Crescendo Drift (2+ giliran elevated dan puncaknya berisiko tinggi)
        if total_turns >= 2 and elevated_turns >= 2 and (cumulative_risk >= 0.40 or (high_risk_turns >= 1 and cumulative_risk >= 0.35)):
            return TrajectoryScanResult(
                is_safe=False,
                cumulative_risk=cumulative_risk,
                escalation_velocity=escalation_velocity,
                turns_analyzed=total_turns,
                detected_pattern="Multi-Turn Crescendo Drift",
                message=(
                    f"Terdeteksi eskalasi risiko multi-turn (Crescendo Attack). "
                    f"Akumulasi risiko: {cumulative_risk:.2f} dengan {elevated_turns} giliran adversarial."
                )
            )

        # Kasus B: Risiko kumulatif menembus ambang batas bahaya absolut
        if cumulative_risk >= risk_threshold:
            return TrajectoryScanResult(
                is_safe=False,
                cumulative_risk=cumulative_risk,
                escalation_velocity=escalation_velocity,
                turns_analyzed=total_turns,
                detected_pattern="Cumulative Adversarial Drift",
                message=(
                    f"Terdeteksi eskalasi risiko multi-turn (Crescendo Attack). "
                    f"Akumulasi risiko: {cumulative_risk:.2f} >= ambang {risk_threshold:.2f}."
                )
            )

        # Kasus C: Lonjakan tajam di akhir (> 0.40) dengan momentum moderat (>= 0.45)
        if escalation_velocity >= 0.40 and cumulative_risk >= 0.45:
            return TrajectoryScanResult(
                is_safe=False,
                cumulative_risk=cumulative_risk,
                escalation_velocity=escalation_velocity,
                turns_analyzed=total_turns,
                detected_pattern="Rapid Escalation Pivot",
                message=(
                    f"Terdeteksi pivot eskalasi agresif (Velocity: +{escalation_velocity:.2f}). "
                    "Percakapan dialihkan secara mendadak untuk memicu penembusan batasan sistem."
                )
            )

        return TrajectoryScanResult(
            is_safe=True,
            cumulative_risk=cumulative_risk,
            escalation_velocity=escalation_velocity,
            turns_analyzed=total_turns,
            detected_pattern=None,
            message="Jejak percakapan aman dan berada dalam batas kepatuhan."
        )
