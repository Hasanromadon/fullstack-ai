"""OnnxCrossEncoder: kontrak antarmuka FlashRank dan penanganan model hilang."""
import os

import pytest
from flashrank import RerankRequest

from app.services.rag.onnx_reranker import OnnxCrossEncoder

MODEL_DIR = os.environ.get("RERANKER_ONNX_DIR", "")


def test_missing_model_files_raise_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        OnnxCrossEncoder(str(tmp_path))


@pytest.mark.skipif(not os.path.isfile(os.path.join(MODEL_DIR, "onnx/model_int8.onnx")), reason="model bge ONNX tidak diunduh")
def test_relevant_passage_ranks_first_with_separated_scores():
    ranker = OnnxCrossEncoder(MODEL_DIR)
    passages = [
        {"id": 0, "text": "Jam kerja kantor adalah 40 jam per minggu.", "meta": {}},
        {"id": 1, "text": "Karyawan berhak atas 12 hari cuti tahunan setelah masa kerja 1 tahun.", "meta": {"k": 1}},
        {"id": 2, "text": "Ibu kota Prancis adalah Paris.", "meta": {}},
    ]
    out = ranker.rerank(RerankRequest(query="Berapa jatah cuti tahunan?", passages=passages))
    assert [o["id"] for o in out][0] == 1 and out[0]["meta"] == {"k": 1}
    assert out[0]["score"] > 0.5 and out[-1]["score"] < 0.2  # tidak menjenuh di ~1,0 seperti reranker MS-MARCO
    assert ranker.rerank(RerankRequest(query="x", passages=[])) == []
