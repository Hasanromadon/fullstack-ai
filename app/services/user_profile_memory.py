"""Personalized Long-Term Memory Service (Mem0 / Hindsight Pattern).

Menyediakan penyimpanan dan ekstraksi memori profil pengguna jangka panjang
(identitas, jabatan/role, preferensi format, batasan) yang bertahan lintas sesi.
"""

import json
import logging
import re
import threading
import time
import uuid
from abc import ABC, abstractmethod
from typing import Dict, List, Optional
from pydantic import BaseModel, Field
from app.core.config import settings

logger = logging.getLogger(__name__)


class UserFact(BaseModel):
    """Fakta atomik memori pengguna jangka panjang."""
    fact_id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    category: str = Field(default="general", description="identity | role | preference | constraint | context")
    fact: str = Field(..., description="Isi fakta atau preferensi profil")
    created_at: float = Field(default_factory=time.time)
    source_session: Optional[str] = None


class BaseUserProfileStore(ABC):
    """Abstraksi penyimpanan fakta profil pengguna."""

    @abstractmethod
    def get_facts(self, user_id: str) -> List[UserFact]:
        pass

    @abstractmethod
    def save_fact(self, user_id: str, fact: UserFact) -> None:
        pass

    @abstractmethod
    def delete_fact(self, user_id: str, fact_id: str) -> bool:
        pass

    @abstractmethod
    def clear(self, user_id: str) -> bool:
        pass


class InMemoryUserProfileStore(BaseUserProfileStore):
    """Thread-safe In-Memory User Profile Store."""

    def __init__(self):
        self._profiles: Dict[str, Dict[str, UserFact]] = {}
        self._lock = threading.Lock()

    def get_facts(self, user_id: str) -> List[UserFact]:
        with self._lock:
            return list(self._profiles.get(user_id, {}).values())

    def save_fact(self, user_id: str, fact: UserFact) -> None:
        with self._lock:
            if user_id not in self._profiles:
                self._profiles[user_id] = {}
            self._profiles[user_id][fact.fact_id] = fact

    def delete_fact(self, user_id: str, fact_id: str) -> bool:
        with self._lock:
            if user_id in self._profiles and fact_id in self._profiles[user_id]:
                del self._profiles[user_id][fact_id]
                return True
            return False

    def clear(self, user_id: str) -> bool:
        with self._lock:
            if user_id in self._profiles:
                del self._profiles[user_id]
                return True
            return False


class RedisUserProfileStore(BaseUserProfileStore):
    """Distributed Redis User Profile Store dengan fallback in-memory."""

    def __init__(self, redis_url: str):
        import redis
        self.key_prefix = "user_profile:"
        self._fallback = InMemoryUserProfileStore()
        try:
            self.client = redis.Redis.from_url(redis_url, decode_responses=True)
            self.client.ping()
        except Exception as e:
            logger.warning(f"Redis UserProfileStore offline: {e}. Menggunakan in-memory fallback.")
            self.client = None

    def _key(self, user_id: str) -> str:
        return f"{self.key_prefix}{user_id}:facts"

    def get_facts(self, user_id: str) -> List[UserFact]:
        if not self.client:
            return self._fallback.get_facts(user_id)
        try:
            raw = self.client.hgetall(self._key(user_id))
            return [UserFact.model_validate_json(v) for v in raw.values()]
        except Exception as e:
            logger.warning(f"Redis get_facts error: {e}")
            return self._fallback.get_facts(user_id)

    def save_fact(self, user_id: str, fact: UserFact) -> None:
        self._fallback.save_fact(user_id, fact)
        if not self.client:
            return
        try:
            self.client.hset(self._key(user_id), fact.fact_id, fact.model_dump_json())
        except Exception as e:
            logger.warning(f"Redis save_fact error: {e}")

    def delete_fact(self, user_id: str, fact_id: str) -> bool:
        self._fallback.delete_fact(user_id, fact_id)
        if not self.client:
            return True
        try:
            return bool(self.client.hdel(self._key(user_id), fact_id))
        except Exception as e:
            logger.warning(f"Redis delete_fact error: {e}")
            return True

    def clear(self, user_id: str) -> bool:
        self._fallback.clear(user_id)
        if not self.client:
            return True
        try:
            return bool(self.client.delete(self._key(user_id)))
        except Exception as e:
            logger.warning(f"Redis clear profile error: {e}")
            return True


_IDENTITY_PATTERNS = [
    re.compile(r"\b(?:nama saya(?: adalah)?|panggil saya|saya bernama)\s+([A-Z][a-zA-Z\s]{2,30})", re.IGNORECASE),
    re.compile(r"\b(?:my name is|i am called)\s+([A-Z][a-zA-Z\s]{2,30})", re.IGNORECASE),
]

_ROLE_PATTERNS = [
    re.compile(r"\b(?:posisi saya|jabatan saya|saya bekerja sebagai|saya adalah|role saya)\s+([^,.\n]{3,60})", re.IGNORECASE),
    re.compile(r"\b(?:i work as|my role is|my position is)\s+([^,.\n]{3,60})", re.IGNORECASE),
]

