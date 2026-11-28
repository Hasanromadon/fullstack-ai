"""Helper isolasi multi-tenant yang dipakai bersama oleh retrieval, memori, dan cache."""

from typing import Any, Dict, Mapping, Optional


def scope_key(tenant_id: Optional[str], value: Optional[str]) -> Optional[str]:
    """Namespace-kan identitas (session_id / user_id) per tenant; tanpa tenant, nilai dikembalikan apa adanya."""
    if value is None or not tenant_id:
        return value
    return f"{tenant_id}:{value}"


def retrieval_scope(state: Mapping[str, Any]) -> Dict[str, Any]:
    """Argumen scope retrieval (source, tenant_id, filters, profile_name) dari state pipeline.

    Dipakai oleh setiap jalur retrieval (awal, retry, sub-query, HyDE) agar filter tenant tidak pernah terlewat.
    """
    scope: Dict[str, Any] = {k: state[k] for k in ("source", "tenant_id", "filters") if state.get(k)}
    if state.get("industry_profile"):
        scope["profile_name"] = state["industry_profile"]
    return scope
