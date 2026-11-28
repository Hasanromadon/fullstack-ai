"""Bobot IDF koleksi: kata langka berbobot tinggi, kata di hampir semua chunk berbobot rendah, gagal -> None."""
import pytest

from app.services.rag.collection_idf import CollectionIDF


class _Res:
    def __init__(self, count):
        self.count = count


class FakeQdrant:
    def __init__(self, total, df, fail=False):
        self.total, self.df, self.fail, self.calls = total, df, fail, 0

    async def count(self, collection_name, count_filter=None, exact=True):
        self.calls += 1
        if self.fail:
            raise RuntimeError("qdrant down")
        if count_filter is None:
            return _Res(self.total)
        token = count_filter.must[0].match.text
        return _Res(self.df.get(token, 0))


@pytest.mark.asyncio
async def test_rare_token_outweighs_common_token_and_unseen_is_max():
    idf = CollectionIDF(FakeQdrant(total=100, df={"ptkp": 90, "kategori": 3}), "c")
    w = await idf.weights(["ptkp", "kategori", "prancis"])
    assert w["prancis"] == 1.0
    assert w["kategori"] > w["ptkp"]
    assert 0.05 <= w["ptkp"] < 0.2


@pytest.mark.asyncio
async def test_small_collection_or_failure_returns_none_and_df_is_cached():
    assert await CollectionIDF(FakeQdrant(total=2, df={}), "c").weights(["a"]) is None
    assert await CollectionIDF(FakeQdrant(total=100, df={}, fail=True), "c").weights(["a"]) is None
    client = FakeQdrant(total=100, df={"abc": 5})
    idf = CollectionIDF(client, "c")
    await idf.weights(["abc"])
    calls = client.calls
    await idf.weights(["abc"])
    assert client.calls == calls  # df dan total dari cache TTL