_PREF_PATTERNS = [
    re.compile(r"\b(?:tolong|mohon|harap|saya suka|utamakan)\s+(?:jawab|respons|sajikan)?\s*(?:dalam|dengan)?\s*(format poin|tabel|singkat|ringkas|detail|bahasa indonesia|bahasa inggris)[^,.\n]*", re.IGNORECASE),
    re.compile(r"\b(?:please answer in|prefer)\s+(bullet points|table|concise|brief|detailed)[^,.\n]*", re.IGNORECASE),
]

_CONSTRAINT_PATTERNS = [
    re.compile(r"\b(?:jangan|dilarang|hindari)\s+(?:menyebut|menggunakan|menampilkan)\s+([^,.\n]{3,50})", re.IGNORECASE),
]


def extract_facts_from_text(text: str) -> List[Dict[str, str]]:
    """Mengekstrak fakta profil secara deterministik dan berlatensi sub-milidetik."""
    results = []
    for pat in _IDENTITY_PATTERNS:
        m = pat.search(text)
        if m:
            val = m.group(1).strip()
            results.append({"category": "identity", "fact": f"Nama pengguna adalah {val}."})
            break

    for pat in _ROLE_PATTERNS:
        m = pat.search(text)
        if m:
            val = m.group(1).strip()
            results.append({"category": "role", "fact": f"Pengguna menjabat/bekerja sebagai {val}."})
            break

    for pat in _PREF_PATTERNS:
        m = pat.search(text)
        if m:
            val = m.group(0).strip()
            results.append({"category": "preference", "fact": f"Preferensi jawaban: {val}."})
            break

    for pat in _CONSTRAINT_PATTERNS:
        m = pat.search(text)
        if m:
            val = m.group(1).strip()
            results.append({"category": "constraint", "fact": f"Batasan pengguna: Hindari {val}."})
            break

    return results


class UserProfileMemoryService:
    """Manajer Memori Profil Pengguna Jangka Panjang (Mem0 Pattern)."""

    def __init__(self, store: Optional[BaseUserProfileStore] = None):
        if store is not None:
            self.store = store
        elif settings.REDIS_URL:
            try:
                self.store = RedisUserProfileStore(settings.REDIS_URL)
            except Exception as e:
                logger.warning(f"Fallback UserProfileStore ke InMemory: {e}")
                self.store = InMemoryUserProfileStore()
        else:
            self.store = InMemoryUserProfileStore()

    def get_facts(self, user_id: str) -> List[UserFact]:
        return self.store.get_facts(user_id)

    def add_fact(self, user_id: str, fact: str, category: str = "general", source_session: Optional[str] = None) -> UserFact:
        existing = self.get_facts(user_id)
        # Deduplication check: jika fakta serupa dalam kategori yang sama sudah ada, abaikan atau update
        fact_norm = re.sub(r"\s+", " ", fact.strip().lower())
        for ex in existing:
            if ex.category == category:
                ex_norm = re.sub(r"\s+", " ", ex.fact.strip().lower())
                if fact_norm == ex_norm or (category in ("identity", "role") and fact_norm in ex_norm):
                    return ex

        new_fact = UserFact(
            category=category,
            fact=fact.strip(),
            source_session=source_session,
        )
        self.store.save_fact(user_id, new_fact)
        logger.info(f"Learned new user fact for [{user_id}] ({category}): {fact}")
        return new_fact

    def extract_and_remember(self, user_id: str, text: str, source_session: Optional[str] = None) -> List[UserFact]:
        extracted = extract_facts_from_text(text)
        saved = []
        for item in extracted:
            saved_fact = self.add_fact(
                user_id=user_id,
                fact=item["fact"],
                category=item["category"],
                source_session=source_session,
            )
            saved.append(saved_fact)
        return saved

    def delete_fact(self, user_id: str, fact_id: str) -> bool:
        return self.store.delete_fact(user_id, fact_id)

    def clear_profile(self, user_id: str) -> bool:
        return self.store.clear(user_id)

    def build_profile_directive(self, user_id: str) -> str:
        """Menyusun blok XML konteks profil pengguna untuk disuntikkan ke prompt RAG."""
        if not user_id:
            return ""
        facts = self.get_facts(user_id)
        if not facts:
            return ""
        lines = [f'<user_profile user_id="{user_id}">', "PROFIL DAN PREFERENSI PENGGUNA TERVERIFIKASI:"]
        for f in facts:
            lines.append(f"- [{f.category.upper()}]: {f.fact}")
        lines.append(
            "PANDUAN PERSONALISASI: Sesuaikan gaya bahasa dan format dengan preferensi di atas "
            "tanpa pernah mengorbankan kebenaran faktual dari dokumen resmi."
        )
        lines.append("</user_profile>\n")
        return "\n".join(lines)
