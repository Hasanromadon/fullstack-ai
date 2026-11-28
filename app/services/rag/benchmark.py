"""Inti harness benchmark RAG yang murni (tanpa I/O): memuat golden, mencocokkan bukti, merangkum, dan membandingkan.

Dipakai oleh scripts/benchmark.py. Dirancang agar hasil bisa diulang dan dibandingkan lintas perubahan kode: golden
berisi pertanyaan + potongan bukti (bukan dokumennya), setiap pertanyaan bisa dijalankan beberapa kali, dan keluarannya
menyertakan ketidakstabilan jawaban (model kecil sering membalik jawaban antar-run walau retrieval sama).
"""
import json
import re
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

_DASHES = re.compile(r"[‐-―−]")
_SPACE = re.compile(r"\s+")
_NUMBER = re.compile(r"\d[\d.,]*\d|\d")
_PURE_NUMBER_ITEM = re.compile(r"^(?:rp\.?\s*)?\d[\d.,]*\d%?$|^\d%?$", re.IGNORECASE)


def normalize(text: str) -> str:
    return _SPACE.sub(" ", _DASHES.sub("-", text or "")).lower().strip()


def _canonical_number(token: str) -> str:
    """Bentuk kanonik angka tanpa memedulikan gaya pemisah. Pemisah terakhir yang diikuti 1-2 digit dibaca sebagai desimal
    (nol di belakangnya dibuang); selain itu pemisah dianggap ribuan. '1.867,87' = '1,867.87' = '1867.87';
    '10.000,00' = '10.000' = '10000'; '14,00' = '14'; '0,50' = '0,5'; tetapi '1,4' (1.4) tidak sama dengan '14'."""
    m = re.match(r"^(.*\d)([.,])(\d{1,2})$", token)
    if m:
        integer = re.sub(r"\D", "", m.group(1))
        frac = m.group(3).rstrip("0")
        return integer + ("." + frac if frac else "")
    return re.sub(r"\D", "", token)


def _numeric_item(item: str) -> Optional[str]:
    """Bentuk kanonik bila `item` murni angka (boleh 'Rp' di depan atau '%' di belakang) dengan >= 2 digit; selain itu None."""
    t = normalize(item)
    if not _PURE_NUMBER_ITEM.match(t):
        return None
    m = _NUMBER.search(t)
    canon = _canonical_number(m.group(0)) if m else ""
    return canon if len(re.sub(r"\D", "", canon)) >= 2 else None


def match_evidence(text: str, items: List[str]) -> bool:
    """True bila salah satu bukti ada di `text`.

    Butir yang murni angka dicocokkan sebagai token angka tanpa memedulikan pemisah ('1,09' = '1.09', '19,38' = '19.38'),
    bukan sebagai substring, supaya '10.000' tidak cocok dengan '110.000'. Selain itu pencocokan substring ternormalisasi.
    """
    norm_text = normalize(text)
    text_keys = None
    for item in items:
        key = _numeric_item(item)
        if key is not None:
            if text_keys is None:
                text_keys = {_canonical_number(m.group(0)) for m in _NUMBER.finditer(norm_text)}
            if key in text_keys:
                return True
        elif normalize(item) in norm_text:
            return True
    return False


@dataclass
class Question:
    q: str
    any: List[str] = field(default_factory=list)
    doc: str = ""
    ood: bool = False
    category: str = ""


@dataclass
class Golden:
    name: str
    docs: List[str]
    questions: List[Question]


def load_golden(path: Path) -> Golden:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "questions" not in data:
        raise ValueError("golden harus objek dengan kunci 'name', 'docs', 'questions'")
    questions = []
    for i, raw in enumerate(data["questions"]):
        q = Question(q=raw.get("q", ""), any=list(raw.get("any") or []), doc=raw.get("doc", ""),
                     ood=bool(raw.get("ood")), category=raw.get("category", ""))
        if not q.q.strip():
            raise ValueError(f"pertanyaan #{i} kosong")
        if not q.ood and not q.any:
            raise ValueError(f"pertanyaan #{i} ('{q.q[:40]}') bukan OOD tetapi tidak punya 'any' (bukti)")
        questions.append(q)
    return Golden(name=data.get("name", Path(path).stem), docs=list(data.get("docs") or []), questions=questions)


def score_question(q: Question, answer: str, source_texts: List[str], refused: bool) -> Dict[str, Any]:
    """Penilaian satu run. `refused` = jawaban adalah pesan not-found baku."""
    if q.ood:
        ok = refused or not source_texts
        return {"retrieval_ok": not source_texts, "answer_ok": ok}
    return {
        "retrieval_ok": bool(source_texts) and match_evidence(" ".join(source_texts), q.any),
        "answer_ok": (not refused) and match_evidence(answer, q.any),
    }


def _pct(values: List[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(round(p * (len(s) - 1))))]


