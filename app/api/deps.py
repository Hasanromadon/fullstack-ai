from functools import lru_cache
from typing import Optional
from fastapi import Depends, Header, HTTPException, status
from app.core.auth import OPEN_PRINCIPAL, Principal, auth_enabled, bind_tenant, resolve_key
from app.core.config import settings
from app.services.ollama_service import OllamaService
from app.services.agent_service import AgentService
from app.services.rag_service import RAGService
from app.services.cache_service import SemanticCacheService
from app.services.guardrail_service import EnterpriseGuardrailService
from app.services.memory_service import SessionMemoryService
from app.services.user_profile_memory import UserProfileMemoryService
from app.services.feedback_service import FeedbackService
from app.services.taxonomy_service import TaxonomyService
from app.services.evaluation_service import RAGEvaluationService
from app.services.query_rewriter import ContextualQueryRewriter
from app.services.job_service import IngestionJobService

@lru_cache()
def get_ollama_service() -> OllamaService:
    return OllamaService()

@lru_cache()
def get_guardrail_service() -> EnterpriseGuardrailService:
    return EnterpriseGuardrailService()

@lru_cache()
def get_memory_service() -> SessionMemoryService:
    return SessionMemoryService()

@lru_cache()
def get_user_profile_memory_service() -> UserProfileMemoryService:
    return UserProfileMemoryService()

@lru_cache()
def get_taxonomy_service() -> TaxonomyService:
    return TaxonomyService()

@lru_cache()
def get_evaluation_service() -> RAGEvaluationService:
    return RAGEvaluationService()

@lru_cache()
def get_query_rewriter() -> ContextualQueryRewriter:
    return ContextualQueryRewriter()

@lru_cache()
def get_cache_service() -> SemanticCacheService:
    return SemanticCacheService(taxonomy_service=get_taxonomy_service())

@lru_cache()
def get_rag_service() -> RAGService:
    return RAGService(
        cache_service=get_cache_service(),
        guardrail_service=get_guardrail_service(),
        memory_service=get_memory_service(),
        taxonomy_service=get_taxonomy_service(),
        evaluation_service=get_evaluation_service(),
        query_rewriter=get_query_rewriter()
    )

@lru_cache()
def get_agent_service() -> AgentService:
    return AgentService(
        guardrail_service=get_guardrail_service(),
        memory_service=get_memory_service(),
        rag_service=get_rag_service()
    )

@lru_cache()
def get_feedback_service() -> FeedbackService:
    return FeedbackService()

@lru_cache()
def get_job_service() -> IngestionJobService:
    return IngestionJobService()

async def get_principal(
    x_api_key: Optional[str] = Header(None, alias=settings.API_KEY_NAME)
) -> Principal:
    """Identitas pemanggil. Mode terbuka bila tidak ada kunci dikonfigurasi; selain itu kunci valid wajib."""
    if not auth_enabled():
        return OPEN_PRINCIPAL
    principal = resolve_key(x_api_key)
    if principal is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Akses Ditolak: Kredensial API tidak valid atau header {settings.API_KEY_NAME} tidak disertakan."
        )
    return principal


async def require_admin(principal: Principal = Depends(get_principal)) -> Principal:
    """Endpoint lintas tenant (taksonomi global, benchmark) hanya untuk kunci admin."""
    if not principal.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Endpoint ini hanya untuk API key admin.")
    return principal


def tenant_for(principal: Principal, requested: Optional[str]) -> Optional[str]:
    """Tenant efektif untuk request; 403 bila kunci terikat tenant meminta tenant lain."""
    try:
        return bind_tenant(principal, requested)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))


async def verify_api_key(principal: Principal = Depends(get_principal)) -> Optional[str]:
    """Kompatibilitas: dependensi lama untuk endpoint mutasi. Kunci valid apa pun lolos."""
    return "authenticated" if principal.authenticated else None
