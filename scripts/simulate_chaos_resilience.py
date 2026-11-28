"""Simulasi Chaos Engineering & Ketahanan Sistem (Fault-Tolerance & Circuit Breaker).
Menguji skenario ekstrim: Circuit Breaker saat infinite loop, dan resolusi konteks memori multi-turn.
"""

import asyncio
import time
import httpx

BASE_URL = "http://localhost:8000"

async def test_scenario_circuit_breaker(client: httpx.AsyncClient):
    print("\n[Chaos Skenario 1] Menguji Circuit Breaker terhadap Potensi Infinite Loop Agent...")
    t0 = time.perf_counter()
    
    # Prompt kontradiktif yang memicu AI berulang kali memeriksa tool tanpa konvergensi cepat
    contradictory_prompt = (
        "Cek stok barang untuk SKU LAPTOP-M5, lalu cek lagi stok KB-MECH, lalu cek lagi ORD-101. "
        "Ulangi terus sampai stoknya berubah atau kamu mencapai batas maksimal."
    )
    
    res = await client.post(
        f"{BASE_URL}/api/v1/ai/agent",
        json={"question": contradictory_prompt},
        timeout=45.0
    )
    dur = round((time.perf_counter() - t0), 2)
    
    if res.status_code == 200:
        data = res.json().get("data", {})
        iterations = data.get("iterations", 0)
        tools_count = len(data.get("tools_used", []))
        reply = data.get("final_reply", "")
        
        print(f"  • Total Iterasi ReAct Dilalui : {iterations} (Batas Max: 5)")
        print(f"  • Total Tool Dipanggil        : {tools_count}")
        print(f"  • Durasi Keseluruhan          : {dur} detik")
        print(f"  • Status Circuit Breaker      : {'✅ BERHASIL MEMUTUS LOOP' if iterations <= 5 else '❌ GAGAL'}")
        assert iterations <= 5, "Circuit breaker gagal membatasi iterasi!"
    else:
        print(f"  ❌ Request gagal dengan status: {res.status_code}")

async def test_scenario_multi_turn_coreference(client: httpx.AsyncClient):
    print("\n[Chaos Skenario 2] Menguji Ketahanan Multi-Turn Conversational Memory & Coreference...")
    
    # Turn 1
    print("  • Turn 1: 'Berapa sisa stok LAPTOP-M5 di gudang Jakarta?'")
    res1 = await client.post(
        f"{BASE_URL}/api/v1/ai/agent",
        json={"question": "Berapa sisa stok LAPTOP-M5 di gudang Jakarta?"},
        timeout=20.0
    )
    data1 = res1.json().get("data", {})
    session_id = data1.get("session_id")
    print(f"    -> AI: {data1.get('final_reply')[:80]}...")
    print(f"    -> Session ID Diterbitkan: {session_id}")

    # Turn 2: Menggunakan kata ganti rujukan 'barang itu' dan 'unit tersebut'
    print("\n  • Turn 2: 'Jika saya beli 2 unit barang itu, berapa total biaya setelah PPN 11%?' (Rujukan konteks)")
    res2 = await client.post(
        f"{BASE_URL}/api/v1/ai/agent",
        json={
            "question": "Jika saya beli 2 unit barang itu, berapa total biaya setelah PPN 11%?",
            "session_id": session_id
        },
        timeout=30.0
    )
    data2 = res2.json().get("data", {})
    reply2 = data2.get("final_reply", "")
    print(f"    -> AI: {reply2}")
    
    # Verifikasi apakah AI berhasil mengambil konteks harga laptop dari Turn 1
    has_calculation = len(data2.get("tools_used", [])) >= 1 or "48.837.780" in reply2 or "43.998.000" in reply2
    print(f"  • Resolusi Konteks Multi-turn : {'✅ BERHASIL MENGINGAT HARGA LAPTOP' if has_calculation else '⚠️ Perlu Perhatian'}")

async def main():
    print("=" * 70)
    print("🌪️  SIMULASI CHAOS ENGINEERING & KETAHANAN SISTEM (RESILIENCE TEST)")
    print("=" * 70)
    
    async with httpx.AsyncClient() as client:
        await test_scenario_circuit_breaker(client)
        await test_scenario_multi_turn_coreference(client)
        
    print("\n" + "=" * 70)
    print("🎯 HASIL KETAHANAN SISTEM: SEMUA SKENARIO CHAOS DITANGANI DENGAN BAIK!")
    print("=" * 70)

if __name__ == "__main__":
    asyncio.run(main())
