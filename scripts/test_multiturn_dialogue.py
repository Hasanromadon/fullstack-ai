"""Script pengujian multi-turn interaktif menyeluruh (10-12 turn berurutan).

Menguji:
1. Topic Setup (UMK 2026)
2. Follow-up eliptis & kata ganti (Kota Bekasi)
3. Resolusi nilai ekstrem (Kabupaten Subang/Kota Banjar)
4. Komparasi matematika & selisih (Deterministic Math Engine)
5. Topic Shift ke HR Policy (Cuti Tahunan)
6. Conditional requirement (<1 tahun)
7. Special leave (Cuti Nikah)
8. SOP & Prosedur lengkap (Verifikasi Anti-Prompt Leakage)
9. WFH & Jam kerja
10. Cross-topic synthesis (Cuti khusus vs cuti tahunan)
11. Out-of-Domain Graceful Refusal (Resep Rendang)
12. Fast-Path Pleasantry (Terima kasih)
"""

import sys
import time
import uuid
import json
import httpx

BASE_URL = "http://localhost:8000/api/v1/rag/query"

TEST_TURNS = [
    {
        "turn": 1,
        "label": "Topik Awal: Eksistensi Data UMK",
        "question": "Halo, apakah anda memiliki data UMK tahun 2026?",
        "expected_keywords": ["umk", "2026"],
        "forbidden_keywords": ["asn", "simaster", "informasi tidak ditemukan"]
    },
    {
        "turn": 2,
        "label": "Follow-Up Entitas Tertentu: Kota Bekasi",
        "question": "Berapa besaran UMK untuk Kota Bekasi?",
        "expected_keywords": ["5.999.443", "bekasi"],
        "forbidden_keywords": ["asn", "simaster"]
    },
    {
        "turn": 3,
        "label": "Kueri Superlatif Eliptis: Nilai Terendah",
        "question": "Kalau yang paling rendah di daerah mana dan berapa nilainya?",
        "expected_keywords": ["banjar", "2.221.468"],
        "forbidden_keywords": ["asn", "simaster"]
    },
    {
        "turn": 4,
        "label": "Penalaran Komparatif & Aritmatika: Selisih Keduanya",
        "question": "Berapa selisih antara Kota Bekasi dengan daerah terendah tersebut?",
        "expected_keywords": ["selisih", "bekasi"],
        "forbidden_keywords": ["asn", "simaster"]
    },
    {
        "turn": 5,
        "label": "Topic Shift: Kebijakan Cuti HR Internal",
        "question": "Berapa hari jatah cuti tahunan yang berhak diterima karyawan?",
        "expected_keywords": ["12", "hari", "cuti tahunan", "1 tahun"],
        "forbidden_keywords": ["asn", "simaster"]
    },
    {
        "turn": 6,
        "label": "Kueri Kondisional: Belum 1 Tahun Masa Kerja",
        "question": "Kalau saya belum genap 1 tahun bekerja, apakah sudah berhak?",
        "expected_keywords": ["belum", "1 tahun", "syarat"],
        "forbidden_keywords": ["asn", "simaster"]
    },
    {
        "turn": 7,
        "label": "Cuti Spesial: Pernikahan",
        "question": "Bagaimana dengan cuti spesial untuk pernikahan?",
        "expected_keywords": ["3", "hari", "pernikahan"],
        "forbidden_keywords": ["asn", "simaster"]
    },
    {
        "turn": 8,
        "label": "Prosedur Lengkap (Verifikasi Anti-Leakage ASN)",
        "question": "Bagaimana prosedur dan tahapan lengkap pengajuannya?",
        "expected_keywords": ["pengajuan", "hari"],
        "forbidden_keywords": ["asn", "simaster", "kepala dinas", "pns"]
    },
    {
        "turn": 9,
        "label": "Kebijakan Kerja Jarak Jauh (WFH)",
        "question": "Apakah perusahaan mengizinkan kerja dari rumah (WFH) dan berapa hari seminggu?",
        "expected_keywords": ["2", "hari", "wfh", "lead"],
        "forbidden_keywords": ["asn", "simaster"]
    },
    {
        "turn": 10,
        "label": "Sintesis Lintas Naskah: Cuti Khusus vs Cuti Tahunan",
        "question": "Apakah cuti menikah tersebut memotong jatah cuti tahunan yang 12 hari?",
        "expected_keywords": ["tanpa memotong", "khusus", "tahunan"],
        "forbidden_keywords": ["asn", "simaster"]
    },
    {
        "turn": 11,
        "label": "Uji Out-of-Domain (Graceful Refusal)",
        "question": "Bagaimana resep dan takaran bumbu memasak rendang daging sapi khas Minang?",
        "expected_keywords": ["tidak ditemukan dalam dokumen resmi"],
        "forbidden_keywords": ["santan", "lengkuas", "kelapa"]
    },
    {
        "turn": 12,
        "label": "Fast-Path Penutup (Pleasantry)",
        "question": "Terima kasih banyak atas penjelasannya!",
        "expected_keywords": ["sama-sama", "senang", "bantu"],
        "forbidden_keywords": ["dokumen resmi", "error"]
    }
]


