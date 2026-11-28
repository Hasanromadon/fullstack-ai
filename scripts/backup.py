"""Backup satu server: snapshot Qdrant, dump Redis, dan file data lokal.

  .venv/bin/python scripts/backup.py [--dest backups] [--keep 7] [--collections enterprise_knowledge ...]

Hasil: <dest>/<stempel-waktu>/{qdrant/*.snapshot, redis/dump.rdb, data/*, manifest.json (sha256)}.
- Snapshot dibuat lewat REST Qdrant, diunduh, lalu snapshot di server dihapus (tidak menumpuk di disk Qdrant).
- Koleksi semantic_cache sengaja tidak dibackup (cache, bisa dibangun ulang). Tambahkan lewat --collections bila perlu.
- Redis diambil dengan `podman exec ... redis-cli SAVE` + `podman cp`; bila podman tidak ada, langkah Redis dilewati
  dan dicatat di manifest (bukan gagal diam-diam).
- Rotasi: hanya --keep backup terbaru yang disimpan.
Kode keluar 0 hanya bila semua langkah wajib berhasil.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core.config import settings  # noqa: E402

DATA_FILES = ("feedback.jsonl", "enterprise.db")
REDIS_CONTAINER = "fullstack_ai_redis"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def backup_qdrant(out: Path, collections: list[str]) -> list[dict]:
    base = settings.QDRANT_URL.rstrip("/")
    entries = []
    out.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=600) as c:
        for name in collections:
            info = c.get(f"{base}/collections/{name}")
            if info.status_code == 404:
                entries.append({"collection": name, "status": "tidak ada, dilewati"})
                continue
            info.raise_for_status()
            points = info.json()["result"].get("points_count")
            snap = c.post(f"{base}/collections/{name}/snapshots", params={"wait": "true"})
            snap.raise_for_status()
            snap_name = snap.json()["result"]["name"]
            target = out / f"{name}.snapshot"
            with c.stream("GET", f"{base}/collections/{name}/snapshots/{snap_name}") as r:
                r.raise_for_status()
                with target.open("wb") as f:
                    for block in r.iter_bytes(1 << 20):
                        f.write(block)
            c.delete(f"{base}/collections/{name}/snapshots/{snap_name}", params={"wait": "true"})
            entries.append({"collection": name, "points": points, "file": target.name, "sha256": sha256(target), "bytes": target.stat().st_size})
    return entries


def backup_redis(out: Path) -> dict:
    if not shutil.which("podman"):
        return {"status": "dilewati: podman tidak ditemukan (backup Redis manual diperlukan)"}
    out.mkdir(parents=True, exist_ok=True)
    save = subprocess.run(["podman", "exec", REDIS_CONTAINER, "redis-cli", "SAVE"], capture_output=True, text=True)
    if save.returncode != 0 or "OK" not in save.stdout:
        return {"status": f"gagal SAVE: {(save.stderr or save.stdout).strip()[:200]}"}
    target = out / "dump.rdb"
    cp = subprocess.run(["podman", "cp", f"{REDIS_CONTAINER}:/data/dump.rdb", str(target)], capture_output=True, text=True)
    if cp.returncode != 0:
        return {"status": f"gagal salin: {cp.stderr.strip()[:200]}"}
    return {"status": "ok", "file": target.name, "sha256": sha256(target), "bytes": target.stat().st_size}


def backup_data(out: Path) -> list[dict]:
    out.mkdir(parents=True, exist_ok=True)
    entries = []
    for name in DATA_FILES:
        src = ROOT / "data" / name
        if src.is_file():
            shutil.copy2(src, out / name)
            entries.append({"file": name, "sha256": sha256(out / name)})
    return entries


def rotate(dest: Path, keep: int) -> list[str]:
    runs = sorted(p for p in dest.iterdir() if p.is_dir() and (p / "manifest.json").exists())
    removed = []
    for old in runs[:-keep] if keep > 0 else []:
        shutil.rmtree(old)
        removed.append(old.name)
    return removed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=str(ROOT / "backups"))
    ap.add_argument("--keep", type=int, default=7)
    ap.add_argument("--collections", nargs="*", default=[settings.QDRANT_COLLECTION])
    args = ap.parse_args()

    dest = Path(args.dest)
    run = dest / time.strftime("%Y%m%d-%H%M%S")
    run.mkdir(parents=True, exist_ok=True)
    manifest = {"created": time.strftime("%Y-%m-%dT%H:%M:%S"), "qdrant_url": settings.QDRANT_URL}
    ok = True
    try:
        manifest["qdrant"] = backup_qdrant(run / "qdrant", args.collections)
        ok = ok and all("sha256" in e or "dilewati" in e.get("status", "") for e in manifest["qdrant"])
    except Exception as exc:
        manifest["qdrant"] = [{"status": f"GAGAL: {exc}"}]
        ok = False
    manifest["redis"] = backup_redis(run / "redis")
    manifest["data"] = backup_data(run / "data")
    manifest["ok"] = ok
    (run / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    removed = rotate(dest, args.keep) if ok else []
    print(json.dumps({"backup": str(run), "ok": ok, "redis": manifest["redis"].get("status"),
                      "qdrant": [(e.get("collection"), e.get("points")) for e in manifest["qdrant"]], "rotated_out": removed},
                     indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
