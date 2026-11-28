import asyncio
import os
import uuid
from typing import Optional, List
import re
from fastapi import APIRouter, Depends, Form, Response, UploadFile, File, BackgroundTasks, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from app.core.config import settings
from app.schemas.common import StandardResponse
from app.schemas.rag import (
    IngestRequest,
    IngestResponse,
    IngestJobResponse,
    RAGQueryRequest,
    RAGQueryResponse
)
from app.services.rag_service import RAGService
from app.services.taxonomy_service import TaxonomyService
from app.services.evaluation_service import RAGEvaluationService
from app.services.document_parser import ALLOWED_EXTENSIONS, DocumentParserService, max_file_size_bytes
from app.services.job_service import IngestionJobService
from app.services.rag.eval_benchmark_runner import execute_synthetic_benchmark
from app.api.deps import (
    get_rag_service,
    get_taxonomy_service,
    get_evaluation_service,
    get_job_service,
    get_principal,
    require_admin,
    tenant_for,
    verify_api_key
)
from app.core.auth import Principal
from app.workers.ingestion_worker import process_document_job

router = APIRouter()
_TENANT_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")

class AddClusterRequest(BaseModel):
    words: List[str] = Field(..., min_length=2, description="Daftar kata/istilah sinonim, misal ['wfh', 'remote', 'telework']")

@router.post(
    "/query",
    response_model=StandardResponse[RAGQueryResponse],
    summary="Query Enterprise Knowledge Base via Semantic RAG"
)
async def query_knowledge_base(
    request: RAGQueryRequest,
    http_response: Response,
    rag_service: RAGService = Depends(get_rag_service),
    principal: Principal = Depends(get_principal),
):
    """Mencari dokumen relevan di Qdrant Vector Store dengan Guardrail, Semantic Cache, dan FlashRank Re-Ranking."""
    request.tenant_id = tenant_for(principal, request.tenant_id)
    result, latency = await rag_service.query_rag_graph(request)

    # Injeksi W3C Server-Timing header (Cache vs retrieval vs rerank vs llm)
    if latency.cache_hit:
        http_response.headers["Server-Timing"] = (
            f"total;dur={latency.total_ms}, "
            f"cache;desc=HIT;dur={latency.cache_lookup_ms or 0}"
        )
    else:
        http_response.headers["Server-Timing"] = (
            f"total;dur={latency.total_ms}, "
            f"cache;desc=MISS, "
            f"retrieval;dur={latency.retrieval_ms or 0}, "
            f"rerank;dur={latency.rerank_ms or 0}, "
            f"llm;dur={latency.llm_ms or 0}"
        )

    return StandardResponse(
        success=True,
        message="RAG query completed successfully",
        data=result,
        latency=latency
    )

