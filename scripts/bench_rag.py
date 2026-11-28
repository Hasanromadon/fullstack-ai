"""Runner tolok ukur pengujian performa dan akurasi RAG."""

import argparse
import sys
import time
from pathlib import Path
import httpx
import yaml


def load_cases(path: str | Path) -> list[dict]:
    """Membaca daftar kasus uji dari berkas YAML."""
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data if isinstance(data, list) else []


def _match_contains(target: str, text: str) -> bool:
    if any(c.isdigit() for c in target):
        return "".join(c for c in target if c.isdigit()) in "".join(c for c in text if c.isdigit())
    return target.lower() in text.lower()


def score_case(case: dict, response: dict) -> tuple[bool, list[str]]:
    """Menilai respons API RAG berdasarkan ekspektasi kasus."""
    data = response.get("data") if isinstance(response, dict) else None
    if not isinstance(data, dict) or "answer" not in data:
        return False, ["respons tidak valid"]

    answer = str(data["answer"])
    kind = case.get("kind", "answer")
    reasons: list[str] = []

    if kind == "refuse":
        if "Informasi tidak ditemukan" not in answer:
            reasons.append("penolakan standar tidak ditemukan pada jawaban")
    else:
        for item in case.get("must_contain") or []:
            if not _match_contains(str(item), answer):
                reasons.append(f"must_contain '{item}' tidak ditemukan")
        for item in case.get("must_not_contain") or []:
            if _match_contains(str(item), answer):
                reasons.append(f"must_not_contain '{item}' ditemukan")

    req_source = case.get("source")
    if req_source:
        sources = data.get("sources") or []
        found = any(
            req_source in str(s.get("metadata", {}).get("source", ""))
            for s in sources
            if isinstance(s, dict)
        )
        if not found:
            reasons.append(f"sumber '{req_source}' tidak ditemukan")

    return len(reasons) == 0, reasons


def run_case(client: httpx.Client, url: str, case: dict, timeout: float = 180.0) -> tuple[dict, float]:
    """Mengirim permintaan query ke API RAG dan mencatat latensi."""
    endpoint = f"{url.rstrip('/')}/api/v1/rag/query"
    t0 = time.perf_counter()
    resp = client.post(endpoint, json={"question": case.get("question", "")}, timeout=timeout)
    resp.raise_for_status()
    latency = time.perf_counter() - t0
    data = resp.json()

    if isinstance(data, dict) and "latency" in data and isinstance(data["latency"], dict):
        total_ms = data["latency"].get("total_ms")
        if isinstance(total_ms, (int, float)):
            latency = total_ms / 1000.0

    return data, latency


def summarize(results: list[dict]) -> dict:
    """Merangkum hasil tolok ukur per kind dan latensi keseluruhan."""
    summary: dict = {"total": len(results), "passed": 0, "by_kind": {}, "avg_latency": 0.0, "failed": []}
    if not results:
        return summary

    total_lat = 0.0
    for r in results:
        kind = r.get("kind", "unknown")
        if kind not in summary["by_kind"]:
            summary["by_kind"][kind] = {"total": 0, "passed": 0, "rate": 0.0}
        summary["by_kind"][kind]["total"] += 1

        if r["passed"]:
            summary["passed"] += 1
            summary["by_kind"][kind]["passed"] += 1
        else:
            summary["failed"].append(r)
        total_lat += r.get("latency", 0.0)

    summary["avg_latency"] = total_lat / len(results)
    for stats in summary["by_kind"].values():
        stats["rate"] = (stats["passed"] / stats["total"] * 100.0) if stats["total"] > 0 else 0.0
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Runner tolok ukur API RAG")
    parser.add_argument("cases_file", help="Path ke berkas YAML kasus uji")
    parser.add_argument("--url", default="http://localhost:8000", help="URL basis API")
    parser.add_argument("--kind", help="Saring kasus berdasarkan kind")
    parser.add_argument("--timeout", type=float, default=180.0, help="Batas waktu per permintaan (detik)")
    args = parser.parse_args()

    cases = load_cases(args.cases_file)
    if args.kind:
        cases = [c for c in cases if c.get("kind") == args.kind]

    results = []
    with httpx.Client() as client:
        for case in cases:
            try:
                resp_data, lat = run_case(client, args.url, case, timeout=args.timeout)
                passed, reasons = score_case(case, resp_data)
            except Exception as exc:
                passed, reasons, lat = False, [f"galat jaringan: {exc}"], 0.0

            results.append({
                "id": case.get("id", "tanpa-id"),
                "kind": case.get("kind", "answer"),
                "passed": passed,
                "reasons": reasons,
                "latency": lat,
            })

    s = summarize(results)
    for kind, stats in s["by_kind"].items():
        print(f"{kind}: {stats['rate']:.1f}% lulus ({stats['passed']}/{stats['total']})")
    print(f"Rata-rata latensi: {s['avg_latency']:.2f} detik")

    if s["failed"]:
        print("Kasus gagal:")
        for f in s["failed"]:
            print(f"- [{f['id']}] {'; '.join(f['reasons'])}")
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
