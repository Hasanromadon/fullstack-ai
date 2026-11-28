"""Pengujian unit fabrik provider LLM (app/services/llm_provider.py) tanpa akses jaringan."""

import pytest
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI
from openai import AsyncOpenAI

from app.core.config import settings
from app.services.llm_provider import get_chat_model, get_openai_client


def test_default_provider_is_ollama():
    """Memastikan konfigurasi bawaan sistem adalah provider ollama."""
    assert settings.LLM_PROVIDER == "ollama"
    model = get_chat_model("qwen3.5:4b")
    assert isinstance(model, ChatOllama)
    assert model.model == "qwen3.5:4b"
    assert model.base_url == settings.OLLAMA_BASE_URL


def test_ollama_openai_client(monkeypatch: pytest.MonkeyPatch):
    """Memastikan get_openai_client mengembalikan klien AsyncOpenAI dengan base_url ollama /v1."""
    monkeypatch.setattr(settings, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://localhost:11434")

    client = get_openai_client()
    assert isinstance(client, AsyncOpenAI)
    assert str(client.base_url).rstrip("/") == "http://localhost:11434/v1"
    assert client.api_key == "ollama"


def test_openai_compatible_chat_model(monkeypatch: pytest.MonkeyPatch):
    """Memastikan provider openai_compatible menghasilkan ChatOpenAI dengan URL dan API key yang sesuai."""
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai_compatible")
    monkeypatch.setattr(settings, "LLM_BASE_URL", "https://api.together.xyz/v1")
    monkeypatch.setattr(settings, "LLM_API_KEY", "sk-custom-secret-key")

    model = get_chat_model("meta-llama/Llama-3-70b-chat", temperature=0.7)
    assert isinstance(model, ChatOpenAI)
    assert model.model_name == "meta-llama/Llama-3-70b-chat"
    assert model.openai_api_base == "https://api.together.xyz/v1"
    assert model.openai_api_key.get_secret_value() == "sk-custom-secret-key"
    assert model.temperature == 0.7


def test_openai_compatible_client(monkeypatch: pytest.MonkeyPatch):
    """Memastikan get_openai_client pada provider openai_compatible meneruskan URL dan API key."""
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai_compatible")
    monkeypatch.setattr(settings, "LLM_BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setattr(settings, "LLM_API_KEY", "sk-proj-xyz123")

    client = get_openai_client()
    assert isinstance(client, AsyncOpenAI)
    assert str(client.base_url).rstrip("/") == "https://api.openai.com/v1"
    assert client.api_key == "sk-proj-xyz123"


def test_openai_compatible_missing_base_url_raises_error(monkeypatch: pytest.MonkeyPatch):
    """Memastikan ValueError dilempar jika provider openai_compatible tanpa LLM_BASE_URL."""
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai_compatible")
    monkeypatch.setattr(settings, "LLM_BASE_URL", None)

    with pytest.raises(ValueError, match="LLM_BASE_URL wajib diisi"):
        get_chat_model("gpt-4o")

    with pytest.raises(ValueError, match="LLM_BASE_URL wajib diisi"):
        get_openai_client()


def test_unknown_provider_raises_error(monkeypatch: pytest.MonkeyPatch):
    """Memastikan provider tidak dikenal melempar ValueError dengan pesan jelas."""
    monkeypatch.setattr(settings, "LLM_PROVIDER", "custom_unknown")

    with pytest.raises(ValueError, match="tidak dikenal"):
        get_chat_model("some-model")

    with pytest.raises(ValueError, match="tidak dikenal"):
        get_openai_client()


def test_openai_compatible_bind_tools(monkeypatch: pytest.MonkeyPatch):
    """Memastikan ChatOpenAI mendukung bind_tools tanpa koneksi jaringan."""
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai_compatible")
    monkeypatch.setattr(settings, "LLM_BASE_URL", "https://api.fake-provider.com/v1")
    monkeypatch.setattr(settings, "LLM_API_KEY", "fake-key")

    model = get_chat_model("gpt-4o-mini")
    dummy_tools = [{"type": "function", "function": {"name": "sample_tool", "description": "sample description"}}]
    model_with_tools = model.bind_tools(dummy_tools)
    assert hasattr(model_with_tools, "invoke")



def test_ollama_chat_model_receives_output_token_cap(monkeypatch):
    from app.core.config import settings
    from app.services.llm_provider import get_chat_model

    monkeypatch.setattr(settings, "LLM_PROVIDER", "ollama")
    model = get_chat_model(model="qwen3.5:4b", max_tokens=321)
    assert model.num_predict == 321
