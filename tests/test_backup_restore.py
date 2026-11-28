"""Backup/restore Qdrant: round-trip pada koleksi sementara (tanpa menyentuh koleksi live) dan rotasi."""
import json
import sys
import uuid
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core.config import settings  # noqa: E402
from scripts import backup as bk  # noqa: E402


def _qdrant_up() -> bool:
    try:
        return httpx.get(settings.QDRANT_URL, timeout=2).status_code == 200
    except Exception:
        return False


def test_rotate_keeps_only_newest(tmp_path):
    for name in ("20260101-000000", "20260102-000000", "20260103-000000"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "manifest.json").write_text("{}")
    (tmp_path / "bukan-backup").mkdir()  # tanpa manifest: tidak boleh dihapus
    assert bk.rotate(tmp_path, 2) == ["20260101-000000"]
    assert (tmp_path / "bukan-backup").exists()


@pytest.mark.skipif(not _qdrant_up(), reason="Qdrant tidak tersedia")
def test_qdrant_snapshot_round_trip_detects_corruption(tmp_path):
    from scripts import restore as rs

    base, name = settings.QDRANT_URL.rstrip("/"), f"bk_test_{uuid.uuid4().hex[:8]}"
    httpx.put(f"{base}/collections/{name}", json={"vectors": {"size": 4, "distance": "Cosine"}}).raise_for_status()
    try:
        httpx.put(f"{base}/collections/{name}/points?wait=true", json={"points": [
            {"id": i, "vector": [i, 1, 0, 0], "payload": {"t": i}} for i in range(1, 11)]}).raise_for_status()
        run = tmp_path / "run"
        entries = bk.backup_qdrant(run / "qdrant", [name])
        assert entries[0]["points"] == 10 and entries[0]["sha256"]
        (run / "manifest.json").write_text(json.dumps({"qdrant": entries, "redis": {}}))

        # snapshot rusak harus ditolak sebelum diunggah
        snap = run / "qdrant" / entries[0]["file"]
        good = snap.read_bytes()
        snap.write_bytes(good[:-10] + b"corrupted!")
        sys.argv = ["restore", str(run), "--collections", name, "--as", f"{name}_x"]
        assert rs.main() == 1
        assert httpx.get(f"{base}/collections/{name}_x").status_code == 404

        snap.write_bytes(good)
        assert rs.main() == 0
        assert httpx.get(f"{base}/collections/{name}_x").json()["result"]["points_count"] == 10
    finally:
        for c in (name, f"{name}_x"):
            httpx.delete(f"{base}/collections/{c}")
