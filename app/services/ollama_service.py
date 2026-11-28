import json
import time
from typing import AsyncGenerator, Dict, Any, Optional, Tuple
import httpx
from fastapi import HTTPException
from app.core.config import settings
from app.schemas.ai import GenerateRequest, GenerateResponseData, ExtractRequest, TicketAnalysis
from app.schemas.common import LatencyBreakdown

class OllamaService:
    def __init__(self):
        self.base_url = settings.OLLAMA_BASE_URL
        self.timeout = settings.REQUEST_TIMEOUT
        self.default_model = settings.DEFAULT_MODEL
        self.fallback_model = settings.FALLBACK_MODEL
        self.keep_alive = settings.OLLAMA_KEEP_ALIVE

    async def is_healthy(self) -> bool:
        """Cek apakah daemon Ollama aktif dan merespon."""
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                res = await client.get(f"{self.base_url}/api/tags")
                return res.status_code == 200
        except Exception:
            return False

    def _prepare_payload(self, req: GenerateRequest, model_override: Optional[str] = None, stream: bool = False) -> Dict[str, Any]:
        return {
            "model": model_override or req.model or self.default_model,
            "prompt": req.prompt,
            "system": req.system_prompt,
            "stream": stream,
            "keep_alive": self.keep_alive,
            "options": {
                "temperature": req.temperature
            }
        }

    async def generate_completion(self, req: GenerateRequest) -> Tuple[GenerateResponseData, LatencyBreakdown, bool]:
        """Memproses inferensi LLM dengan auto-fallback dan SLA tracking."""
        start_time = time.perf_counter()
        target_model = req.model or self.default_model
        fallback_triggered = False

        try:
            payload = self._prepare_payload(req, model_override=target_model, stream=False)
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                res = await client.post(f"{self.base_url}/api/generate", json=payload)
                if res.status_code != 200 and target_model != self.fallback_model:
                    # Trigger Fallback
                    fallback_triggered = True
                    payload = self._prepare_payload(req, model_override=self.fallback_model, stream=False)
                    res = await client.post(f"{self.base_url}/api/generate", json=payload)

                if res.status_code != 200:
                    raise HTTPException(status_code=res.status_code, detail=f"Ollama provider error: {res.text}")
                
                data = res.json()
                total_duration = round((time.perf_counter() - start_time) * 1000, 2)
                
                response_data = GenerateResponseData(
                    model=payload["model"],
                    reply=data.get("response", "").strip(),
                    total_duration_ms=total_duration,
                    prompt_eval_count=data.get("prompt_eval_count"),
                    eval_count=data.get("eval_count")
                )

                latency = LatencyBreakdown(
                    llm_ms=total_duration,
                    total_ms=total_duration
                )

                return response_data, latency, fallback_triggered

        except httpx.ConnectError:
            raise HTTPException(
                status_code=503,
                detail="Layanan Ollama tidak terhubung. Pastikan daemon Ollama aktif di localhost:11434"
            )

    async def extract_structured_ticket(self, req: ExtractRequest) -> Tuple[TicketAnalysis, LatencyBreakdown, bool]:
        """Mengekstraksi teks mentah menjadi objek Pydantic v2 dengan pengukuran latensi SLA."""
        start_time = time.perf_counter()
        schema = TicketAnalysis.model_json_schema()
        system_prompt = (
            "You are an enterprise data extractor. Analyze the input text and return ONLY a valid JSON object matching this schema:\n"
            f"{json.dumps(schema, indent=2)}\n"
            "Return ONLY raw JSON, no markdown codeblocks, no commentary."
        )
        
        target_model = req.model or self.default_model
        payload = {
            "model": target_model,
            "prompt": f"Input text to analyze:\n\n{req.text}",
            "system": system_prompt,
            "format": "json",
            "stream": False,
            "keep_alive": self.keep_alive,
            "options": {"temperature": 0.1}
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                res = await client.post(f"{self.base_url}/api/generate", json=payload)
                if res.status_code != 200:
                    raise HTTPException(status_code=res.status_code, detail=f"Ollama error: {res.text}")
                
                data = res.json()
                raw_response = data.get("response", "").strip()
                if not raw_response and data.get("thinking"):
                    raw_response = data.get("thinking", "").strip()

                start_idx = raw_response.find("{")
                end_idx = raw_response.rfind("}")
                if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
                    raw_response = raw_response[start_idx:end_idx + 1]

                total_duration = round((time.perf_counter() - start_time) * 1000, 2)
                latency = LatencyBreakdown(llm_ms=total_duration, total_ms=total_duration)

                try:
                    parsed_json = json.loads(raw_response)
                    ticket = TicketAnalysis.model_validate(parsed_json)
                    return ticket, latency, False
                except Exception as val_err:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Gagal memvalidasi output model ke skema Pydantic: {str(val_err)}. Raw output: {raw_response}"
                    )
        except httpx.ConnectError:
            raise HTTPException(
                status_code=503,
                detail="Layanan Ollama tidak terhubung. Pastikan daemon Ollama aktif di localhost:11434"
            )

    async def stream_completion(self, req: GenerateRequest) -> AsyncGenerator[str, None]:
        """Streaming generator token-demi-token dengan tracking TTFT (Time to First Token)."""
        start_time = time.perf_counter()
        ttft_recorded = False
        first_token_time: Optional[float] = None

        payload = self._prepare_payload(req, stream=True)
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream("POST", f"{self.base_url}/api/generate", json=payload) as response:
                    if response.status_code != 200:
                        yield f"data: {json.dumps({'error': 'Gagal menghubungkan model'})}\n\n"
                        return

                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        chunk = json.loads(line)
                        token = chunk.get("response", "")
                        thinking = chunk.get("thinking", "")
                        is_done = chunk.get("done", False)

                        if not token and not thinking and not is_done:
                            continue

                        # Rekam TTFT pada kemunculan token / thinking pertama
                        current_ttft = None
                        if not ttft_recorded and (token or thinking):
                            first_token_time = round((time.perf_counter() - start_time) * 1000, 2)
                            current_ttft = first_token_time
                            ttft_recorded = True

                        total_duration = None
                        if is_done:
                            total_duration = round((time.perf_counter() - start_time) * 1000, 2)

                        data_to_send = {
                            "token": token if token else None,
                            "thinking": thinking if thinking else None,
                            "done": is_done,
                            "ttft_ms": current_ttft,
                            "total_ms": total_duration
                        }
                        yield f"data: {json.dumps(data_to_send)}\n\n"
                        if is_done:
                            break
        except httpx.ConnectError:
            yield f"data: {json.dumps({'error': 'Koneksi ke Ollama terputus saat streaming'})}\n\n"