def gate_summary(questions: List[Question], runs: List[List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Seberapa diskriminatif skor gerbang: skor rata-rata pertanyaan yang dijawab benar, salah, dan di luar cakupan.

    Gerbang yang baik memberi skor tinggi pada jawaban benar dan rendah pada yang salah/di luar cakupan. Selisih kecil
    antara `benar` dan `salah` berarti gerbang tidak menyaring jawaban dari potongan yang keliru."""
    groups: Dict[str, List[float]] = {"benar": [], "salah": [], "ood": []}
    for run in runs:
        for q, r in zip(questions, run):
            c = r.get("confidence")
            if c is None:
                continue
            groups["ood" if q.ood else ("benar" if r["answer_ok"] else "salah")].append(float(c))
    out: Dict[str, Any] = {}
    for name, vals in groups.items():
        if vals:
            out[f"{name}_n"] = len(vals)
            out[f"{name}_mean"] = round(statistics.mean(vals), 3)
            out[f"{name}_min"] = round(min(vals), 3)
            out[f"{name}_max"] = round(max(vals), 3)
    return out


def summarize(questions: List[Question], runs: List[List[Dict[str, Any]]]) -> Dict[str, Any]:
    """`runs[r][i]` = hasil run ke-r untuk pertanyaan ke-i (kunci retrieval_ok, answer_ok, ms, ...)."""
    n_runs = len(runs)
    per_question = []
    for i, q in enumerate(questions):
        rs = [run[i] for run in runs]
        ans = [bool(r["answer_ok"]) for r in rs]
        per_question.append({
            "q": q.q, "doc": q.doc, "ood": q.ood, "category": q.category,
            "retrieval_rate": sum(bool(r["retrieval_ok"]) for r in rs) / n_runs,
            "answer_rate": sum(ans) / n_runs,
            "unstable": 0 < sum(ans) < n_runs,
            "answers": [r.get("answer", "")[:300] for r in rs],
            "n_src": [r.get("n_src", 0) for r in rs],
        })

    def agg(items: List[Dict[str, Any]]) -> Dict[str, Any]:
        return {
            "n": len(items),
            "retrieval": round(sum(p["retrieval_rate"] for p in items), 3),
            "answers": round(sum(p["answer_rate"] for p in items), 3),
            "unstable": sum(p["unstable"] for p in items),
        }

    normal = [p for p in per_question if not p["ood"]]
    ood = [p for p in per_question if p["ood"]]
    by_doc: Dict[str, Any] = {}
    for d in sorted({p["doc"] for p in normal}):
        by_doc[d] = agg([p for p in normal if p["doc"] == d])
    ms = [r["ms"] for run in runs for r in run if "ms" in r]
    return {
        "gate": gate_summary(questions, runs),
        "runs": n_runs,
        "overall": agg(normal),
        "ood": {"n": len(ood), "refused": round(sum(p["answer_rate"] for p in ood), 3)},
        "by_doc": by_doc,
        "latency_ms": {"median": round(statistics.median(ms)) if ms else 0, "p90": round(_pct(ms, 0.9)) if ms else 0},
        "per_question": per_question,
    }


def compare(baseline: Dict[str, Any], current: Dict[str, Any], answer_tolerance: float = 1.0) -> Dict[str, Any]:
    """Bandingkan dua hasil `summarize`. Regresi bila jawaban benar turun lebih dari `answer_tolerance` pertanyaan
    (selisih 1 masih noise untuk model kecil) atau pertanyaan di luar cakupan ada yang tak lagi ditolak."""
    base_q = {p["q"]: p for p in baseline["per_question"]}
    changes = []
    for p in current["per_question"]:
        b = base_q.get(p["q"])
        if b is None:
            continue
        d_ans = round(p["answer_rate"] - b["answer_rate"], 3)
        d_ret = round(p["retrieval_rate"] - b["retrieval_rate"], 3)
        if d_ans or d_ret:
            changes.append({"q": p["q"], "doc": p["doc"], "answer_delta": d_ans, "retrieval_delta": d_ret})
    d_answers = round(current["overall"]["answers"] - baseline["overall"]["answers"], 3)
    d_ood = round(current["ood"]["refused"] - baseline["ood"]["refused"], 3)
    regressions = []
    if d_answers < -answer_tolerance:
        regressions.append(f"jawaban benar turun {abs(d_answers)} (toleransi {answer_tolerance})")
    if d_ood < 0:
        regressions.append(f"penolakan di luar cakupan turun {abs(d_ood)}")
    return {
        "answers_delta": d_answers, "retrieval_delta": round(current["overall"]["retrieval"] - baseline["overall"]["retrieval"], 3),
        "ood_delta": d_ood,
        "median_ms": [baseline["latency_ms"]["median"], current["latency_ms"]["median"]],
        "changes": changes, "regressions": regressions,
    }
