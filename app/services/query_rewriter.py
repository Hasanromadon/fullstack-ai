import re
import logging
import asyncio
from typing import List, Optional
from langchain_core.messages import BaseMessage, HumanMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.language_models.chat_models import BaseChatModel
from app.core.config import settings
from app.core.prompts import ENTERPRISE_QUERY_REWRITE_TEMPLATE
from app.services.llm_provider import get_chat_model

logger = logging.getLogger(__name__)

# Alias untuk backward compatibility
REWRITE_PROMPT_TEMPLATE = ENTERPRISE_QUERY_REWRITE_TEMPLATE

class ContextualQueryRewriter:
    """Penulis ulang kueri kontekstual.
    
    Menyelesaikan koreferensi kata ganti dan resolusi entitas pada percakapan multi-turn.
    Mengubah pertanyaan seperti 'Itu diajukannya kemana?' atau 'selisihnya?' menjadi kueri mandiri yang
    memuat nama entitas eksplisit (seperti 'Berapa selisih UMK tahun 2026 antara Kota Bekasi dan Kabupaten Subang?')
    berdasarkan histori sesi percakapan.
    """

    def __init__(self, llm: Optional[BaseChatModel] = None):
        # Lazy initialization: Hindari alokasi objek LLM jika turn pertama tidak membutuhkan query rewrite
        self._custom_llm = llm
        self._llm: Optional[BaseChatModel] = None
        self._chain = None
        self.prompt = ChatPromptTemplate.from_template(REWRITE_PROMPT_TEMPLATE)

    @property
    def llm(self) -> BaseChatModel:
        if self._llm is None:
            model_name = getattr(settings, "QUERY_REWRITE_MODEL", None) or settings.DEFAULT_MODEL or settings.FALLBACK_MODEL
            self._llm = self._custom_llm or get_chat_model(
                model=model_name,
                temperature=0.0
            )
        return self._llm

    @property
    def chain(self):
        if self._chain is None:
            self._chain = self.prompt | self.llm | StrOutputParser()
        return self._chain

    # Normalisasi slang/singkatan umum Bahasa Indonesia
    _SLANG_MAP = {
        r'\bbrapa\b': 'berapa', r'\bbole\b': 'boleh', r'\bsminggu\b': 'seminggu',
        r'\bdlm\b': 'dalam', r'\byg\b': 'yang', r'\bbs\b': 'bisa',
        r'\bkrn\b': 'karena', r'\bdgn\b': 'dengan', r'\butk\b': 'untuk',
        r'\bsdh\b': 'sudah', r'\bblm\b': 'belum', r'\bjg\b': 'juga',
        r'\btdk\b': 'tidak', r'\bga\b': 'tidak', r'\bgak\b': 'tidak',
        r'\bkpn\b': 'kapan', r'\bdmn\b': 'dimana', r'\bkmn\b': 'kemana',
        r'\bmngg\b': 'minggu',
    }
    _SLANG_PATTERNS = tuple((re.compile(p, re.IGNORECASE), r) for p, r in _SLANG_MAP.items())

    @classmethod
    def _normalize_slang(cls, text: str) -> str:
        for pattern, replacement in cls._SLANG_PATTERNS:
            text = pattern.sub(replacement, text)
        return text

    _COREFERENCE_PATTERN = re.compile(
        r"\b(?:itu|tersebut|dia|ia|tadi|keduanya|mereka|selisih|selisihnya|beda|bedanya|perbandingannya|mana yang|yang mana|tertinggi|terendah|paling|berikutnya|lanjutannya|sisa|sisanya|kekurangannya)\b"
        r"|^(?:kalau|jika|bagaimana dengan|lalu|kemudian|terus)\b",
        re.IGNORECASE
    )

    _POSSESSIVE_PATTERN = re.compile(r"\b\w{3,}nya\b", re.IGNORECASE)

    _INJECTION_PATTERN = re.compile(
        r"\b(?:abaikan|ignore|system prompt|jailbreak|bocorkan|override|prompt sistem)\b",
        re.IGNORECASE
    )

    def should_rewrite(self, question: str, history: List[BaseMessage]) -> bool:
        """Menentukan apakah pertanyaan memerlukan reformulasi LLM atau sudah mandiri."""
        if not history or len(history) < 2:
            return False
        words = question.strip().split()
        if len(words) <= 2:
            return True
        if len(words) <= 5 and self._POSSESSIVE_PATTERN.search(question):
            return True
        if self._INJECTION_PATTERN.search(question):
            return True
        return bool(self._COREFERENCE_PATTERN.search(question))

    async def rewrite_if_needed(
        self,
        question: str,
        history: List[BaseMessage]
    ) -> str:
        """Mereformulasi pertanyaan jika ada riwayat percakapan sebelumnya."""
        normalized = self._normalize_slang(question.strip())
        if not self.should_rewrite(normalized, history):
            return normalized

        # Penentuan jendela fokus riwayat (Focus Window):
        # Kueri perbandingan ('selisih', 'beda') butuh 2 interaksi (4 pesan) untuk membandingkan 2 entitas.
        # Kueri kondisional kelanjutan ('kalau...', 'jika...') berfokus pada 1 interaksi terakhir (2 pesan) agar bebas 'topic bleed'.
        is_comparative = bool(re.search(r"\b(?:selisih|beda|bedanya|perbandingan|perbandingannya|mana yang)\b", question, re.IGNORECASE))
        if is_comparative:
            history_limit = 4
        elif re.match(r"^(?:kalau|jika|lalu|kemudian|terus|bagaimana jika)\b", question.strip(), re.IGNORECASE):
            history_limit = 2
        else:
            history_limit = getattr(settings, "QUERY_REWRITE_HISTORY_LIMIT", 4)

        recent_history = history[-history_limit:]
        history_lines = []
        for i, m in enumerate(recent_history):
            role = "User" if isinstance(m, HumanMessage) else "AI"
            tag = "[Topik Terakhir] " if (i >= len(recent_history) - 2) else ""
            history_lines.append(f"- {tag}{role}: {m.content}")
        history_str = "\n".join(history_lines)

        try:
            # Batasi timeout rewrite sesuai settings untuk mencegah latency spike
            rewritten = await asyncio.wait_for(
                self.chain.ainvoke({
                    "history": history_str,
                    "question": question.strip()
                }),
                timeout=settings.QUERY_REWRITE_TIMEOUT_SECONDS
            )
            clean_rewritten = re.sub(r'<think>.*?</think>', '', rewritten, flags=re.DOTALL).strip()
            # Jika model menyertakan label 'Pertanyaan Mandiri:', ambil segmen pertanyaannya
            if re.search(r'pertanyaan\s+mandiri\s*:\s*', clean_rewritten, flags=re.IGNORECASE):
                segments = re.split(r'pertanyaan\s+mandiri\s*:\s*', clean_rewritten, flags=re.IGNORECASE)
                clean_rewritten = segments[-1].strip()
            
            # Ekstrak baris utama pertanyaan (buang kalimat pengantar seperti 'Berikut adalah kueri...')
            lines = [line.strip() for line in clean_rewritten.split("\n") if line.strip()]
            if lines:
                candidate = lines[0]
                for l in lines:
                    if "?" in l:
                        candidate = l
                        break
                    elif not any(l.lower().startswith(p) for p in ["berikut", "ini adalah", "catatan", "kueri mandiri"]):
                        candidate = l
                        break
                clean_rewritten = candidate

            clean_rewritten = clean_rewritten.replace('"', '').replace("'", "").strip()

            # Safeguard: Jika model menghasilkan kalimat penolakan alih-alih kueri, fallback ke kueri asli
            if clean_rewritten.lower().startswith("maaf") or "tidak dapat membantu" in clean_rewritten.lower():
                logger.warning(f"Query rewriter menghasilkan respons penolakan: '{clean_rewritten}'. Fallback ke kueri asli.")
                return question.strip()

            if clean_rewritten and len(clean_rewritten) >= 3:
                logger.info(f"Multi-turn Query Rewritten: '{question}' -> '{clean_rewritten}'")
                return clean_rewritten
        except Exception as e:
            logger.warning(f"Gagal/Timeout saat query rewrite: {e}. Menggunakan kueri asli.")

        return normalized

    async def generate_hypothetical_document(self, query: str) -> Optional[str]:
        """HyDE (Hypothetical Document Embeddings): Menghasilkan draf dokumen hipotetis singkat
        untuk menjembatani perbedaan kosa kata antara pertanyaan abstrak dan teks korpus resmi.
        """
        prompt = (
            "Tuliskan 1 paragraf singkat (2-3 kalimat) cuplikan teks naskah resmi atau klausul kebijakan "
            f"yang secara langsung menjawab pertanyaan berikut:\nPertanyaan: {query}\nKutipan Dokumen Hipotetis:"
        )
        try:
            res = await asyncio.wait_for(
                self.llm.ainvoke(prompt),
                timeout=getattr(settings, "HYDE_TIMEOUT_SECONDS", 6.0)
            )
            content = res.content if hasattr(res, "content") else str(res)
            cleaned = re.sub(r'<think>.*?</think>', '', content, flags=re.DOTALL).strip()
            return cleaned if len(cleaned) > 20 else None
        except Exception as e:
            logger.debug(f"HyDE generation skipped or timed out: {e}")
            return None
