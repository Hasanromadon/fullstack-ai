"""Modul Cross-Clause Regulatory Entity Graph Linking (Knowledge Graph Light).

Mengekstraksi relasi rujukan antar pasal/ayat/bab/artikel regulasi secara deterministik
dan melakukan ekspansi graf multi-hop konteks (Contextual Graph Expansion) pada retrieval
agar jawaban LLM memiliki landasan hukum yang utuh tanpa halusinasi silang klausa.
"""

import re
import logging
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Set, Tuple

logger = logging.getLogger(__name__)

# Pola Deteksi Anchor (Klausa Utama yang didefinisikan dalam seksi/chunk)
PRIMARY_ANCHOR_PATTERNS = [
    re.compile(r'^\s*Pasal\s+([0-9]+[A-Z]?)\b', re.IGNORECASE | re.MULTILINE),
    re.compile(r'^\s*BAB\s+([IVXLCDM0-9]+[A-Z]?)\b', re.IGNORECASE | re.MULTILINE),
    re.compile(r'^\s*Article\s+([0-9]+[A-Z]?)\b', re.IGNORECASE | re.MULTILINE),
    re.compile(r'^\s*Section\s+([0-9]+[A-Z]?)\b', re.IGNORECASE | re.MULTILINE),
]

# Pola Rujukan Silang Eksternal/Internal (Cross-References)
CROSS_REF_PATTERNS = [
    re.compile(r'(?:sebagaimana\s+dimaksud\s+(?:dalam\s+)?|merujuk\s+pada\s+|sesuai\s+(?:dengan\s+)?ketentuan\s+|berdasarkan\s+|diatur\s+dalam\s+)Pasal\s+([0-9]+[A-Z]?)(?:\s+ayat\s+\(([0-9]+)\))?', re.IGNORECASE),
    re.compile(r'\bPasal\s+([0-9]+[A-Z]?)\s+ayat\s+\(([0-9]+)\)', re.IGNORECASE),
    re.compile(r'(?:pursuant\s+to|as\s+defined\s+in|referred\s+to\s+in|under)\s+(?:Article|Section)\s+([0-9]+[A-Z]?)', re.IGNORECASE),
    re.compile(r'\b(?:Article|Section)\s+([0-9]+[A-Z]?)\s+paragraph\s+\(([0-9]+)\)', re.IGNORECASE),
]

GENERAL_CLAUSE_FINDER = re.compile(r'\b(?:Pasal|Article)\s+([0-9]+[A-Z]?)\b', re.IGNORECASE)


@dataclass
class ClauseNode:
    clause_id: str
    document_source: str
    page: Optional[int] = None
    references: Set[str] = field(default_factory=set)


