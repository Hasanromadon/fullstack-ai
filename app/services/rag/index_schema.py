"""Versi skema indeks: penanda bahwa sebuah potongan sudah memuat field turunan yang dipakai fitur retrieval.

Fitur baru sering butuh field baru pada payload (mis. `section_ref` untuk pencarian "Pasal N"). Potongan yang di-ingest
sebelum fitur itu ada tidak memilikinya, dan tanpa penanda sistem tidak bisa tahu. Setiap potongan kini membawa
`metadata.index_schema`; field turunan yang bisa dihitung dari payload (tanpa embedding ulang) diisi oleh
scripts/backfill_index.py.

Riwayat: v1 awal (tanpa penanda); v2 menambah `section_ref` dan `index_schema`.
Naikkan INDEX_SCHEMA_VERSION dan tambahkan field baru ke `derive_fields` setiap kali ingest mulai menyimpan field baru.
"""
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List

from app.services.rag.section_refs import section_ref

INDEX_SCHEMA_VERSION = 2


def derive_fields(metadata: Dict[str, Any]) -> Dict[str, Any]:
    """Field turunan skema saat ini yang bisa dihitung dari metadata potongan (tanpa embedding ulang)."""
    fields: Dict[str, Any] = {"index_schema": INDEX_SCHEMA_VERSION}
    ref = section_ref((metadata or {}).get("heading_path"))
    if ref:
        fields["section_ref"] = ref
    return fields


def schema_of(metadata: Dict[str, Any]) -> int:
    """Versi skema sebuah potongan; tanpa penanda dianggap v1."""
    try:
        return int((metadata or {}).get("index_schema") or 1)
    except (TypeError, ValueError):
        return 1


@dataclass
class SchemaReport:
    total: int
    current: int

    @property
    def outdated(self) -> int:
        return self.total - self.current

    @property
    def outdated_ratio(self) -> float:
        return self.outdated / self.total if self.total else 0.0


def assess(metadatas: Iterable[Dict[str, Any]]) -> SchemaReport:
    items: List[Dict[str, Any]] = list(metadatas)
    return SchemaReport(total=len(items), current=sum(1 for m in items if schema_of(m) >= INDEX_SCHEMA_VERSION))
