"""Fabrik terpadu penyedia model bahasa (LLM Provider Factory).

Mendukung provider 'ollama' (bawaan lokal) dan 'openai_compatible'
(layanan lokal/cloud yang kompatibel dengan protokol OpenAI).
"""

from typing import Any
import openai
from langchain_core.language_models.chat_models import BaseChatModel
from app.core.config import settings


def keep_alive_seconds() -> int:
    """Konversi OLLAMA_KEEP_ALIVE ('2m', '30s', '1h', atau detik) ke integer detik."""
    raw = str(settings.OLLAMA_KEEP_ALIVE).strip().lower()
    units = {"s": 1, "m": 60, "h": 3600}
    return int(raw[:-1]) * units[raw[-1]] if raw and raw[-1] in units else int(raw)


def resolve_fallback_model() -> "str | None":
    """Model cadangan, atau None bila tidak dikonfigurasi / sama dengan model utama."""
    fallback = (settings.FALLBACK_MODEL or "").strip()
    return fallback if fallback and fallback != settings.DEFAULT_MODEL else None


def get_chat_model(
    model: str,
    temperature: float = 0.0,
    **kwargs: Any
) -> BaseChatModel:
    """Mengembalikan instance Chat Model LangChain sesuai konfigurasi provider saat ini."""
    provider = (settings.LLM_PROVIDER or "").lower().strip()

    if provider == "ollama":
        from langchain_ollama import ChatOllama

        reasoning = kwargs.pop("reasoning", False)
        kwargs.setdefault("keep_alive", settings.OLLAMA_KEEP_ALIVE)
        max_tokens = kwargs.pop("max_tokens", None)
        if max_tokens:
            kwargs.setdefault("num_predict", max_tokens)
        return ChatOllama(
            model=model,
            base_url=settings.OLLAMA_BASE_URL,
            temperature=temperature,
            reasoning=reasoning,
            **kwargs
        )

    elif provider == "openai_compatible":
        if not settings.LLM_BASE_URL:
            raise ValueError(
                "Pengaturan LLM_BASE_URL wajib diisi saat LLM_PROVIDER bernilai 'openai_compatible'"
            )

        from langchain_openai import ChatOpenAI

        api_key = settings.LLM_API_KEY or "none"
        return ChatOpenAI(
            model=model,
            base_url=settings.LLM_BASE_URL,
            api_key=api_key,
            temperature=temperature,
            **kwargs
        )

    else:
        raise ValueError(
            f"Provider LLM '{settings.LLM_PROVIDER}' tidak dikenal. Provider yang didukung: 'ollama', 'openai_compatible'"
        )


def get_openai_client() -> openai.AsyncOpenAI:
    """Mengembalikan klien AsyncOpenAI sesuai konfigurasi provider saat ini."""
    provider = (settings.LLM_PROVIDER or "").lower().strip()

    if provider == "ollama":
        base_url = f"{settings.OLLAMA_BASE_URL.rstrip('/')}/v1"
        return openai.AsyncOpenAI(
            base_url=base_url,
            api_key="ollama",
        )

    elif provider == "openai_compatible":
        if not settings.LLM_BASE_URL:
            raise ValueError(
                "Pengaturan LLM_BASE_URL wajib diisi saat LLM_PROVIDER bernilai 'openai_compatible'"
            )

        api_key = settings.LLM_API_KEY or "none"
        return openai.AsyncOpenAI(
            base_url=settings.LLM_BASE_URL,
            api_key=api_key,
        )

    else:
        raise ValueError(
            f"Provider LLM '{settings.LLM_PROVIDER}' tidak dikenal. Provider yang didukung: 'ollama', 'openai_compatible'"
        )