class ClauseGraphLinker:
    """Mesin Graf Regulasi Deterministik: mengekstraksi jangkar klausul dan keterkaitannya."""

    @classmethod
    def extract_clause_anchors(cls, text: str) -> List[str]:
        """Menemukan klausa utama yang didefinisikan atau dimulai dalam teks chunk."""
        anchors: Set[str] = set()
        for pat in PRIMARY_ANCHOR_PATTERNS:
            for match in pat.finditer(text):
                prefix = "Pasal" if "Pasal" in pat.pattern else ("Article" if "Article" in pat.pattern else "BAB")
                clause_num = match.group(1).upper()
                anchors.add(f"{prefix} {clause_num}")
        return sorted(list(anchors))

    @classmethod
    def extract_cross_references(cls, text: str, self_anchors: Optional[List[str]] = None) -> List[str]:
        """Mengekstraksi rujukan klausul lain (misal: 'sebagaimana dimaksud dalam Pasal 14 ayat (1)')."""
        refs: Set[str] = set()
        self_set = set(self_anchors or [])

        for pat in CROSS_REF_PATTERNS:
            for match in pat.finditer(text):
                num = match.group(1).upper()
                prefix = "Article" if "Article" in pat.pattern else "Pasal"
                ref_str = f"{prefix} {num}"
                if ref_str not in self_set:
                    refs.add(ref_str)

        return sorted(list(refs))

    @classmethod
    def build_clause_graph(cls, chunks: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Membangun graf keterkaitan klausul (Nodes & Directed Edges) dari sekumpulan chunk."""
        nodes: Dict[str, Dict[str, Any]] = {}
        edges: List[Dict[str, str]] = []

        for ch in chunks:
            text = ch.get("text") or ch.get("content") or ""
            meta = ch.get("meta") or ch.get("metadata") or {}
            anchors = cls.extract_clause_anchors(text)
            refs = cls.extract_cross_references(text, self_anchors=anchors)

            for anc in anchors:
                if anc not in nodes:
                    nodes[anc] = {
                        "id": anc,
                        "source": meta.get("source", "Unknown"),
                        "page": meta.get("page"),
                        "references": set()
                    }
                for r in refs:
                    nodes[anc]["references"].add(r)
                    edges.append({"source": anc, "target": r, "relation": "references"})

        # Format serializable
        formatted_nodes = [
            {
                "id": n["id"],
                "source": n["source"],
                "page": n["page"],
                "references": sorted(list(n["references"]))
            }
            for n in nodes.values()
        ]
        return {
            "total_clauses": len(formatted_nodes),
            "total_relations": len(edges),
            "nodes": formatted_nodes,
            "edges": edges
        }

    @classmethod
    def expand_regulatory_context(
        cls,
        top_ranked: List[Dict[str, Any]],
        candidates: List[Dict[str, Any]],
        max_hops: int = 2
    ) -> Dict[str, Any]:
        """Melakukan ekspansi konteks multi-hop (Graph Context Expansion).

        Jika dokumen terpilih merujuk pada Pasal X yang tidak ada di top_ranked,
        klausul Pasal X dicari di candidate pool dan disuntikkan sebagai direktif pendukung.
        """
        if not top_ranked:
            return {"expanded_clauses": [], "edges": [], "directive": ""}

        # 1. Kumpulkan semua jangkar yang sudah ada di top_ranked
        present_anchors: Set[str] = set()
        needed_refs: Set[str] = set()
        active_edges: List[Dict[str, str]] = []

        for r in top_ranked:
            text = r.get("text", "")
            anchors = cls.extract_clause_anchors(text)
            present_anchors.update(anchors)
            refs = cls.extract_cross_references(text, self_anchors=anchors)
            for ref in refs:
                needed_refs.add(ref)
                for a in anchors:
                    active_edges.append({"from": a, "to": ref})

        # Cari referensi yang belum terwakili di top_ranked
        missing_refs = needed_refs - present_anchors
        if not missing_refs:
            return {
                "expanded_clauses": [],
                "edges": active_edges,
                "directive": ""
            }

        # 2. Cari klausul yang hilang dari candidate pool
        found_expansions: Dict[str, Dict[str, Any]] = {}
        for cand in candidates:
            c_text = cand.get("text", "")
            c_anchors = cls.extract_clause_anchors(c_text)
            for m_ref in missing_refs:
                if m_ref in c_anchors or (m_ref.lower() in c_text.lower() and m_ref not in found_expansions):
                    found_expansions[m_ref] = {
                        "text": c_text[:600].strip(),
                        "meta": cand.get("meta", {})
                    }
                    if len(found_expansions) >= max_hops:
                        break
            if len(found_expansions) >= max_hops:
                break

        if not found_expansions:
            return {
                "expanded_clauses": [],
                "edges": active_edges,
                "directive": ""
            }

        # 3. Susun direktif XML untuk LLM prompt
        directive_lines = [
            "<regulatory_cross_references>",
            "PERINGATAN SISTEM: Dokumen utama merujuk klausul hukum berikut yang diekspansi secara otomatis:",
        ]
        for ref_id, data in found_expansions.items():
            meta = data.get("meta", {})
            src = meta.get("source", "Dokumen Terkait")
            pg = f", Hal. {meta.get('page')}" if meta.get("page") else ""
            directive_lines.append(f"[{ref_id} - Sumber: {src}{pg}]")
            directive_lines.append(data["text"])

        directive_lines.append("Gunakan klausul rujukan di atas untuk melengkapi pemahaman tanpa berhalusinasi.")
        directive_lines.append("</regulatory_cross_references>")

        return {
            "expanded_clauses": sorted(list(found_expansions.keys())),
            "edges": active_edges,
            "directive": "\n".join(directive_lines)
        }
