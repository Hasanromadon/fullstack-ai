"""Batas ukuran unggahan dapat diatur lewat MAX_UPLOAD_MB (laporan resmi 30 MB+ tidak boleh ditolak diam-diam oleh angka tetap)."""
import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.services.document_parser import DocumentParserService, max_file_size_bytes


def test_limit_follows_the_setting(monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 3)
    assert max_file_size_bytes() == 3 * 1024 * 1024


def test_default_limit_stays_10_mb():
    assert settings.MAX_UPLOAD_MB == 10


def test_file_above_the_configured_limit_is_rejected_and_message_names_it(monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    with pytest.raises(HTTPException) as exc:
        DocumentParserService.parse_bytes(b"a" * (2 * 1024 * 1024), "besar.txt")
    assert exc.value.status_code == 413 and "1 MB" in exc.value.detail


def test_raising_the_limit_lets_a_file_that_the_default_would_reject_through(monkeypatch):
    big = ("Kalimat uji yang cukup panjang untuk berkas teks. " * 25000).encode()  # sekitar 1,2 MB
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    with pytest.raises(HTTPException):
        DocumentParserService.parse_bytes(big, "a.txt")
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 5)
    items, _ = DocumentParserService.parse_bytes(big, "a.txt")
    assert items
