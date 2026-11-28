"""Isi field turunan skema indeks pada koleksi yang sudah ada (payload saja; tanpa embedding ulang).

  .venv/bin/python scripts/backfill_index.py --collection NAMA              # dry-run: hanya menghitung
  .venv/bin/python scripts/backfill_index.py --collection NAMA --apply      # menulis

Koleksi live (QDRANT_COLLECTION) baru boleh ditulis bila ditambah --allow-live; lakukan backup lebih dulu
(scripts/backup.py). Dry-run pada koleksi apa pun aman (hanya membaca).
"""
import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qdrant_client import AsyncQdrantClient  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.services.rag.index_migration import backfill_collection  # noqa: E402
from app.services.rag.index_schema import INDEX_SCHEMA_VERSION  # noqa: E402


def is_live(name: str) -> bool:
    return name in {settings.QDRANT_COLLECTION, settings.QDRANT_CACHE_COLLECTION, settings.resolved_cache_collection_name}


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--collection", required=True)
    ap.add_argument("--apply", action="store_true", help="tulis perubahan (bawaan: dry-run)")
    ap.add_argument("--allow-live", action="store_true", help="izinkan menulis ke koleksi live")
    args = ap.parse_args()

    if args.apply and is_live(args.collection) and not args.allow_live:
        print(f"'{args.collection}' adalah koleksi live. Backup dulu (scripts/backup.py), lalu ulangi dengan --allow-live.")
        return 2
    client = AsyncQdrantClient(url=settings.QDRANT_URL)
    try:
        if not await client.collection_exists(args.collection):
            print(f"Koleksi '{args.collection}' tidak ada.")
            return 2
        r = await backfill_collection(client, args.collection, apply=args.apply)
    finally:
        await client.close()
    mode = "DITULIS" if args.apply else "dry-run (tidak ada yang ditulis)"
    print(f"{args.collection}: {r.scanned} potongan diperiksa, {r.outdated} bersekema lama (< v{INDEX_SCHEMA_VERSION}), {r.updated} diperbarui [{mode}]")
    if r.outdated and not args.apply:
        print("Jalankan ulang dengan --apply untuk mengisi.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
