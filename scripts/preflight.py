"""Pemeriksaan kesiapan satu server sebelum dipakai mitra.

  .venv/bin/python scripts/preflight.py

Memeriksa: .env/API key, Qdrant (+koleksi), Redis, Ollama (+model LLM dan embedding sudah ditarik),
reranker (bila bge_onnx), ruang disk, dan backup terakhir. Kode keluar 1 bila ada yang GAGAL; PERINGATAN tidak menggagalkan.
"""
import shutil
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core.config import settings  # noqa: E402
from app.services.rag.index_schema import INDEX_SCHEMA_VERSION, assess  # noqa: E402

results = []


def check(level: str, name: str, detail: str = "") -> None:
    results.append(level)
    mark = {"OK": "OK     ", "WARN": "WARN   ", "FAIL": "GAGAL  "}[level]
    print(f"[{mark}] {name}" + (f": {detail}" if detail else ""))


def main() -> int:
    check("OK" if (ROOT / ".env").is_file() else "WARN", ".env", "ada" if (ROOT / ".env").is_file() else "tidak ada, memakai nilai bawaan")
    if settings.API_KEY or settings.API_KEYS:
        check("OK", "API key", "terpasang")
    else:
        check("FAIL" if settings.ENVIRONMENT == "production" else "WARN", "API key", "API_KEY/API_KEYS kosong: API terbuka tanpa autentikasi")

    try:
        r = httpx.get(settings.QDRANT_URL, timeout=5).json()
        check("OK", "Qdrant", f"v{r.get('version')} di {settings.QDRANT_URL}")
        col = httpx.get(f"{settings.QDRANT_URL}/collections/{settings.QDRANT_COLLECTION}", timeout=5)
        if col.status_code == 200:
            check("OK", f"koleksi {settings.QDRANT_COLLECTION}", f"{col.json()['result'].get('points_count')} titik")
            sample = httpx.post(
                f"{settings.QDRANT_URL}/collections/{settings.QDRANT_COLLECTION}/points/scroll",
                json={"limit": 300, "with_payload": {"include": ["metadata"]}, "with_vector": False}, timeout=10,
            ).json()["result"]["points"]
            report = assess((p.get("payload") or {}).get("metadata") or {} for p in sample)
            if report.total and report.outdated:
                check("WARN", "skema indeks", f"{report.outdated}/{report.total} potongan contoh bersekema lama (< v{INDEX_SCHEMA_VERSION}): "
                      f"fitur seperti pencarian 'Pasal N' tidak aktif untuknya. Backup, lalu scripts/backfill_index.py --collection "
                      f"{settings.QDRANT_COLLECTION} (dry-run, lalu --apply --allow-live)")
            elif report.total:
                check("OK", "skema indeks", f"v{INDEX_SCHEMA_VERSION} ({report.total} potongan contoh)")
        else:
            check("WARN", f"koleksi {settings.QDRANT_COLLECTION}", "belum ada (dibuat saat aplikasi pertama jalan)")
    except Exception as exc:
        check("FAIL", "Qdrant", f"tidak terjangkau di {settings.QDRANT_URL} ({type(exc).__name__})")

    try:
        import redis
        redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=3).ping()
        check("OK", "Redis", settings.REDIS_URL)
    except Exception as exc:
        check("FAIL", "Redis", f"tidak terjangkau ({type(exc).__name__})")

    try:
        tags = httpx.get(f"{settings.OLLAMA_BASE_URL}/api/tags", timeout=5).json().get("models", [])
        have = {m["name"] for m in tags} | {m["name"].split(":")[0] for m in tags}
        check("OK", "Ollama", f"{len(tags)} model terpasang")
        for label, model in (("model LLM", settings.DEFAULT_MODEL), ("model embedding", settings.EMBEDDING_MODEL)):
            present = model in have or f"{model}:latest" in have
            check("OK" if present else "FAIL", label, f"{model} " + ("tersedia" if present else f"belum ditarik (ollama pull {model})"))
    except Exception as exc:
        check("FAIL", "Ollama", f"tidak terjangkau di {settings.OLLAMA_BASE_URL} ({type(exc).__name__})")

    if settings.RERANKER_BACKEND == "bge_onnx":
        f = Path(settings.RERANKER_ONNX_DIR) / settings.RERANKER_ONNX_FILE
        check("OK" if f.is_file() else "FAIL", "reranker bge", str(f) if f.is_file() else f"berkas tidak ada: {f} (jalankan scripts/fetch_reranker.py)")
    else:
        check("OK", "reranker", settings.RERANKER_BACKEND)

    free_gb = shutil.disk_usage(ROOT).free / 1e9
    check("OK" if free_gb >= 10 else "WARN", "ruang disk", f"{free_gb:.0f} GB bebas" + ("" if free_gb >= 10 else " (<10 GB)"))

    backups = sorted((ROOT / "backups").glob("*/manifest.json")) if (ROOT / "backups").is_dir() else []
    if backups:
        age_h = (time.time() - backups[-1].stat().st_mtime) / 3600
        check("OK" if age_h < 36 else "WARN", "backup terakhir", f"{age_h:.0f} jam lalu" + ("" if age_h < 36 else " (jadwalkan scripts/backup.py)"))
    else:
        check("WARN", "backup", "belum ada; jalankan scripts/backup.py dan jadwalkan")

    fails, warns = results.count("FAIL"), results.count("WARN")
    print(f"\n{'SIAP' if not fails else 'BELUM SIAP'}: {fails} gagal, {warns} peringatan")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
