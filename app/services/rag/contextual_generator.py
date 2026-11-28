"""Generator prefiks Contextual Retrieval (pola Anthropic).

Modul ini bertanggung jawab menghasilkan prefiks kontekstual singkat (50-60 token)
untuk chunk dokumen naratif panjang guna memangkas retrieval failure tanpa
merusak struktur chunk tabel atau data tabular yang sudah self-contained.
"""

import re
import asyncio
import logging
from typing import Dict, Any, Optional

from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.output_parsers import StrOutputParser

from app.core.config import settings
from app.services.llm_provider import get_chat_model

logger = logging.getLogger(__name__)

ANTHROPIC_CONTEXTUAL_SYSTEM_PROMPT = (
    "Anda adalah asisten AI yang bertugas memberikan konteks ringkas (situational context) "
    "untuk meningkatkan akurasi temu-kembali (retrieval) dokumen naskah naskah resmi/SOP.\n"
    "Berikan konteks situasional 1-2 kalimat (maksimal 50 kata) yang menjelaskan posisi "
    "dan topik chunk ini di dalam keseluruhan dokumen induk.\n"
    "ATURAN: Hanya keluarkan konteks tersebut tanpa kata pengantar, tanpa tanda kutip, dan tanpa penjelasan tambahan."
)

ANTHROPIC_CONTEXTUAL_USER_TEMPLATE = """<document>
{document_context}
</document>

Berikut adalah bagian teks (chunk) yang ingin disematkan konteksnya:
<chunk>
{chunk_text}
</chunk>

Berikan ringkasan konteks situasional 1-2 kalimat untuk chunk di atas:"""


class ContextualPrefixGenerator:
    """Generator prefiks kontekstual menggunakan LLM/SLM lokal dengan graceful fallback."""

    def __init__(
        self,
        model: Optional[str] = None,
        max_prefix_tokens: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
    ):
        self.model = model or settings.CONTEXTUAL_SLM_MODEL
        self.max_prefix_tokens = max_prefix_tokens or settings.CONTEXTUAL_MAX_PREFIX_TOKENS
        self.timeout_seconds = timeout_seconds or settings.CONTEXTUAL_TIMEOUT_SECONDS

    @staticmethod
    def should_apply_contextual_prefix(metadata: Optional[Dict[str, Any]], chunk_text: str) -> bool:
        """Menentukan apakah chunk layak diberi prefiks kontekstual.

        Tabel terstruktur, baris records (XLSX/CSV), dan teks terlalu pendek dilewati (bypass),
        karena sudah self-contained dan penambahan narasi LLM justru dapat mendegradasi precision tabel.
        """
        if not chunk_text or len(chunk_text.strip()) < 50:
            return False

        if not metadata:
            metadata = {}

        # 1. Bypass data tabel & records
        if metadata.get("contains_table") is True or metadata.get("is_table_record") is True:
            return False

        extraction_mode = str(metadata.get("extraction_mode", ""))
        if extraction_mode.endswith("_records") or "records" in extraction_mode:
            return False

        # 2. Deteksi teks berbentuk tabel markdown (| col | col |)
        lines = [line.strip() for line in chunk_text.strip().splitlines() if line.strip()]
        table_separator_count = sum(1 for line in lines if re.match(r"^\|?\s*[-:]+\s*\|", line))
        if table_separator_count > 0:
            return False

        # 3. Bypass macro overview summary chunk
        if metadata.get("is_document_summary") is True or metadata.get("doc_scope") == "macro_summary":
            return False

        return True

    def build_prompt_messages(self, document_context: str, chunk_text: str) -> list:
        """Menyusun pesan prompt untuk LLM contextualizer."""
        clean_doc_context = (document_context or "").strip()[: settings.MAX_INTRO_CHARS * 2]
        clean_chunk = (chunk_text or "").strip()
        user_content = ANTHROPIC_CONTEXTUAL_USER_TEMPLATE.format(
            document_context=clean_doc_context,
            chunk_text=clean_chunk,
        )
        return [
            SystemMessage(content=ANTHROPIC_CONTEXTUAL_SYSTEM_PROMPT),
            HumanMessage(content=user_content),
        ]

    async def generate_chunk_prefix(
        self,
        document_context: str,
        chunk_text: str,
        timeout: Optional[float] = None,
    ) -> Optional[str]:
        """Menghasilkan prefiks 50 token secara asinkron dengan guardrail timeout & fallback."""
        if not settings.CONTEXTUAL_PREFIX_ENABLED:
            return None

        effective_timeout = timeout or self.timeout_seconds
        try:
            llm = get_chat_model(model=self.model, temperature=0.0)
            messages = self.build_prompt_messages(document_context, chunk_text)
            chain = llm | StrOutputParser()

            raw_prefix = await asyncio.wait_for(
                chain.ainvoke(messages),
                timeout=effective_timeout,
            )

            prefix = (raw_prefix or "").strip()
            # Pembersihan tag atau kutip yang tidak diinginkan
            prefix = re.sub(r'^(Konteks|Ringkasan|Catatan):\s*', '', prefix, flags=re.IGNORECASE)
            prefix = prefix.strip(' "\'\n\r')

            # Batasi kata maksimal sesuai batas konfigurasi
            words = prefix.split()
            if len(words) > self.max_prefix_tokens:
                prefix = " ".join(words[: self.max_prefix_tokens]) + "..."

            return prefix if prefix else None

        except asyncio.TimeoutError:
            logger.warning(
                f"Contextual prefix generator timeout ({effective_timeout}s) untuk model '{self.model}'. Fallback ke header statis."
            )
            return None
        except Exception as e:
            logger.warning(f"Contextual prefix generator gagal: {e}. Fallback ke header statis.")
            return None
