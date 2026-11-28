from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


class DossierExportRequest(BaseModel):
    question: str = Field(..., description="Pertanyaan analisis audit")
    answer: str = Field(..., description="Jawaban dan sintesis eksekutif RAG")
    sources: List[Dict[str, Any]] = Field(default_factory=list, description="Daftar dokumen rujukan beserta metadata visual bbox")
    user_id: Optional[str] = Field(default="auditor_lead", description="Identitas auditor penanggung jawab")
    session_id: Optional[str] = Field(default=None, description="ID sesi investigasi audit")
    format: str = Field(default="json", description="Format output: 'json', 'xlsx', atau 'html'")
    classification: Optional[str] = Field(default="CONFIDENTIAL - EXECUTIVE AUDIT", description="Klasifikasi kerahasiaan dokumen")


class EvidenceGroundingItem(BaseModel):
    document_source: str
    page: Optional[int] = None
    bbox: Optional[List[float]] = None
    relevance_score: Optional[float] = None
    snippet: str


class MathProofRecord(BaseModel):
    operation: str
    formula: Optional[str] = None
    result: str
    steps: Optional[str] = None


class RegulatoryEdgeRecord(BaseModel):
    source_clause: str
    target_clause: str
    relation: str


class ExecutiveDossierPayload(BaseModel):
    dossier_id: str
    generated_at: str
    classification: str
    auditor_id: str
    session_id: Optional[str] = None
    digital_signature_sha256: str
    question: str
    executive_synthesis: str
    math_proofs: List[MathProofRecord] = []
    evidence_grounding: List[EvidenceGroundingItem] = []
    regulatory_graph: List[RegulatoryEdgeRecord] = []
    integrity_attestation: Dict[str, Any]
