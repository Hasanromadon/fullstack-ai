"""Susun DRAF set golden dari dokumen: satu pertanyaan faktual per halaman terpilih, dengan bukti berupa kutipan persis.

Bukti divalidasi mesin (kutipan harus benar-benar ada di teks halaman, pertanyaan tidak boleh membocorkan jawaban atau
merujuk "teks ini"), jadi yang perlu diperiksa manusia hanya mutu pertanyaan. Setiap butir bertanda "needs_review": true;
hapus tanda itu setelah diperiksa. Tidak menyentuh Qdrant: hanya membaca dokumen dan memanggil LLM yang dikonfigurasi.

Contoh:
  .venv/bin/python scripts/generate_golden.py --docs /folder/dokumen --per-doc 12 --out benchmarks/golden/draft_baru.json
"""
import argparse
import asyncio
import json
import random
import re
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings  # noqa: E402
from app.services.document_parser import DocumentParserService  # noqa: E402
from app.services.llm_provider import get_chat_model  # noqa: E402

MIN_PAGE_CHARS = 600
MAX_PAGE_CHARS = 3500
_SELF_REFERENCE = re.compile(r"\b(teks|halaman|paragraf|bagian|dokumen|passage|text|page|paragraph)\s+(ini|berikut|di atas|above|below)\b", re.I)

PROMPT = """Dari teks halaman berikut, buat SATU pertanyaan faktual yang jawabannya ada di teks.

Aturan:
- Pertanyaan harus berdiri sendiri dan spesifik, sehingga orang yang tidak melihat halaman ini tetap paham maksudnya.
  Jangan menulis "teks ini", "halaman ini", atau "dokumen ini".
- Jawabannya angka, nama, tanggal, istilah, atau frasa pendek.
- "evidence" adalah kutipan PERSIS dari teks (3 sampai 12 kata) yang memuat jawaban. Salin karakter demi karakter.
- Pertanyaan tidak boleh memuat kutipan itu.
- Tulis pertanyaan dalam bahasa yang sama dengan teks.
- Bila halaman tidak berisi fakta yang layak ditanyakan (daftar isi, kosong, daftar pustaka), jawab {{"skip": true}}.

Balas HANYA JSON: {{"question": "...", "evidence": "..."}} atau {{"skip": true}}.

TEKS HALAMAN:
{page}
"""


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def validate(question: str, evidence: str, page_text: str, doc_text: Optional[str] = None) -> Optional[str]:
    """Alasan penolakan, atau None bila lolos. Dengan `doc_text`, bukti juga harus muncul tepat sekali di seluruh dokumen
    (kutipan umum seperti "pidana penjara paling lama satu tahun" lolos dari potongan yang salah dan menyesatkan pengukuran)."""
    if len(question.strip()) < 20:
        return "pertanyaan terlalu pendek"
    if not 3 <= len(evidence.split()) <= 12:
        return "bukti harus 3-12 kata"
    if _norm(evidence) not in _norm(page_text):
        return "bukti tidak ada persis di halaman"
    if doc_text is not None and _norm(doc_text).count(_norm(evidence)) != 1:
        return "bukti tidak unik di dokumen"
    if _norm(evidence) in _norm(question):
        return "pertanyaan membocorkan bukti"
    if _SELF_REFERENCE.search(question):
        return "pertanyaan merujuk teks/halaman"
    return None


def parse_reply(raw: str) -> Optional[dict]:
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


async def generate(pages, model, per_doc: int, rng: random.Random, doc_text: Optional[str] = None) -> list:
    out, tried = [], 0
    rng.shuffle(pages)
    for number, text in pages:
        if len(out) >= per_doc or tried >= per_doc * 8:
            break
        tried += 1
        reply = await model.ainvoke(PROMPT.format(page=text[:MAX_PAGE_CHARS]))
        data = parse_reply(str(reply.content))
        if not data or data.get("skip"):
            continue
        q, ev = str(data.get("question", "")), str(data.get("evidence", ""))
        reason = validate(q, ev, text, doc_text)
        if reason:
            print(f"   p{number} ditolak: {reason}")
            continue
        out.append({"q": q.strip(), "any": [ev.strip()], "page": number, "needs_review": True})
    return out


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--docs", required=True, help="folder berkas dokumen")
    ap.add_argument("--per-doc", type=int, default=10, help="jumlah pertanyaan target per dokumen")
    ap.add_argument("--out", required=True, help="berkas keluaran (JSON golden)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--max-file-mb", type=int, default=200)
    args = ap.parse_args()

    settings.MAX_UPLOAD_MB = args.max_file_mb
    model = get_chat_model(settings.DEFAULT_MODEL, max_tokens=settings.LLM_MAX_OUTPUT_TOKENS)
    rng = random.Random(args.seed)
    names, questions = [], []
    for path in sorted(Path(args.docs).iterdir()):
        if not path.is_file() or path.name.startswith("."):
            continue
        items, _ = DocumentParserService.parse_bytes(path.read_bytes(), path.name)
        pages = [
            ((it.metadata or {}).get("page", i + 1), it.content)
            for i, it in enumerate(items) if MIN_PAGE_CHARS <= len(it.content or "") <= 20000
        ]
        print(f"{path.name}: {len(pages)} halaman layak")
        doc_text = "\n".join(it.content or "" for it in items)
        got = await generate(pages, model, args.per_doc, rng, doc_text)
        for item in got:
            item["doc"] = path.stem
        questions.extend(got)
        names.append(path.name)
        print(f"   {len(got)} pertanyaan lolos validasi mesin")

    golden = {
        "name": Path(args.out).stem,
        "description": "DRAF otomatis (perlu diperiksa manusia): bukti divalidasi mesin, mutu pertanyaan belum.",
        "docs": names,
        "questions": questions,
    }
    Path(args.out).write_text(json.dumps(golden, ensure_ascii=False, indent=1))
    print(f"Ditulis: {args.out} ({len(questions)} pertanyaan)")


if __name__ == "__main__":
    asyncio.run(main())
