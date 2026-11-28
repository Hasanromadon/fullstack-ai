"""Unduh reranker bge-reranker-v2-m3 (ONNX int8, ±588 MB) untuk RERANKER_BACKEND=bge_onnx.

Pemakaian:  .venv/bin/python scripts/fetch_reranker.py [folder_tujuan]   (bawaan: data/models/bge-reranker-v2-m3)
Lalu set di .env:
    RERANKER_BACKEND=bge_onnx
    RERANKER_ONNX_DIR=<folder_tujuan>
Sumber: huggingface.co/onnx-community/bge-reranker-v2-m3-ONNX (turunan BAAI/bge-reranker-v2-m3, Apache-2.0).
"""
import os
import sys

from huggingface_hub import hf_hub_download

REPO = "onnx-community/bge-reranker-v2-m3-ONNX"
FILES = ("onnx/model_int8.onnx", "tokenizer.json")


def main() -> None:
    dest = sys.argv[1] if len(sys.argv) > 1 else "data/models/bge-reranker-v2-m3"
    os.makedirs(dest, exist_ok=True)
    for name in FILES:
        path = hf_hub_download(REPO, name, local_dir=dest)
        print(f"{path} ({os.path.getsize(path) / 1e6:.1f} MB)")
    print(f"\nSelesai. Set RERANKER_BACKEND=bge_onnx dan RERANKER_ONNX_DIR={os.path.abspath(dest)}")


if __name__ == "__main__":
    main()
