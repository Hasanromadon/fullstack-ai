import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
import json

BASE_URL = "http://localhost:8000/api/v1"

def print_separator(title):
    print("\n" + "=" * 65)
    print(f"🚀 {title}")
    print("=" * 65)

def run_demo():
    with httpx.Client(timeout=60.0) as client:
        # 0. Health Check
        print_separator("0. HEALTH CHECK STATUS")
        res = client.get(f"{BASE_URL}/health")
        print("Status Code:", res.status_code)
        print("Response:", json.dumps(res.json(), indent=2))

        # 1. Pydantic v2 Structured Extraction
        print_separator("1. PYDANTIC V2 STRUCTURED EXTRACTION")
        sample_complaint = (
            "Aplikasi tiba-tiba crash saat pembayaran langganan tahunan Rp 1.500.000. "
            "Kartu kredit terpotong 2 kali tapi akun masih gratis! Mohon refund segera!"
        )
        print("Input Teks Mentah:\n", sample_complaint)
        res = client.post(f"{BASE_URL}/ai/extract", json={"text": sample_complaint})
        print("\nHasil Validasi Skema Pydantic v2:")
        print(json.dumps(res.json().get("data", {}), indent=2))

        # 2. LangChain AI Agent Tool Calling
        print_separator("2. LANGCHAIN AI AGENT (TOOL CALLING)")
        agent_query = "Tolong hitung gaji bersih saya jika gaji pokok Rp 20.000.000 dengan pajak 10%"
        print("Pertanyaan User:\n", agent_query)
        res = client.post(f"{BASE_URL}/ai/agent", json={"question": agent_query})
        data = res.json().get("data", {})
        print("\nTools yang Dipanggil oleh AI:")
        for t in data.get("tools_used", []):
            print(f" - Tool: {t['tool_name']}() | Output: {t['output']}")
        print("\nJawaban Akhir Agent:\n", data.get("final_reply"))

        # 3. RAG dengan Qdrant
        print_separator("3. ENTERPRISE RAG KNOWLEDGE BASE (QDRANT)")
        rag_query = "Berapa jatah klaim kacamata dan asuransi yang bisa diganti per tahun?"
        print("Pertanyaan Dokumen:\n", rag_query)
        res = client.post(f"{BASE_URL}/rag/query", json={"question": rag_query, "top_k": 2})
        data = res.json().get("data", {})
        print("\nSumber Dokumen yang Ditemukan Vector DB:")
        for s in data.get("sources", []):
            print(f" - [{s['metadata'].get('source')}] {s['content'][:100]}...")
        print("\nJawaban Faktual AI:\n", data.get("answer"))

        print("\n" + "=" * 65)
        print("✅ SEMUA 4 FITUR ENTERPRISE BERHASIL DIJALANKAN DENGAN SEMPURNA!")
        print("=" * 65)

if __name__ == "__main__":
    run_demo()
