"""REST API Endpoints untuk Manajemen Memori Profil Pengguna Jangka Panjang (Mem0 Pattern)."""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from app.core.auth import Principal
from app.core.tenant_scope import scope_key
from app.api.deps import get_principal, get_user_profile_memory_service
from app.schemas.common import StandardResponse
from app.services.user_profile_memory import UserProfileMemoryService, UserFact

router = APIRouter()


class AddFactRequest(BaseModel):
    fact: str = Field(..., min_length=3, description="Isi fakta atau preferensi pengguna")
    category: Optional[str] = Field(default="general", description="identity | role | preference | constraint | context")


class UserProfileResponse(BaseModel):
    user_id: str
    total_facts: int
    facts: List[UserFact]
    formatted_directive: str


@router.get("/profile/{user_id}", response_model=StandardResponse[UserProfileResponse])
async def get_user_profile(
    user_id: str,
    memory_service: UserProfileMemoryService = Depends(get_user_profile_memory_service),
    principal: Principal = Depends(get_principal),
):
    """Mengambil seluruh memori fakta profil pengguna yang tersimpan."""
    owner = user_id if principal.is_admin else scope_key(principal.tenant_id, user_id)
    facts = memory_service.get_facts(owner)
    directive = memory_service.build_profile_directive(owner)
    data = UserProfileResponse(
        user_id=user_id,
        total_facts=len(facts),
        facts=facts,
        formatted_directive=directive,
    )
    return StandardResponse(success=True, message=f"Profil memori untuk {user_id} berhasil dimuat.", data=data)


@router.post("/profile/{user_id}", response_model=StandardResponse[UserFact])
async def add_user_fact(
    user_id: str,
    req: AddFactRequest,
    memory_service: UserProfileMemoryService = Depends(get_user_profile_memory_service),
    principal: Principal = Depends(get_principal),
):
    """Menambahkan fakta profil baru secara eksplisit."""
    owner = user_id if principal.is_admin else scope_key(principal.tenant_id, user_id)
    saved_fact = memory_service.add_fact(
        user_id=owner,
        fact=req.fact,
        category=req.category or "general",
    )
    return StandardResponse(success=True, message="Fakta profil berhasil disimpan.", data=saved_fact)


@router.delete("/profile/{user_id}/{fact_id}", response_model=StandardResponse[bool])
async def delete_user_fact(
    user_id: str,
    fact_id: str,
    memory_service: UserProfileMemoryService = Depends(get_user_profile_memory_service),
    principal: Principal = Depends(get_principal),
):
    """Menghapus fakta tertentu dari profil pengguna."""
    owner = user_id if principal.is_admin else scope_key(principal.tenant_id, user_id)
    deleted = memory_service.delete_fact(owner, fact_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Fakta {fact_id} tidak ditemukan.")
    return StandardResponse(success=True, message=f"Fakta {fact_id} berhasil dihapus.", data=True)


@router.delete("/profile/{user_id}", response_model=StandardResponse[bool])
async def clear_user_profile(
    user_id: str,
    memory_service: UserProfileMemoryService = Depends(get_user_profile_memory_service),
    principal: Principal = Depends(get_principal),
):
    """Menghapus seluruh profil pengguna (GDPR Right-to-be-Forgotten)."""
    owner = user_id if principal.is_admin else scope_key(principal.tenant_id, user_id)
    cleared = memory_service.clear_profile(owner)
    return StandardResponse(success=True, message=f"Seluruh memori pengguna {user_id} berhasil dihapus.", data=cleared)
