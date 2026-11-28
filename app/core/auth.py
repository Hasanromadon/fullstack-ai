"""Autentikasi API key dan pengikatan tenant.

- `API_KEY` (lama): kunci admin; boleh memakai tenant mana pun.
- `API_KEYS` (JSON, kunci -> tenant_id): kunci terikat tenant; seluruh akses dipaksa ke tenant itu.
- Keduanya kosong: mode terbuka (pengembangan lokal), perilaku seperti sebelumnya.
"""

import hmac
import re
from dataclasses import dataclass
from typing import Optional

from app.core.config import settings

TENANT_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")


@dataclass(frozen=True)
class Principal:
    tenant_id: Optional[str]  # None = tidak terikat tenant
    is_admin: bool            # True = boleh memilih tenant bebas (kunci admin atau mode terbuka)
    authenticated: bool       # True = kunci valid dipakai


OPEN_PRINCIPAL = Principal(tenant_id=None, is_admin=True, authenticated=False)


def auth_enabled() -> bool:
    return bool(settings.API_KEY or settings.API_KEYS)


def resolve_key(api_key: Optional[str]) -> Optional[Principal]:
    """Principal untuk kunci yang valid, None bila kunci tidak dikenal. Perbandingan waktu-konstan."""
    if not api_key:
        return None
    if settings.API_KEY and hmac.compare_digest(api_key.encode(), settings.API_KEY.encode()):
        return Principal(tenant_id=None, is_admin=True, authenticated=True)
    match: Optional[str] = None
    for key, tenant in settings.API_KEYS.items():  # tanpa early-exit agar waktu tidak membocorkan posisi kunci
        if hmac.compare_digest(api_key.encode(), key.encode()):
            match = tenant
    if match is not None:
        return Principal(tenant_id=match, is_admin=False, authenticated=True)
    return None


def bind_tenant(principal: Principal, requested: Optional[str]) -> Optional[str]:
    """Tenant efektif. Kunci terikat tenant tidak boleh meminta tenant lain; admin/mode terbuka bebas memilih."""
    requested = (requested or "").strip() or None
    if principal.is_admin:
        return requested
    if requested and requested != principal.tenant_id:
        raise PermissionError("tenant_id tidak sesuai dengan tenant milik API key.")
    return principal.tenant_id
