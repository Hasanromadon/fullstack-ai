from fastapi import APIRouter, Depends
from app.api.deps import get_principal
from app.api.v1.endpoints import health, ai, rag, feedback, memory, dossier

api_router = APIRouter()

api_router.include_router(health.router, tags=["System Health"])
api_router.include_router(ai.router, prefix="/ai", tags=["AI Inference & Streaming"], dependencies=[Depends(get_principal)])
api_router.include_router(rag.router, prefix="/rag", tags=["Enterprise RAG & Knowledge Base"], dependencies=[Depends(get_principal)])
api_router.include_router(feedback.router, prefix="/feedback", tags=["Human-in-the-Loop Feedback"], dependencies=[Depends(get_principal)])
api_router.include_router(memory.router, prefix="/memory", tags=["Personalized Long-Term Memory"], dependencies=[Depends(get_principal)])
api_router.include_router(dossier.router, prefix="/dossier", tags=["Executive Audit Dossier & Compliance"], dependencies=[Depends(get_principal)])
