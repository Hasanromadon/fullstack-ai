"""Layanan agen ReAct otonom dengan circuit breaker dan sesi multi-turn."""

import asyncio
import time
import logging
from typing import List, Dict, Any, Tuple, Optional

from app.services.llm_provider import get_chat_model
from langchain_core.messages import HumanMessage, ToolMessage, SystemMessage
from app.core.config import settings
from app.schemas.ai import AgentRequest, AgentResponseData, ToolExecutionLog
from app.schemas.common import LatencyBreakdown
from app.services.guardrail_service import EnterpriseGuardrailService
from app.services.memory_service import SessionMemoryService

from app.services.agent_repositories import (
    OrderRecord,
    InventoryItem,
    BaseOrderRepository,
    InMemoryOrderRepository,
    BaseInventoryRepository,
    InMemoryInventoryRepository,
    SqliteOrderRepository,
    SqliteInventoryRepository,
    create_order_repository,
    create_inventory_repository,
    order_repo,
    inventory_repo,
)
from app.services.agent_tools import (
    calculate_tax_and_salary,
    check_order_status,
    check_inventory_stock,
    calculate_order_cost,
    search_company_knowledge_base,
)

logger = logging.getLogger(__name__)

SYSTEM_PROMPT_AGENT = """Anda adalah asisten AI otonom enterprise yang bertindak sebagai problem solver cerdas.
Gunakan alat (tools) yang tersedia untuk menyelesaikan permintaan pengguna:
- Jika ditanya gaji bersih atau pajak: panggil calculate_tax_and_salary
- Jika ditanya status order atau pesanan: panggil check_order_status
- Jika ditanya stok barang di gudang: panggil check_inventory_stock
- Jika diminta menghitung total belanja atau biaya pesanan: panggil calculate_order_cost
- Jika ditanya aturan internal perusahaan (cuti, WFH, tunjangan kesehatan, SOP): panggil search_company_knowledge_base
- Jika pertanyaan adalah percakapan umum atau salam: jawab langsung secara ramah dan profesional dalam Bahasa Indonesia tanpa memanggil tool.

PENTING:
- Selesaikan tugas dengan memanggil tool yang relevan. Setelah menerima hasil tool, sintesis jawaban akhir yang komprehensif dalam Bahasa Indonesia.
- Jangan mengarang data teknis atau status fiktif jika tool mengembalikan hasil tidak ditemukan.
"""


