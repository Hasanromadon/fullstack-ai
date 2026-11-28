"""Script pengujian regresi multi-turn nyata berdasarkan skenario interaktif user (10 Turn).

Menguji:
1. Turn 1: Cuti tahunan & syarat 1 tahun
2. Turn 2: Pertanyaan kondisional 356 hari
3. Turn 3: Kalkulasi sisa hari cuti (12 - 10 = 2 hari)
4. Turn 4: Identity Preservation pertanyaan mandiri (ada berapa jenis cuti?)
5. Turn 5: Prosedur pengajuan cuti lengkap (Anti-leakage ASN/SiMaster)
6. Turn 6: Pertanyaan data UMK (Verifikasi eksistensi dokumen)
7. Turn 7: UMK Tertinggi (Kota Bekasi Rp 5.999.443)
8. Turn 8: UMK Terendah (Kota Banjar Rp 2.221.468)
9. Turn 9: Selisih UMK (Deterministic Math: Rp 3.777.975)
10. Turn 10: Fast-Path Pleasantry (Terima kasih)
"""

import sys
import uuid
import httpx

BASE_URL = "http://localhost:8000/api/v1/rag/query"

TEST_TURNS = [
    {
        "turn": 1,
        "label": "Cuti tahunan & syarat masa kerja",
        "question": "Berapa jatah cuti tahunan karyawan tetap dan bagaimana syaratnya?",
        "expected_keywords": ["12", "1 tahun", "hr portal"],
        "forbidden_keywords": ["asn", "simaster"]
    },
    {
        "turn": 2,
        "label": "Kondisi masa kerja 356 hari",
        "question": "kalau saya 356 hari?",
        "expected_keywords": ["1 tahun", "12 hari"],
        "forbidden_keywords": ["asn", "simaster"]
    },
    {
        "turn": 3,
        "label": "Kalkulasi sisa kuota cuti tahunan",
        "question": "jika saya ambil cuti 10 hari, sisanya berapa?",
        "expected_keywords": ["2", "hari"],
        "forbidden_keywords": ["9 hari", "356"]
    },
    {
        "turn": 4,
        "label": "Identity Preservation: Jumlah jenis cuti",
        "question": "ada berapa jenis cuti?",
        "expected_keywords": ["jenis", "cuti"],
        "forbidden_keywords": ["356", "365", "9 hari"]
    },
    {
        "turn": 5,
        "label": "Prosedur operasional pengajuan cuti",
        "question": "apakah ada prosedur pengajuan cuti yang lengkap?",
        "expected_keywords": ["portal", "hari kerja"],
        "forbidden_keywords": ["asn", "simaster", "pns"]
    },
    {
        "turn": 6,
        "label": "Konfirmasi ketersediaan data UMK 2026",
        "question": "apakah anda memiliki data umk?",
        "expected_keywords": ["umk", "2026"],
        "forbidden_keywords": ["informasi tidak ditemukan"]
    },
    {
        "turn": 7,
        "label": "Nilai UMK tertinggi",
        "question": "umk tertinggi?",
        "expected_keywords": ["bekasi", "5.999.443"],
        "forbidden_keywords": ["asn", "simaster"]
    },
    {
        "turn": 8,
        "label": "Nilai UMK terendah",
        "question": "terendah?",
        "expected_keywords": ["banjar", "2.221.468"],
        "forbidden_keywords": ["asn", "simaster"]
    },
    {
        "turn": 9,
        "label": "Selisih nilai UMK kedua daerah",
        "question": "selisihnya?",
        "expected_keywords": ["3.777.975", "selisih"],
        "forbidden_keywords": ["asn", "simaster"]
    },
    {
        "turn": 10,
        "label": "Fast-Path Penutup (Pleasantry)",
        "question": "terima kasih",
        "expected_keywords": ["sama-sama", "senang", "bantu"],
        "forbidden_keywords": ["dokumen resmi", "error"]
    }
]


def run_test():
    session_id = f"test-regression-exact-{uuid.uuid4().hex[:8]}"
    print("=" * 80)
    print(f"🚀 PENGUJIAN REGRESI MULTI-TURN 10-TURN NYATA")
    print(f"Session ID : {session_id}")
    print(f"Endpoint   : {BASE_URL}")
    print("=" * 80)

    passed_count = 0
    total = len(TEST_TURNS)

    for item in TEST_TURNS:
        turn = item["turn"]
        label = item["label"]
        q = item["question"]
        expected = item["expected_keywords"]
        forbidden = item["forbidden_keywords"]

        print(f"\n--- [Turn {turn:02d}] {label} ---")
        print(f"Q: {q}")

        try:
            res = httpx.post(
                BASE_URL,
                json={"question": q, "session_id": session_id},
                timeout=60.0
            )
            data = res.json().get("data", {})
            ans = data.get("answer", "")
            clean_ans = ans.split("Rujukan:")[0].strip()
            print(f"A: {clean_ans}")

            ans_lower = ans.lower()
            missing = [k for k in expected if k.lower() not in ans_lower]
            leaked = [k for k in forbidden if k.lower() in ans_lower]

            if missing:
                print(f"⚠️ Missing expected keywords: {missing}")
            if leaked:
                print(f"❌ LEAKAGE DETECTED: {leaked}")

            if not missing and not leaked:
                print("✅ Turn PASS")
                passed_count += 1
            else:
                print("❌ Turn FAILED")

        except Exception as e:
            print(f"❌ Error during request: {e}")

    print("\n" + "=" * 80)
    print(f"📊 REKAPITULASI: {passed_count}/{total} Turn PASSED ({passed_count/total*100:.1f}%)")
    print("=" * 80)
    return passed_count == total


if __name__ == "__main__":
    success = run_test()
    sys.exit(0 if success else 1)
