"""Pulihkan koleksi Qdrant dari backup buatan scripts/backup.py.

  .venv/bin/python scripts/restore.py <folder_backup> [--collections enterprise_knowledge] [--as nama_baru]

- Memverifikasi sha256 dari manifest sebelum mengunggah (file rusak ditolak).
- Koleksi yang sudah ada TIDAK ditimpa kecuali --overwrite (hindari kehilangan data tak sengaja).
- --as memulihkan ke nama koleksi lain (untuk uji pemulihan tanpa menyentuh koleksi live).
- Redis tidak dipulihkan otomatis: AOF (appendonly yes) didahulukan daripada dump.rdb saat start, jadi pemulihan
  yang aman butuh langkah manual; cetak instruksinya di akhir.
"""
import argparse
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core.config import settings  # noqa: E402
from scripts.backup import sha256  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("backup")
    ap.add_argument("--collections", nargs="*")
    ap.add_argument("--as", dest="rename", help="nama koleksi tujuan (hanya untuk satu koleksi)")
    ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args()

    run = Path(args.backup)
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    wanted = args.collections or [e["collection"] for e in manifest["qdrant"] if "file" in e]
    if args.rename and len(wanted) != 1:
        print("--as hanya untuk satu koleksi", file=sys.stderr)
        return 2
    base = settings.QDRANT_URL.rstrip("/")
    rc = 0
    with httpx.Client(timeout=600) as c:
        for name in wanted:
            entry = next((e for e in manifest["qdrant"] if e.get("collection") == name and "file" in e), None)
            if entry is None:
                print(f"{name}: tidak ada di backup", file=sys.stderr)
                rc = 1
                continue
            snap = run / "qdrant" / entry["file"]
            if sha256(snap) != entry["sha256"]:
                print(f"{name}: sha256 tidak cocok, backup rusak, dibatalkan", file=sys.stderr)
                rc = 1
                continue
            target = args.rename or name
            if c.get(f"{base}/collections/{target}").status_code == 200:
                if not args.overwrite:
                    print(f"{target}: sudah ada; pakai --overwrite atau --as <nama_lain>", file=sys.stderr)
                    rc = 1
                    continue
            with snap.open("rb") as f:
                r = c.post(
                    f"{base}/collections/{target}/snapshots/upload",
                    params={"priority": "snapshot", "wait": "true"},
                    files={"snapshot": (snap.name, f, "application/octet-stream")},
                )
            r.raise_for_status()
            got = c.get(f"{base}/collections/{target}").json()["result"].get("points_count")
            print(f"{target}: dipulihkan, {got} titik (backup mencatat {entry.get('points')})")
            if got != entry.get("points"):
                rc = 1
    redis = manifest.get("redis", {})
    if redis.get("file"):
        print("\nRedis (manual): hentikan container redis, kosongkan folder appendonlydir di volume redis_data, "
              f"letakkan {run / 'redis' / redis['file']} sebagai /data/dump.rdb, jalankan lagi.")
    return rc


if __name__ == "__main__":
    sys.exit(main())
