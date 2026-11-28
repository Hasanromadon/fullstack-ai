"""Self-RAG Reflection & Self-Correction Engine.

Melakukan active reflection loop ketika grounding guard mendeteksi adanya
angka tak berdasar (ungrounded) atau nama entitas yang tertukar (mislabeled)
sebelum jawaban diserahkan ke pengguna.
"""

import logging
from typing import Iterable, List, Optional, Tuple
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

from app.core.config import settings
from app.services.llm_provider import get_chat_model
from app.services.rag.grounding import find_mislabeled_numbers, find_ungrounded_numbers

logger = logging.getLogger(__name__)

SELF_CORRECTION_SYSTEM_PROMPT = """Anda adalah asisten AI auditor fakta presisi tinggi.
Tugas Anda adalah MEMPERBAIKI draft jawaban yang terdeteksi mengandung halusinasi angka atau entitas.

KONTEKS DOKUMEN RESMI:
{context}

PERTANYAAN PENGGUNA:
{question}

DRAFT JAWABAN SEBELUMNYA (MENGANDUNG KESALAHAN):
{draft_answer}

PERINGATAN AUDIT FAKTA:
{audit_warning}

INSTRUKSI PERBAIKAN WAJIB:
1. Perbaiki jawaban agar HANYA mencantumkan fakta, angka, dan entitas yang tertulis EKSPLISIT pada konteks dokumen di atas.
2. HAPUS seluruh angka atau klaim yang terdeteksi tidak berdasar.
3. JANGAN mengarang atau memperkirakan angka baru. Jika dokumen tidak memuat angka yang dicari, nyatakan secara jujur bahwa informasinya tidak tercantum.
4. Tuliskan jawaban perbaikan secara lugas, ringkas, dan profesional.
"""


class SelfRAGReflector:
    """Mesin koreksi mandiri (Self-Correction) berbasis audit grounding."""

    def __init__(self, model_name: Optional[str] = None):
        self.model_name = model_name or settings.DEFAULT_MODEL or "qwen3.5:4b"
        self._chain = None

    @property
    def chain(self):
        if self._chain is None:
            prompt = ChatPromptTemplate.from_template(SELF_CORRECTION_SYSTEM_PROMPT)
            llm = get_chat_model(model=self.model_name, temperature=0.0)
            self._chain = prompt | llm | StrOutputParser()
        return self._chain

    def evaluate_and_format_audit(
        self, answer: str, contexts: Iterable[str], history_str: str = "", question: str = ""
    ) -> Tuple[List[str], List[str], str]:
        """Audit grounding draf jawaban dan bangun pesan peringatan jika ditemukan anomali."""
        ctx_list = list(contexts)
        grounding_scope = ctx_list + ([history_str] if history_str else []) + ([question] if question else [])
        ungrounded = find_ungrounded_numbers(answer, grounding_scope)
        mislabeled = find_mislabeled_numbers(answer, ctx_list)

        warnings = []
        if ungrounded:
            warnings.append(f"- Angka berikut tidak ditemukan di dokumen sumber: {', '.join(ungrounded)}")
        if mislabeled:
            warnings.append(f"- Angka berikut diasosiasikan dengan label/entitas yang salah: {', '.join(mislabeled)}")

        warning_text = "\n".join(warnings)
        return ungrounded, mislabeled, warning_text

    async def reflect_and_correct(
        self,
        draft_answer: str,
        context_str: str,
        contexts: List[str],
        question: str,
        history_str: str = "",
        max_attempts: int = 1,
    ) -> Tuple[str, bool]:
        """
        Menjalankan loop refleksi (Self-Correction Loop).
        Mengembalikan: (final_answer, was_corrected)
        """
        ungrounded, mislabeled, warning_text = self.evaluate_and_format_audit(
            draft_answer, contexts, history_str=history_str, question=question
        )

        if not ungrounded and not mislabeled:
            # Jawaban awal sudah valid dan grounded
            return draft_answer, False

        logger.warning(
            f"Self-RAG triggered: mendeteksi anomali pada draft jawaban. "
            f"Ungrounded: {ungrounded}, Mislabeled: {mislabeled}. Memulai koreksi mandiri..."
        )

        current_answer = draft_answer
        for attempt in range(max_attempts):
            try:
                corrected = await self.chain.ainvoke({
                    "context": context_str,
                    "question": question,
                    "draft_answer": current_answer,
                    "audit_warning": warning_text,
                })
                corrected = corrected.strip()
            except Exception as e:
                logger.error(f"Self-RAG critique invocation failed on attempt {attempt+1}: {e}")
                break

            # Verifikasi ulang hasil koreksi
            u2, m2, w2 = self.evaluate_and_format_audit(
                corrected, contexts, history_str=history_str, question=question
            )
            if not u2 and not m2:
                logger.info(f"Self-RAG sukses: jawaban berhasil dikoreksi mandiri pada attempt {attempt+1}.")
                return corrected, True

            current_answer = corrected
            warning_text = w2

        # Jika setelah loop refleksi masih gagal, tolak secara aman
        logger.warning("Self-RAG loop gagal menuntaskan halusinasi; menolak jawaban secara aman.")
        return settings.NOT_FOUND_MESSAGE, False


_default_reflector = SelfRAGReflector()


async def apply_self_rag_reflection(
    draft_answer: str,
    context_str: str,
    contexts: List[str],
    question: str,
    history_str: str = "",
) -> Tuple[str, bool]:
    """Helper global untuk menjalankan Self-RAG reflection."""
    return await _default_reflector.reflect_and_correct(
        draft_answer=draft_answer,
        context_str=context_str,
        contexts=contexts,
        question=question,
        history_str=history_str,
    )
