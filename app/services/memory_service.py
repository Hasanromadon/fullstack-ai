import time
import uuid
import json
import logging
import threading
from abc import ABC, abstractmethod
from typing import Dict, List, Optional
from pydantic import BaseModel, Field
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage
from app.core.config import settings
from app.core.tenant_scope import scope_key

logger = logging.getLogger(__name__)

class SessionData(BaseModel):
    session_id: str
    messages: List[Dict[str, str]] = Field(default_factory=list)
    created_at: float = Field(default_factory=time.time)
    last_active: float = Field(default_factory=time.time)


class BaseSessionStore(ABC):
    """Abstraksi penyimpanan sesi percakapan."""

    @abstractmethod
    def get_or_create_session(self, session_id: Optional[str] = None) -> str:
        pass

    @abstractmethod
    def get_history(self, session_id: str, max_messages: int = 10) -> List[Dict[str, str]]:
        pass

    @abstractmethod
    def add_interaction(self, session_id: str, user_content: str, ai_content: str, max_messages: int = 10) -> None:
        pass

    @abstractmethod
    def clear_session(self, session_id: str) -> bool:
        pass


class InMemorySessionStore(BaseSessionStore):
    """Thread-safe In-Memory Session Store dengan proteksi mutex lock."""

    def __init__(self):
        self._sessions: Dict[str, SessionData] = {}
        self._lock = threading.Lock()

    def _evict_if_needed(self) -> None:
        overflow = len(self._sessions) - settings.SESSION_MAX_IN_MEMORY
        if overflow > 0:
            for sid in sorted(self._sessions, key=lambda k: self._sessions[k].last_active)[:overflow]:
                del self._sessions[sid]

    def get_or_create_session(self, session_id: Optional[str] = None) -> str:
        with self._lock:
            if not session_id or session_id.strip() == "":
                session_id = str(uuid.uuid4())
            if session_id not in self._sessions:
                self._sessions[session_id] = SessionData(session_id=session_id)
                self._evict_if_needed()
            return session_id

    def get_history(self, session_id: str, max_messages: int = 10) -> List[Dict[str, str]]:
        with self._lock:
            if session_id not in self._sessions:
                return []
            session = self._sessions[session_id]
            session.last_active = time.time()
            return session.messages[-max_messages:]

    def add_interaction(self, session_id: str, user_content: str, ai_content: str, max_messages: int = 10) -> None:
        with self._lock:
            if session_id not in self._sessions:
                self._sessions[session_id] = SessionData(session_id=session_id)
                self._evict_if_needed()
            session = self._sessions[session_id]
            session.messages.append({"role": "user", "content": user_content})
            session.messages.append({"role": "assistant", "content": ai_content})
            session.last_active = time.time()
            if len(session.messages) > max_messages:
                session.messages = session.messages[-max_messages:]

    def clear_session(self, session_id: str) -> bool:
        with self._lock:
            if session_id in self._sessions:
                del self._sessions[session_id]
                return True
            return False