@router.post(
    "/query/stream",
    summary="Stream Enterprise Knowledge Base answer via Server-Sent Events (SSE)"
)
async def stream_knowledge_base_query(
    request: RAGQueryRequest,
    rag_service: RAGService = Depends(get_rag_service),
    principal: Principal = Depends(get_principal),
):
    """Streaming response RAG token-demi-token via SSE dengan pelacakan sitasi, status pipeline, dan TTFT."""
    request.tenant_id = tenant_for(principal, request.tenant_id)
    return StreamingResponse(
        rag_service.stream_rag_query(request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )

@router.post(
    "/ingest",
    response_model=StandardResponse[IngestResponse],
    summary="Ingest new documents into Qdrant Vector DB"
)
async def ingest_documents(
    request: IngestRequest,
    rag_service: RAGService = Depends(get_rag_service),
    principal: Principal = Depends(get_principal),
):
    """Menambahkan dokumen atau teks baru ke dalam Vector Database."""
    if not principal.is_admin:
        # Kunci terikat tenant: setiap dokumen dipaksa ke tenant pemilik kunci; tenant lain ditolak.
        for doc in request.documents:
            doc.metadata = dict(doc.metadata or {})
            doc.metadata["tenant_id"] = tenant_for(principal, doc.metadata.get("tenant_id"))
    result = await rag_service.ingest_documents(request)
    return StandardResponse(
        success=True,
        message=f"Successfully ingested {result.total_ingested} documents",
        data=result
    )

@router.post(
    "/ingest/file",
    response_model=StandardResponse[IngestJobResponse],
    status_code=status.HTTP_202_ACCEPTED,
    summary="Asynchronous enterprise document ingestion (PDF, Markdown, or Text) via ARQ Redis Queue"
)
async def ingest_file(
    background_tasks: BackgroundTasks,
    response: Response,
    file: UploadFile = File(..., description="File dokumen (PDF, gambar/scan, MD, atau TXT; batas ukuran: pengaturan MAX_UPLOAD_MB, bawaan 10 MB)"),
    tenant_id: Optional[str] = Form(default=None, description="Tenant/organisasi pemilik dokumen (isolasi multi-tenant)"),
    job_service: IngestionJobService = Depends(get_job_service),
    rag_service: RAGService = Depends(get_rag_service),
    principal: Principal = Depends(get_principal),
):
    """Menerima unggahan file fisik, men-stage file ke disk sementara, dan mendispatch ke background worker."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="Nama file tidak valid atau kosong.")

    safe_filename = DocumentParserService.sanitize_filename(file.filename)
    ext = os.path.splitext(safe_filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Format file '{ext}' tidak didukung. Format yang diperbolehkan: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
        )

    tenant = (tenant_id or "").strip() or None
    if tenant and not _TENANT_ID_PATTERN.fullmatch(tenant):
        raise HTTPException(status_code=400, detail="tenant_id hanya boleh berisi huruf, angka, '-', '_', '.' (maks 64 karakter).")
    tenant = tenant_for(principal, tenant)

    # Baca bertahap: berhenti segera saat melewati batas, tanpa memuat seluruh unggahan ke memori.
    buffer = bytearray()
    while True:
        part = await file.read(1024 * 1024)
        if not part:
            break
        buffer.extend(part)
        if len(buffer) > max_file_size_bytes():
            raise HTTPException(status_code=413, detail=f"Ukuran file melebihi batas maksimal {settings.MAX_UPLOAD_MB} MB.")
    content_bytes = bytes(buffer)
    if len(content_bytes) == 0:
        raise HTTPException(status_code=400, detail="File kosong (0 bytes).")

    staging_dir = settings.INGESTION_STAGING_DIR
    os.makedirs(staging_dir, exist_ok=True)

    job_id = f"job-{uuid.uuid4().hex[:12]}"
    staged_path = os.path.abspath(os.path.join(staging_dir, f"{job_id}_{safe_filename}"))
    with open(staged_path, "wb") as f:
        f.write(content_bytes)

    ingest_metadata = {"source": safe_filename, "file_type": ext.lstrip(".")}
    if tenant:
        ingest_metadata["tenant_id"] = tenant

    job_record = await asyncio.to_thread(job_service.create_job, job_id=job_id, filename=safe_filename)

    dispatched = await job_service.dispatch_ingestion_task(
        job_id=job_id,
        file_path=staged_path,
        filename=safe_filename,
        metadata=ingest_metadata
    )

    if not dispatched:
        background_tasks.add_task(
            process_document_job,
            ctx={"job_service": job_service, "rag_service": rag_service},
            job_id=job_id,
            file_path=staged_path,
            filename=safe_filename,
            metadata=ingest_metadata
        )

    response.status_code = status.HTTP_202_ACCEPTED
    return StandardResponse(
        success=True,
        message=f"Dokumen '{safe_filename}' diterima dan dijadwalkan untuk diproses di background worker.",
        data=job_record
    )

@router.get(
    "/ingest/jobs/{job_id}",
    response_model=StandardResponse[IngestJobResponse],
    summary="Get background ingestion job status and progress"
)
async def get_ingest_job_status(
    job_id: str,
    job_service: IngestionJobService = Depends(get_job_service)
):
    """Memeriksa status proses ingestion dokumen di background worker."""
    job = await asyncio.to_thread(job_service.get_job, job_id)
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job dengan ID '{job_id}' tidak ditemukan di database status."
        )

    return StandardResponse(
        success=True,
        message=f"Status job {job_id}: {job.status.value}",
        data=job
    )

@router.get(
    "/documents",
    summary="Daftar dokumen yang terindeks (per tenant)",
)
async def list_documents(
    tenant_id: Optional[str] = None,
    rag_service: RAGService = Depends(get_rag_service),
    principal: Principal = Depends(get_principal),
):
    """Kunci terikat tenant hanya melihat dokumen tenant-nya. Kunci admin tanpa `tenant_id` melihat semua tenant."""
    if principal.is_admin and not tenant_id:
        documents = await rag_service.list_documents(None, all_tenants=True)
    else:
        documents = await rag_service.list_documents(tenant_for(principal, tenant_id), all_tenants=False)
    return StandardResponse(
        success=True,
        message=f"{len(documents)} dokumen terindeks.",
        data={"total": len(documents), "documents": documents},
    )

@router.delete(
    "/documents",
    summary="Hapus satu dokumen (seluruh chunk) beserta cache jawaban yang bersumber darinya",
)
async def delete_document(
    source: str,
    tenant_id: Optional[str] = None,
    rag_service: RAGService = Depends(get_rag_service),
    principal: Principal = Depends(get_principal),
):
    """Menghapus dokumen per nama sumber. Kunci terikat tenant hanya dapat menghapus dokumen tenant-nya sendiri."""
    effective_tenant = tenant_for(principal, tenant_id)
    deleted = await rag_service.delete_source(source, effective_tenant)
    if deleted == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Dokumen '{source}' tidak ditemukan.")
    return StandardResponse(
        success=True,
        message=f"Dokumen '{source}' dihapus ({deleted} chunk); cache terkait dibersihkan.",
        data={"source": source, "tenant_id": effective_tenant, "chunks_deleted": deleted},
    )

@router.get(
    "/taxonomy",
    summary="Get dynamic domain taxonomy synonym clusters"
)
async def get_taxonomy(
    taxonomy_service: TaxonomyService = Depends(get_taxonomy_service)
):
    """Melihat daftar klaster sinonim aktif yang tersimpan di Redis."""
    clusters = [list(c) for c in taxonomy_service._in_memory_clusters]
    return StandardResponse(
        success=True,
        message="Dynamic taxonomy fetched successfully",
        data={"total_clusters": len(clusters), "clusters": clusters}
    )

@router.post(
    "/taxonomy/cluster",
    summary="Add dynamic domain taxonomy synonym cluster"
)
async def add_taxonomy_cluster(
    req: AddClusterRequest,
    taxonomy_service: TaxonomyService = Depends(get_taxonomy_service),
    _admin: Principal = Depends(require_admin),
):
    """Menambahkan klaster sinonim baru secara dinamis ke Redis tanpa restart backend."""
    success = await asyncio.to_thread(taxonomy_service.add_cluster, req.words)
    return StandardResponse(
        success=success,
        message="Klaster taksonomi berhasil ditambahkan ke Redis" if success else "Gagal menambahkan klaster",
        data={"cluster": req.words}
    )

@router.get(
    "/metrics",
    summary="Get production RAG evaluation metrics (Ragas, TruLens, DeepEval standard)"
)
async def get_rag_metrics(
    eval_service: RAGEvaluationService = Depends(get_evaluation_service),
    _admin: Principal = Depends(require_admin),
):
    """Mengambil metrik kualitas dan performa sistem RAG level produksi."""
    data = await asyncio.to_thread(eval_service.get_aggregate_metrics)
    return StandardResponse(
        success=True,
        message="RAG production metrics retrieved successfully",
        data=data
    )

@router.post(
    "/eval/benchmark",
    summary="Run synthetic evaluation benchmark suite against live RAG pipeline"
)
async def run_eval_benchmark(
    rag_service: RAGService = Depends(get_rag_service),
    eval_service: RAGEvaluationService = Depends(get_evaluation_service),
    _admin: Principal = Depends(require_admin),
):
    """Menjalankan evaluasi sintetis Ragas/DeepEval standar industri pada pipeline RAG aktif."""
    summary = await execute_synthetic_benchmark(rag_service, eval_service)
    return StandardResponse(
        success=True,
        message=f"Benchmark selesai. Pass rate: {summary['pass_rate'] * 100}%",
        data=summary
    )

class VerifyMathRequest(BaseModel):
    query: str = Field(..., description="Pertanyaan perhitungan atau komparasi matematika")
    contexts: List[str] = Field(..., description="Konteks teks dokumen yang memuat angka")

@router.post("/verify-math", summary="Deterministic Arithmetic & Math Grounding Verification")
async def verify_math_calculation(req: VerifyMathRequest):
    """Mengevaluasi dan menghitung kalkulasi secara deterministik dengan Decimal Python."""
    from app.services.rag.math_engine import DeterministicMathEngine
    docs = [{"text": c} for c in req.contexts]
    result = DeterministicMathEngine.verify_and_compute(req.query, docs)
    return StandardResponse(
        success=True,
        message="Kalkulasi berhasil dievaluasi." if result else "Tidak terdeteksi operasi matematika atau operand valid.",
        data=result
    )

class ClauseGraphRequest(BaseModel):
    documents: List[str] = Field(..., description="Daftar teks pasal, seksi, atau dokumen regulasi")

@router.post("/clause-graph", summary="Extract Regulatory Clause Graph & Cross-References")
async def extract_regulatory_clause_graph(req: ClauseGraphRequest):
    """Mengekstraksi graf klausul dan dependensi rujukan silang antar pasal secara deterministik."""
    from app.services.rag.clause_graph_linking import ClauseGraphLinker
    graph_data = ClauseGraphLinker.build_clause_graph([{"text": d} for d in req.documents])
    return StandardResponse(
        success=True, message="Graf dependensi regulasi berhasil dibangun.", data=graph_data
    )