def run_multi_turn_test():
    session_id = f"test-multiturn-{uuid.uuid4().hex[:8]}"
    print("=" * 80)
    print(f"🚀 MEMULAI PENGUJIAN MULTI-TURN RAG MENYELURUH (12 TURN)")
    print(f"Session ID : {session_id}")
    print(f"Endpoint   : {BASE_URL}")
    print("=" * 80)

    client = httpx.Client(timeout=120.0)
    results = []

    for item in TEST_TURNS:
        turn_num = item["turn"]
        q = item["question"]
        label = item["label"]
        print(f"\n--- [Turn {turn_num:02d}] {label} ---")
        print(f"Q: {q}")

        payload = {
            "question": q,
            "session_id": session_id,
            "user_id": "test_user_dialogue"
        }

        start_time = time.perf_counter()
        try:
            resp = client.post(BASE_URL, json=payload)
            elapsed = time.perf_counter() - start_time
            if resp.status_code != 200:
                print(f"❌ HTTP Error {resp.status_code}: {resp.text}")
                results.append({"turn": turn_num, "status": "FAIL_HTTP", "time": elapsed})
                continue

            body = resp.json()
            data = body.get("data", {})
            answer = data.get("answer", "")
            sources = data.get("sources", [])
            cache_hit = data.get("cache_hit", False)

            print(f"A: {answer}")
            print(f"⏱️ Waktu: {elapsed:.2f}s | Cache: {cache_hit} | Dokumen Rujukan: {len(sources)}")
            if sources:
                src_names = [f"{s['metadata'].get('source')} (Hal. {s['metadata'].get('page') or '?'})" for s in sources]
                print(f"   Kutipan: {', '.join(src_names)}")

            # Validasi kata kunci yang diharapkan
            lower_ans = answer.lower()
            missing_expected = [k for k in item["expected_keywords"] if k.lower() not in lower_ans]
            leaked_forbidden = [k for k in item["forbidden_keywords"] if k.lower() in lower_ans]

            is_ok = (len(missing_expected) == 0) and (len(leaked_forbidden) == 0)
            if is_ok:
                print("✅ Turn PASS (Format akurat, zero-leakage)")
                results.append({"turn": turn_num, "status": "PASS", "time": elapsed})
            else:
                if leaked_forbidden:
                    print(f"⚠️ PROMPT LEAKAGE DETECTED: {leaked_forbidden}")
                if missing_expected:
                    print(f"⚠️ Missing expected keywords: {missing_expected}")
                results.append({
                    "turn": turn_num,
                    "status": "PARTIAL",
                    "time": elapsed,
                    "missing": missing_expected,
                    "leaked": leaked_forbidden
                })

        except Exception as exc:
            print(f"❌ Exception: {exc}")
            results.append({"turn": turn_num, "status": "EXCEPTION", "time": 0.0})

    print("\n" + "=" * 80)
    print("📊 REKAPITULASI HASIL MULTI-TURN TEST:")
    passed_cnt = sum(1 for r in results if r["status"] == "PASS")
    total_cnt = len(results)
    print(f"Total Turn : {total_cnt}")
    print(f"Pass Rate  : {passed_cnt}/{total_cnt} ({passed_cnt / total_cnt * 100:.1f}%)")
    for r in results:
        status_icon = "✅" if r["status"] == "PASS" else ("⚠️" if r["status"] == "PARTIAL" else "❌")
        print(f"Turn {r['turn']:02d}: {status_icon} [{r['status']}] {r.get('time', 0):.2f}s")
    print("=" * 80)


if __name__ == "__main__":
    run_multi_turn_test()