class AgentService:
    def __init__(
        self,
        guardrail_service: EnterpriseGuardrailService = None,
        memory_service: SessionMemoryService = None,
        rag_service: Any = None
    ):
        self.base_url = settings.OLLAMA_BASE_URL
        self.default_model = settings.DEFAULT_MODEL
        self.rag_service = rag_service
        self.tools = [
            calculate_tax_and_salary,
            check_order_status,
            check_inventory_stock,
            calculate_order_cost,
            search_company_knowledge_base
        ]
        self.tools_map = {t.name: t for t in self.tools}
        self.guardrail_service = guardrail_service or EnterpriseGuardrailService()
        self.memory_service = memory_service or SessionMemoryService()

    async def run_agent(self, req: AgentRequest, max_iterations: int = 5) -> Tuple[AgentResponseData, LatencyBreakdown]:
        """Menjalankan iterative ReAct loop dengan memori sesi multi-turn dan circuit breaker."""
        start_time = time.perf_counter()

        session_id = await asyncio.to_thread(self.memory_service.get_or_create_session, req.session_id, tenant_id=getattr(req, "tenant_id", None))

        # Guardrail Security Check
        is_safe, sanitized_query, risk_reason = self.guardrail_service.validate_and_sanitize(req.question)
        if not is_safe:
            total_ms = round((time.perf_counter() - start_time) * 1000, 2)
            refusal = f"Akses Agent Ditolak oleh Enterprise Security Guardrail: {risk_reason}"
            return AgentResponseData(
                query=req.question,
                session_id=session_id,
                iterations=0,
                tools_used=[],
                final_reply=refusal
            ), LatencyBreakdown(total_ms=total_ms)

        # Muat riwayat sesi percakapan terdahulu
        history_msgs = await asyncio.to_thread(self.memory_service.get_history_messages, session_id, tenant_id=getattr(req, "tenant_id", None))

        # Model initialization dengan bind_tools via llm_provider
        agent_model_name = getattr(settings, "AGENT_MODEL", None) or getattr(req, "model", None) or self.default_model
        llm = get_chat_model(model=agent_model_name, temperature=0.1)
        llm_with_tools = llm.bind_tools(self.tools)

        # Inisialisasi daftar pesan
        messages = [SystemMessage(content=SYSTEM_PROMPT_AGENT)]
        messages.extend(history_msgs)
        messages.append(HumanMessage(content=sanitized_query))

        tools_used: List[ToolExecutionLog] = []
        iteration = 0
        final_answer = ""

        # Autonomous ReAct Loop dengan Circuit Breaker
        while iteration < max_iterations:
            iteration += 1
            logger.info(f"Agent iteration {iteration}/{max_iterations}")

            try:
                ai_msg = await llm_with_tools.ainvoke(messages)
            except Exception as e:
                logger.warning(f"Primary agent LLM '{agent_model_name}' failed, falling back to '{self.default_model}': {e}")
                fallback_llm = get_chat_model(model=self.default_model, temperature=0.1)
                fallback_with_tools = fallback_llm.bind_tools(self.tools)
                ai_msg = await fallback_with_tools.ainvoke(messages)

            messages.append(ai_msg)

            # Jika model tidak memanggil tool apapun, ReAct loop selesai
            if not ai_msg.tool_calls:
                final_answer = ai_msg.content if isinstance(ai_msg.content, str) else str(ai_msg.content)
                break

            # Eksekusi setiap tool call
            for tool_call in ai_msg.tool_calls:
                tool_name = tool_call["name"]
                tool_args = tool_call["args"]
                tool_id = tool_call["id"]

                logger.info(f"Executing tool: {tool_name} with args: {tool_args}")
                tool_start = time.perf_counter()

                tool_fn = self.tools_map.get(tool_name)
                if not tool_fn:
                    tool_output = f"Error: Tool '{tool_name}' tidak terdaftar pada sistem agen."
                else:
                    try:
                        # Mendukung tool sync maupun async
                        if asyncio.iscoroutinefunction(tool_fn.func):
                            tool_output = await tool_fn.ainvoke(tool_args)
                        else:
                            tool_output = await asyncio.to_thread(tool_fn.invoke, tool_args)
                    except Exception as err:
                        tool_output = f"Error saat eksekusi tool '{tool_name}': {str(err)}"

                tool_duration_ms = round((time.perf_counter() - tool_start) * 1000, 2)
                tools_used.append(ToolExecutionLog(
                    iteration=iteration,
                    tool_name=tool_name,
                    arguments=tool_args,
                    output=str(tool_output),
                    status="success"
                ))

                messages.append(ToolMessage(
                    content=str(tool_output),
                    tool_call_id=tool_id,
                    name=tool_name
                ))

        # Circuit breaker trigger jika loop habis tanpa konklusi
        if iteration >= max_iterations and not final_answer:
            final_answer = "Agen mencapai batas iterasi maksimum (Circuit Breaker) sebelum konklusi tercapai."

        total_ms = round((time.perf_counter() - start_time) * 1000, 2)

        # Output Sanitization & Guardrail
        _, clean_answer, _ = self.guardrail_service.validate_and_sanitize(final_answer.strip())

        # Simpan interaksi ke sesi percakapan
        await asyncio.to_thread(self.memory_service.add_interaction, session_id, sanitized_query, clean_answer, tenant_id=getattr(req, "tenant_id", None))

        response_data = AgentResponseData(
            query=req.question,
            session_id=session_id,
            iterations=iteration,
            tools_used=tools_used,
            final_reply=clean_answer
        )

        return response_data, LatencyBreakdown(total_ms=total_ms)


__all__ = [
    "OrderRecord",
    "InventoryItem",
    "BaseOrderRepository",
    "InMemoryOrderRepository",
    "BaseInventoryRepository",
    "InMemoryInventoryRepository",
    "SqliteOrderRepository",
    "SqliteInventoryRepository",
    "create_order_repository",
    "create_inventory_repository",
    "order_repo",
    "inventory_repo",
    "calculate_tax_and_salary",
    "check_order_status",
    "check_inventory_stock",
    "calculate_order_cost",
    "search_company_knowledge_base",
    "SYSTEM_PROMPT_AGENT",
    "AgentService",
]
