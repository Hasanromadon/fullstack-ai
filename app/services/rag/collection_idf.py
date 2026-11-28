"""Bobot kelangkaan kata dari STATISTIK SELURUH KOLEKSI (document frequency lewat indeks teks Qdrant).

Bobot berbasis kandidat (pool) menyesatkan ketika banyak chunk bersumber dari tabel/halaman yang sama: kata topik
yang kebetulan muncul di semua kandidat dianggap 'umum'. IDF koleksi tidak terpengaruh komposisi pool.
"""

import asyncio
import logging
import math
import time
from typing import Dict, List, Optional, Tuple

from qdrant_client import AsyncQdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchText

logger = logging.getLogger(__name__)


class CollectionIDF:
    def __init__(self, client: AsyncQdrantClient, collection_name: str, ttl_seconds: float = 60.0):
        self.client = client
        self.collection_name = collection_name
        self.ttl = ttl_seconds
        self._df_cache: Dict[str, Tuple[float, int]] = {}
        self._n_cache: Optional[Tuple[float, int]] = None

    async def _count(self, flt: Optional[Filter]) -> int:
        res = await self.client.count(collection_name=self.collection_name, count_filter=flt, exact=True)
        return int(res.count)

    async def _total(self) -> int:
        now = time.monotonic()
        if self._n_cache and now - self._n_cache[0] < self.ttl:
            return self._n_cache[1]
        n = await self._count(None)
        self._n_cache = (now, n)
        return n

    async def _df(self, token: str) -> int:
        now = time.monotonic()
        hit = self._df_cache.get(token)
        if hit and now - hit[0] < self.ttl:
            return hit[1]
        df = await self._count(Filter(must=[FieldCondition(key="page_content", match=MatchText(text=token))]))
        self._df_cache[token] = (now, df)
        return df

    async def weights(self, tokens: List[str], min_docs: int = 4) -> Optional[Dict[str, float]]:
        """Bobot 0..1 per token (1 = tidak pernah muncul di koleksi, ~0 = ada di hampir semua chunk).

        None bila koleksi terlalu kecil atau Qdrant gagal; pemanggil jatuh kembali ke bobot berbasis pool.
        """
        try:
            n = await self._total()
            if n < min_docs:
                return None
            dfs = await asyncio.gather(*(self._df(t) for t in tokens))
        except Exception as exc:
            logger.debug(f"IDF koleksi tidak tersedia, pakai bobot pool: {exc}")
            return None
        top = math.log(1.0 + (n + 0.5) / 0.5)  # idf untuk df = 0
        out: Dict[str, float] = {}
        for token, df in zip(tokens, dfs):
            idf = math.log(1.0 + (n - df + 0.5) / (df + 0.5))
            out[token] = max(0.05, min(1.0, idf / top))
        return out
