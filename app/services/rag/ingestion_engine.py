import re
import uuid
import hashlib
import logging
from typing import List, Tuple, Optional
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from app.core.config import settings
from app.schemas.rag import IngestRequest
from app.services.guardrail_service import EnterpriseGuardrailService
from app.services.taxonomy_service import TaxonomyService
from app.services.rag.abbreviations import annotation_for, extract_abbreviations
from app.services.rag.index_schema import derive_fields
from app.services.rag.contextual_generator import ContextualPrefixGenerator
from app.services.rag.section_chunker import (
    collect_outline,
    extract_document_macro_identity,
    protect_orphan_headers,
    split_into_sections,
)
from app.services.rag.tabular_profiler import build_numeric_macro_profile

logger = logging.getLogger(__name__)

class DocumentIngestionEngine:
    """Mesin ingest: Contextual Retrieval (Anthropic) dan jangkar makro."""

    def __init__(
        self,
        guardrail_service: EnterpriseGuardrailService,
        taxonomy_service: TaxonomyService,
        contextual_generator: Optional[ContextualPrefixGenerator] = None
    ):
        self.guardrail_service = guardrail_service
        self.taxonomy_service = taxonomy_service
        self.contextual_generator = contextual_generator or ContextualPrefixGenerator()
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=settings.CHUNK_SIZE,
            chunk_overlap=settings.CHUNK_OVERLAP,
            separators=["\n\n", "\n", ". ", " "]
        )
        self.table_splitter = RecursiveCharacterTextSplitter(
            chunk_size=settings.TABLE_CHUNK_SIZE,
            chunk_overlap=settings.TABLE_CHUNK_OVERLAP,
            separators=["\n", "\n\n", " "]
        )

    _RECORD_LINE = re.compile(r"^[^\n:;]{1,60}:\s.+;\s*[^\n:;]{1,60}:\s")
    _NOISE_LINE = re.compile(r"^(?:\d{1,3}|https?://\S+|www\.\S+|halaman\s*\d+)$", re.IGNORECASE)
    _MAX_CAPTION_CHARS = 160

    @classmethod
    def _leading_caption(cls, content: str) -> str:
        """Judul/keterangan di awal halaman sebelum baris tabel pertama (mis. 'TER C = PTKP : K/3 (72 juta)').

        Dipakai agar setiap chunk baris tabel membawa judul tabelnya; tanpa itu baris tabel kehilangan
        identitas kategori ketika judul terpisah ke chunk lain. Nomor halaman dan URL diabaikan.
        """
        lines: List[str] = []
        for raw in (content or "").splitlines():
            line = raw.strip()
            if not line:
                continue
            if cls._RECORD_LINE.match(line) or line.count("|") >= 2:
                break
            if cls._NOISE_LINE.match(line):
                continue
            lines.append(line)
            if sum(len(x) for x in lines) > cls._MAX_CAPTION_CHARS:
                return ""  # paragraf biasa, bukan judul
        caption = " ".join(lines)
        return caption if 3 <= len(caption) <= cls._MAX_CAPTION_CHARS else ""

    _MIN_SECTION_CHARS = 120
    _MIN_DEDUP_CHARS = 40

    def _split_item(self, content: str, is_table: bool) -> List[Tuple[str, str]]:
        """Pecah satu item menjadi [(jalur_heading, teks_chunk)] dengan batas seksi dihormati."""
        if is_table:
            return [("", t) for t in protect_orphan_headers(self.table_splitter.split_text(content))]

        sections: List[Tuple[str, str]] = []
        carry = ""
        for path, body in split_into_sections(content):
            body = f"{carry}\n{body}" if carry else body
            carry = ""
            if len(body.strip()) < self._MIN_SECTION_CHARS:
                carry = body  # seksi mungil digabung ke seksi berikutnya agar tidak jadi chunk sebatang kara
                last_path = path
                continue
            sections.append((path, body))
        if carry:
            if sections:
                sections[-1] = (sections[-1][0], f"{sections[-1][1]}\n{carry}")
            else:
                sections.append((last_path, carry))

        chunks: List[Tuple[str, str]] = []
        for path, body in sections:
            for piece in protect_orphan_headers(self.splitter.split_text(body)):
                chunks.append((path, piece))
        return chunks

    @staticmethod
    def _dedup_key(text: str) -> str:
        return hashlib.sha256(re.sub(r"\s+", " ", text).strip().lower().encode("utf-8")).hexdigest()

    def _build_doc_context_map(self, req: IngestRequest) -> dict:
        """Membuat ringkasan konteks dokumen induk per sumber (source) dari halaman-halaman awal."""
        doc_contexts = {}
        for item in req.documents:
            src = item.metadata.get("source", "Dokumen") if item.metadata else "Dokumen"
            if src not in doc_contexts:
                doc_contexts[src] = []
            clean_text = (item.content or "").strip()
            if clean_text and len(doc_contexts[src]) < 2:
                doc_contexts[src].append(clean_text[:settings.MAX_INTRO_CHARS])

        return {
            src: "\n".join(snippets) if snippets else f"Dokumen resmi {src}"
            for src, snippets in doc_contexts.items()
        }

    @staticmethod
    def _cover_title(first_content: str) -> str:
        """Judul dari halaman sampul: dua baris bermakna pertama (bukan angka/nomor saja), dipadatkan."""
        lines = []
        for raw in (first_content or "").split("\n"):
            line = re.sub(r"\s+", " ", raw).strip()
            if len(re.sub(r"[^A-Za-zÀ-ÿ]", "", line)) < 4:
                continue
            # Judul sampul pendek dan bukan kalimat/butir isi (mis. "Pasal 12 ...: ... tiga hari kerja.")
            if len(line) > 90 or line.endswith((".", ";", ",")) or ": " in line:
                return ""
            lines.append(line)
            if len(lines) == 2:
                break
        return " ".join(lines)[:settings.DOC_TITLE_CONTEXT_MAX_CHARS].strip()

    def _build_doc_titles(self, req: IngestRequest) -> dict:
        """Judul sampul per sumber untuk dokumen pendek bersampul ringkas (mis. dek slide)."""
        by_src: dict = {}
        for item in req.documents:
            src = (item.metadata or {}).get("source")
            if src:
                by_src.setdefault(src, []).append(item)
        titles = {}
        for src, items in by_src.items():
            if len(items) < 2 or len(items) > settings.DOC_TITLE_CONTEXT_MAX_PAGES:
                continue
            first = min(items, key=lambda d: (d.metadata or {}).get("page", 1))
            if len((first.content or "").strip()) > settings.DOC_TITLE_CONTEXT_COVER_MAX_CHARS:
                continue
            title = self._cover_title(first.content)
            if title:
                titles[src] = title
        return titles

    @staticmethod
    def _build_abbreviation_map(req: IngestRequest) -> dict:
        """Singkatan yang didefinisikan tiap sumber dokumen sendiri ({source: {ABBR: bentuk panjang}})."""
        texts: dict = {}
        for item in req.documents:
            src = (item.metadata or {}).get("source")
            if src:
                texts.setdefault(src, []).append(item.content or "")
        result = {}
        for src, parts in texts.items():
            found = extract_abbreviations("\n".join(parts))
            if found:
                result[src] = found
        return result

    async def process_and_enrich_chunks_async(
        self,
        req: IngestRequest
    ) -> Tuple[List[Document], int, List[str], List[str]]:
        """Memproses dokumen secara asinkron dengan Contextual Retrieval (Anthropic) berbasis LLM."""
        all_chunks: List[Document] = []
        rejected_chunks = 0
        security_warnings: List[str] = []

        doc_context_map = self._build_doc_context_map(req)
        doc_titles = self._build_doc_titles(req)
        doc_abbreviations = self._build_abbreviation_map(req)

        seen_bodies: set = set()
        for item in req.documents:
            is_table = bool(item.metadata and item.metadata.get("doc_type") in ("table", "tabular", "csv"))
            splits_with_path = self._split_item(item.content, is_table)
            splits = [text for _, text in splits_with_path]
            item_scope = (
                (item.metadata or {}).get("source"), (item.metadata or {}).get("tenant_id")
            )
            doc_title = item.metadata.get("source", "Dokumen") if item.metadata else "Dokumen"
            page_info = f" | Halaman {item.metadata.get('page')}" if item.metadata and "page" in item.metadata else ""
            bab_info = f" | {item.metadata.get('bab')}" if item.metadata and "bab" in item.metadata else ""
            doc_context = doc_context_map.get(doc_title, doc_title)
            caption = (
                self._leading_caption(item.content)
                if (item.metadata or {}).get("contains_table") and len(splits_with_path) > 1 else ""
            )

            for idx, (heading_path, chunk_text) in enumerate(splits_with_path):
                # Dedup: isi identik (setelah normalisasi spasi) dalam sumber+tenant yang sama hanya disimpan sekali
                if len(chunk_text.strip()) >= self._MIN_DEDUP_CHARS:
                    body_key = (item_scope, self._dedup_key(chunk_text))
                    if body_key in seen_bodies:
                        continue
                    seen_bodies.add(body_key)

                if caption and idx > 0 and caption not in chunk_text:
                    chunk_text = f"{caption}\n{chunk_text}"

                # Security Gate: Periksa apakah chunk memuat payload Indirect Prompt Injection
                is_inj, reason = self.guardrail_service.detect_prompt_injection(chunk_text)
                if is_inj:
                    rejected_chunks += 1
                    doc_src = item.metadata.get("source", "Unknown") if item.metadata else "Unknown"
                    warning_msg = f"Chunk #{idx} dari dokumen '{doc_src}' ditolak karena indikasi injection: {reason}"
                    security_warnings.append(warning_msg)
                    logger.warning(f"Enterprise Ingestion Security Guardrail: {warning_msg}")
                    continue

                # Contextual Retrieval (pola Anthropic)
                prefix = None
                if settings.CONTEXTUAL_PREFIX_ENABLED and self.contextual_generator.should_apply_contextual_prefix(
                    item.metadata, chunk_text
                ):
                    prefix = await self.contextual_generator.generate_chunk_prefix(doc_context, chunk_text)

                path_info = f" > {heading_path}" if heading_path else ""
                title_ctx = doc_titles.get(doc_title)
                if title_ctx and (item.metadata or {}).get("page", 1) != min(
                    (d.metadata or {}).get("page", 1) for d in req.documents if (d.metadata or {}).get("source") == doc_title
                ):
                    path_info += f" | Judul: {title_ctx}"
                abbr_note = annotation_for(chunk_text, doc_abbreviations.get(doc_title, {}))
                if abbr_note:
                    path_info += f" | Singkatan: {abbr_note}"
                if prefix:
                    contextual_header = f"[{doc_title}{page_info}{bab_info}{path_info}] {prefix}"
                else:
                    contextual_header = f"[{doc_title}{page_info}{bab_info}{path_info}]"

                enriched_text = f"{contextual_header}\n{chunk_text}" if not chunk_text.startswith("[") else chunk_text

                chunk_hash = hashlib.sha256(enriched_text.encode("utf-8")).hexdigest()
                tenant = (item.metadata or {}).get("tenant_id")
                id_seed = chunk_hash if not tenant else hashlib.sha256(f"{tenant}|{chunk_hash}".encode("utf-8")).hexdigest()
                deterministic_uuid = str(uuid.UUID(id_seed[:32]))
                meta = dict(item.metadata or {})
                meta["chunk_index"] = idx
                if heading_path:
                    meta["heading_path"] = heading_path
                meta.update(derive_fields(meta))  # section_ref + index_schema (lihat index_schema.py)
                meta["doc_hash"] = chunk_hash
                meta["parent_doc_id"] = hashlib.sha256((item.content or "").encode("utf-8")).hexdigest()[:16]
                meta["total_splits"] = len(splits)
                if len(splits) > 1 and len(item.content or "") <= 3000:
                    meta["parent_content"] = item.content
                meta["contextual_prefix_applied"] = bool(prefix)
                if prefix:
                    meta["contextual_prefix"] = prefix

                all_chunks.append(Document(
                    page_content=enriched_text,
                    metadata=meta,
                    id=deterministic_uuid
                ))

        # Tambahkan Macro Overview Anchor Layer
        all_chunks.extend(self._build_macro_overviews(req, all_chunks))

        source_names = list({
            item.metadata.get("source")
            for item in req.documents
            if item.metadata and item.metadata.get("source")
        })

        return all_chunks, rejected_chunks, security_warnings, source_names

    def _build_macro_overviews(self, req: IngestRequest, current_chunks: List[Document]) -> List[Document]:
        """Menyusun Macro Document Overview Layer untuk kueri skala makro/lintas bab."""
        overview_chunks: List[Document] = []
        source_names = list({
            item.metadata.get("source")
            for item in req.documents
            if item.metadata and item.metadata.get("source")
        })

        for doc_src in source_names:
            valid_chunks_for_doc = [
                c for c in current_chunks 
                if c.metadata.get("source") == doc_src
            ]
            if not valid_chunks_for_doc:
                continue

            matching_items = [
                d for d in req.documents
                if d.metadata and d.metadata.get("source") == doc_src
            ]
            if matching_items:
                total_pages = max([d.metadata.get("page", 1) for d in matching_items if d.metadata] or [len(matching_items)])
                full_corpus_text = " ".join([d.content for d in matching_items])
                full_upper = full_corpus_text.upper()

                macro_ident = extract_document_macro_identity(full_corpus_text, doc_src)
                intro_lines = []
                if macro_ident.get("judul"):
                    intro_lines.append(f"Identitas Dokumen: {macro_ident['judul']}")
                if macro_ident.get("tentang"):
                    intro_lines.append(f"Tentang / Pokok Regulasi: {macro_ident['tentang']}")

                # Cuplikan pembuka halaman pertama
                intro_texts = []
                for mi in matching_items[:2]:
                    clean = mi.content.strip()
                    if clean:
                        intro_texts.append(clean[:settings.MAX_INTRO_CHARS])

                if intro_lines:
                    combined_intro = "\n".join(intro_lines)
                else:
                    combined_intro = "\n".join(intro_texts) if intro_texts else f"Naskah resmi dokumen {doc_src}"

                found_regions = [r for r in settings.KNOWN_REGIONS if re.search(rf"\b{re.escape(r)}\b", full_upper)]
                found_babs = macro_ident.get("babs") or list(dict.fromkeys(re.findall(r'\bBAB\s+[IVXLCDM0-9]+', full_upper)))[:8]
                found_pasals = macro_ident.get("pasals", [])[:15]

                coverage_notes = []
                if found_regions:
                    coverage_notes.append(f"Cakupan Entitas Terdaftar ({len(found_regions)}): {', '.join(found_regions)}")
                if found_babs:
                    coverage_notes.append(f"Struktur Bab: {', '.join(found_babs)}")
                if found_pasals:
                    coverage_notes.append(f"Pasal Teridentifikasi: {', '.join(found_pasals)}")
                outline = collect_outline("\n".join(d.content or "" for d in matching_items))
                if outline:
                    coverage_notes.append(f"Struktur Dokumen ({len(outline)} bagian utama): {'; '.join(outline)}")
                if macro_ident.get("has_lampiran"):
                    coverage_notes.append("Memuat Lampiran Teknis dan Standar Operasional Prosedur (SOP).")

                coverage_str = "\n".join(coverage_notes) if coverage_notes else "Mencakup seluruh regulasi dan data tabel resmi yang tercantum di dalamnya."

                entity_suffix = "bukan hanya satu entitas tertentu." if found_regions else "secara komprehensif."
                numeric_profile = build_numeric_macro_profile(full_corpus_text, doc_src)
                extrema_section = f"\n\n{numeric_profile}" if numeric_profile else ""

                overview_text = (
                    f"IKHTISAR DOKUMEN & IDENTITAS RESMI [{doc_src}]:\n"
                    f"{combined_intro}\n\n"
                    f"CAKUPAN LENGKAP DOKUMEN (Total {total_pages} Halaman/Bagian):\n"
                    f"{coverage_str}\n"
                    f"PENTING: Dokumen ini merupakan satu kesatuan utuh yang mencakup seluruh ketentuan di atas, {entity_suffix}"
                    f"{extrema_section}"
                )

                overview_text = overview_text[:settings.MACRO_OVERVIEW_MAX_CHARS]
                is_inj, _ = self.guardrail_service.detect_prompt_injection(overview_text)
                if not is_inj:
                    overview_tenant = next(
                        (d.metadata.get("tenant_id") for d in matching_items if d.metadata and d.metadata.get("tenant_id")), None
                    )
                    chunk_hash = hashlib.sha256(f"overview_{overview_tenant or ''}_{doc_src}".encode("utf-8")).hexdigest()
                    det_uuid = str(uuid.UUID(chunk_hash[:32]))
                    overview_chunks.append(Document(
                        page_content=overview_text,
                        metadata={
                            "source": doc_src,
                            "doc_scope": "macro_summary",
                            "is_document_summary": True,
                            "has_numeric_profile": bool(numeric_profile),
                            "chunk_index": 0,
                            "doc_hash": chunk_hash,
                            **({"tenant_id": overview_tenant} if overview_tenant else {}),
                        },
                        id=det_uuid
                    ))

        return overview_chunks
