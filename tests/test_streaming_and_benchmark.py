import json
import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app
from tests.test_rag_stress_matrix import _corpus_contains

@pytest.mark.asyncio
async def test_rag_query_stream_sse_endpoint():
    if not await _corpus_contains("SDSN"):
        pytest.skip("Korpus live tidak memuat dokumen SDSN; not-found memang jawaban yang benar.")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {
            "question": "apakah itu SDSN?",
            "top_k": 3,
            "candidate_k": 10
        }
        
        stages_received = []
        async with client.stream("POST", "/api/v1/rag/query/stream", json=payload) as response:
            assert response.status_code == 200
            assert "text/event-stream" in response.headers.get("content-type", "")

            buffer = ""
            async for chunk in response.aiter_text():
                buffer += chunk
                while "\n\n" in buffer:
                    block, buffer = buffer.split("\n\n", 1)
                    for line in block.split("\n"):
                        if line.startswith("data: "):
                            try:
                                data = json.loads(line[6:])
                                stages_received.append(data.get("stage"))
                            except Exception:
                                pass

        assert "status" in stages_received
        assert "sources" in stages_received
        assert "done" in stages_received

@pytest.mark.asyncio
async def test_rag_eval_benchmark_endpoint():
    if not await _corpus_contains("SDSN"):
        pytest.skip("Benchmark sintetis memakai dokumen SDSN yang tidak ada di korpus live.")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/v1/rag/eval/benchmark")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "pass_rate" in data["data"]
        assert data["data"]["pass_rate"] >= 0.80
        assert len(data["data"]["results"]) == 5