class RedisSessionStore(BaseSessionStore):
    """Distributed Redis Session Store dengan auto-expiring TTL dan graceful In-Memory fallback."""

    def __init__(self, redis_url: str, ttl_seconds: int = 86400):
        import redis  # Lazy import
        self.ttl = ttl_seconds
        self.key_prefix = "session:"
        self._fallback_store = InMemorySessionStore()
        try:
            self.client = redis.Redis.from_url(redis_url, decode_responses=True)
            self.client.ping()
        except Exception as e:
            logger.warning(f"Redis tidak dapat dihubungi saat inisialisasi: {e}. Beralih ke fallback.")
            self.client = None

    def _get_key(self, session_id: str) -> str:
        return f"{self.key_prefix}{session_id}"

    def get_or_create_session(self, session_id: Optional[str] = None) -> str:
        if not session_id or session_id.strip() == "":
            session_id = str(uuid.uuid4())
        if not self.client:
            return self._fallback_store.get_or_create_session(session_id)
        try:
            key = self._get_key(session_id)
            if not self.client.exists(key):
                # Inisialisasi payload kosong dan set TTL 24 jam
                self.client.set(key, json.dumps([]), ex=self.ttl)
            return session_id
        except Exception as e:
            logger.warning(f"Redis get_or_create_session error: {e}. Menggunakan fallback.")
            return self._fallback_store.get_or_create_session(session_id)

    def get_history(self, session_id: str, max_messages: int = 10) -> List[Dict[str, str]]:
        if not self.client:
            return self._fallback_store.get_history(session_id, max_messages)
        try:
            key = self._get_key(session_id)
            raw = self.client.get(key)
            if not raw:
                return self._fallback_store.get_history(session_id, max_messages)
            msgs: List[Dict[str, str]] = json.loads(raw)
            # Perbarui waktu kedaluwarsa sesi (sliding expiry)
            self.client.expire(key, self.ttl)
            return msgs[-max_messages:]
        except Exception as e:
            logger.warning(f"Redis get_history error: {e}. Menggunakan fallback.")
            return self._fallback_store.get_history(session_id, max_messages)

    def add_interaction(self, session_id: str, user_content: str, ai_content: str, max_messages: int = 10) -> None:
        self._fallback_store.add_interaction(session_id, user_content, ai_content, max_messages)
        if not self.client:
            return
        try:
            key = self._get_key(session_id)
            raw = self.client.get(key)
            msgs: List[Dict[str, str]] = []
            if raw:
                try:
                    msgs = json.loads(raw)
                except Exception:
                    msgs = []
            msgs.append({"role": "user", "content": user_content})
            msgs.append({"role": "assistant", "content": ai_content})
            if len(msgs) > max_messages:
                msgs = msgs[-max_messages:]
            self.client.set(key, json.dumps(msgs), ex=self.ttl)
        except Exception as e:
            logger.warning(f"Redis add_interaction error: {e}. Data tersimpan di fallback.")

    def clear_session(self, session_id: str) -> bool:
        self._fallback_store.clear_session(session_id)
        if not self.client:
            return True
        try:
            key = self._get_key(session_id)
            return bool(self.client.delete(key))
        except Exception as e:
            logger.warning(f"Redis clear_session error: {e}")
            return True


class SessionMemoryService:
    """Manajer memori sesi dengan jendela geser.
    Mempertahankan memori percakapan multi-turn untuk AI Agent dan RAG.
    Mendukung pluggable store (In-Memory atau Redis).
    """

    def __init__(
        self,
        max_history_turns: int = 5,
        store: Optional[BaseSessionStore] = None
    ):
        self.max_messages = max_history_turns * 2
        if store is not None:
            self.store = store
        elif settings.REDIS_URL:
            try:
                redis_store = RedisSessionStore(settings.REDIS_URL)
                redis_store.client.ping()
                self.store = redis_store
                logger.info(f"SessionMemoryService terhubung ke Redis: {settings.REDIS_URL}")
            except Exception as e:
                logger.warning(f"Gagal menghubungkan ke Redis, fallback ke InMemoryStore: {e}")
                self.store = InMemorySessionStore()
        else:
            self.store = InMemorySessionStore()

    def get_or_create_session(self, session_id: Optional[str] = None, tenant_id: Optional[str] = None) -> str:
        """Mengembalikan session_id mentah; penyimpanan di balik layar di-namespace per tenant."""
        if not session_id or not session_id.strip():
            session_id = str(uuid.uuid4())
        self.store.get_or_create_session(scope_key(tenant_id, session_id))
        return session_id

    def get_history_messages(self, session_id: str, tenant_id: Optional[str] = None) -> List[BaseMessage]:
        raw_msgs = self.store.get_history(scope_key(tenant_id, session_id), self.max_messages)
        history: List[BaseMessage] = []
        for msg in raw_msgs:
            role = msg.get("role")
            content = msg.get("content", "")
            if role == "user":
                history.append(HumanMessage(content=content))
            elif role == "assistant":
                history.append(AIMessage(content=content))
        return history

    def add_interaction(self, session_id: str, user_content: str, ai_content: str, tenant_id: Optional[str] = None) -> None:
        self.store.add_interaction(scope_key(tenant_id, session_id), user_content, ai_content, self.max_messages)

    def clear_session(self, session_id: str, tenant_id: Optional[str] = None) -> bool:
        return self.store.clear_session(scope_key(tenant_id, session_id))
