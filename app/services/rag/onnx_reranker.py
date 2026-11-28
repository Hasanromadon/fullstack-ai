"""Cross-encoder reranker ONNX (mis. BAAI/bge-reranker-v2-m3 int8) yang kompatibel dengan antarmuka FlashRank `Ranker.rerank`.

Dipakai bila RERANKER_BACKEND=bge_onnx. Tanpa torch: hanya onnxruntime + tokenizers. Skor = sigmoid(logit) di (0, 1).
"""

import os
from typing import Any, Dict, List

import numpy as np


class OnnxCrossEncoder:
    def __init__(self, model_dir: str, model_file: str = "onnx/model_int8.onnx", max_length: int = 384, batch_size: int = 8):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model_path = os.path.join(model_dir, model_file)
        tok_path = os.path.join(model_dir, "tokenizer.json")
        if not (os.path.isfile(model_path) and os.path.isfile(tok_path)):
            raise FileNotFoundError(f"Model reranker ONNX tidak ditemukan di {model_dir} ({model_file}, tokenizer.json)")
        self.tokenizer = Tokenizer.from_file(tok_path)
        self.tokenizer.enable_truncation(max_length=max_length)
        self._pad_id = self.tokenizer.token_to_id("<pad>") or 1
        self.batch_size = batch_size
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, (os.cpu_count() or 4) // 2)
        self.session = ort.InferenceSession(model_path, sess_options=opts, providers=["CPUExecutionProvider"])
        self._input_names = {i.name for i in self.session.get_inputs()}

    def _score(self, query: str, texts: List[str]) -> np.ndarray:
        """Skor per teks. Pasangan diurutkan menurut panjang token sebelum dibatch: padding ke pasangan terpanjang dalam
        satu batch adalah biaya utama, dan mengurutkan memangkas waktu >40% pada kandidat berpanjang campuran."""
        encoded = self.tokenizer.encode_batch([(query, t) for t in texts])
        order = sorted(range(len(texts)), key=lambda i: len(encoded[i].ids))
        scores = np.zeros(len(texts))
        for start in range(0, len(order), self.batch_size):
            idx = order[start:start + self.batch_size]
            width = max(len(encoded[i].ids) for i in idx)

            ids = [encoded[i].ids + [self._pad_id] * (width - len(encoded[i].ids)) for i in idx]
            mask = [encoded[i].attention_mask + [0] * (width - len(encoded[i].attention_mask)) for i in idx]
            feed: Dict[str, Any] = {
                "input_ids": np.array(ids, dtype=np.int64),
                "attention_mask": np.array(mask, dtype=np.int64),
            }
            feed = {k: v for k, v in feed.items() if k in self._input_names}
            logits = self.session.run(None, feed)[0].reshape(-1)
            scores[idx] = 1.0 / (1.0 + np.exp(-logits))
        return scores

    def rerank(self, request: Any) -> List[Dict[str, Any]]:
        """Urutkan passage (format FlashRank: dict id/text/meta) menurun menurut skor; kembalikan dict + 'score'."""
        passages = request.passages
        if not passages:
            return []
        scores = self._score(request.query, [p["text"] for p in passages])
        out = [{**p, "score": float(s)} for p, s in zip(passages, scores)]
        out.sort(key=lambda r: r["score"], reverse=True)
        return out
