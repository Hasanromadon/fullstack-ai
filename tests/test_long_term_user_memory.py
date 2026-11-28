"""Unit tests untuk Personalized Long-Term Memory Layer (Mem0 / Hindsight Pattern)."""

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.services.user_profile_memory import (
    UserFact,
    InMemoryUserProfileStore,
    UserProfileMemoryService,
    extract_facts_from_text,
)
from app.services.rag.prompt_builder import RAGPromptBuilder


def test_atomic_fact_extraction():
    # 1. Identity extraction
    text_1 = "Halo, nama saya Budi Prasetyo. Tolong jelaskan aturan cuti."
    facts_1 = extract_facts_from_text(text_1)
    assert any(f["category"] == "identity" and "Budi Prasetyo" in f["fact"] for f in facts_1)

    # 2. Role extraction
    text_2 = "Posisi saya Kepala Subbagian Kepegawaian di Bappeda."
    facts_2 = extract_facts_from_text(text_2)
    assert any(f["category"] == "role" and "Kepala Subbagian Kepegawaian di Bappeda" in f["fact"] for f in facts_2)

    # 3. Preference extraction
    text_3 = "Tolong jawab dalam format poin yang ringkas."
    facts_3 = extract_facts_from_text(text_3)
    assert any(f["category"] == "preference" and "format poin" in f["fact"].lower() for f in facts_3)

    # 4. Constraint extraction
    text_4 = "Jangan menyebut nominal gaji pokok pegawai."
    facts_4 = extract_facts_from_text(text_4)
    assert any(f["category"] == "constraint" and "nominal gaji pokok" in f["fact"].lower() for f in facts_4)


def test_user_profile_in_memory_store():
    store = InMemoryUserProfileStore()
    service = UserProfileMemoryService(store=store)
    user_id = "test_user_42"

    # Save facts
    f1 = service.add_fact(user_id, "Nama pengguna adalah Budi.", category="identity")
    f2 = service.add_fact(user_id, "Pengguna menjabat Analis Keuangan Bappeda.", category="role")

    facts = service.get_facts(user_id)
    assert len(facts) == 2
    assert {f.fact_id for f in facts} == {f1.fact_id, f2.fact_id}

    # Delete specific fact
    deleted = service.delete_fact(user_id, f1.fact_id)
    assert deleted is True
    assert len(service.get_facts(user_id)) == 1

    # Clear profile
    cleared = service.clear_profile(user_id)
    assert cleared is True
    assert len(service.get_facts(user_id)) == 0


def test_deduplication_and_noop():
    store = InMemoryUserProfileStore()
    service = UserProfileMemoryService(store=store)
    user_id = "test_user_dedup"

    # Add same fact twice
    f1 = service.add_fact(user_id, "Nama pengguna adalah Siti Rahma.", category="identity")
    f2 = service.add_fact(user_id, "Nama pengguna adalah Siti Rahma.", category="identity")

    assert f1.fact_id == f2.fact_id
    assert len(service.get_facts(user_id)) == 1


def test_profile_directive_generation():
    store = InMemoryUserProfileStore()
    service = UserProfileMemoryService(store=store)
    user_id = "user_dir_test"

    service.add_fact(user_id, "Nama pengguna adalah Hendra.", category="identity")
    service.add_fact(user_id, "Preferensi jawaban: format tabel ringkas.", category="preference")

    directive = service.build_profile_directive(user_id)
    assert f'<user_profile user_id="{user_id}">' in directive
    assert "[IDENTITY]: Nama pengguna adalah Hendra." in directive
    assert "[PREFERENCE]: Preferensi jawaban: format tabel ringkas." in directive
    assert "</user_profile>" in directive


def test_prompt_builder_integration():
    builder = RAGPromptBuilder()
    docs = [
        {"id": 1, "text": "Pasal 1: Ketentuan umum.", "meta": {"source": "UU.pdf"}}
    ]
    custom_directive = '<user_profile user_id="u1">\n- [ROLE]: Staf Pajak\n</user_profile>'
    ctx = builder.build_context_string(docs, user_profile_directive=custom_directive)

    assert custom_directive in ctx
    assert "<reference_documents>" in ctx
    assert "Pasal 1: Ketentuan umum." in ctx


def test_memory_rest_api_endpoints():
    client = TestClient(app)
    user_id = "api_user_99"

    # 1. Clean start
    client.delete(f"/api/v1/memory/profile/{user_id}")

    # 2. Add fact via POST
    post_resp = client.post(
        f"/api/v1/memory/profile/{user_id}",
        json={"fact": "Pengguna bekerja di Divisi Akuntansi.", "category": "role"}
    )
    assert post_resp.status_code == 200
    fact_data = post_resp.json()["data"]
    fact_id = fact_data["fact_id"]
    assert fact_data["category"] == "role"

    # 3. Get profile via GET
    get_resp = client.get(f"/api/v1/memory/profile/{user_id}")
    assert get_resp.status_code == 200
    prof = get_resp.json()["data"]
    assert prof["total_facts"] == 1
    assert "Divisi Akuntansi" in prof["formatted_directive"]

    # 4. Delete fact via DELETE
    del_resp = client.delete(f"/api/v1/memory/profile/{user_id}/{fact_id}")
    assert del_resp.status_code == 200

    # 5. Verify empty
    get_empty = client.get(f"/api/v1/memory/profile/{user_id}")
    assert get_empty.json()["data"]["total_facts"] == 0
