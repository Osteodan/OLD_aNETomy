"""
Servizio dominio entitlements — indipendente da Streamlit / FastAPI.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping, Optional

from core.product_entitlements import (
    can_access_entitlement_or_addon,
    entitlements_payload_for_user,
    resolve_effective_tier,
)


class EntitlementsService:
    """Risolve piano e capability per un utente autenticato."""

    def payload_for_user(
        self,
        *,
        user_id: Optional[int] = None,
        user_dict: Optional[Mapping[str, Any]] = None,
        licensed_addons: Optional[Iterable[str]] = None,
    ) -> Dict[str, Any]:
        return entitlements_payload_for_user(
            user_id=user_id,
            user_dict=user_dict,
            licensed_addons=licensed_addons,
        )

    def effective_tier(
        self,
        *,
        user_id: Optional[int] = None,
        user_dict: Optional[Mapping[str, Any]] = None,
    ) -> str:
        return resolve_effective_tier(user_id=user_id, user_dict=user_dict)

    def can(
        self,
        entitlement_key: str,
        *,
        user_id: Optional[int] = None,
        user_dict: Optional[Mapping[str, Any]] = None,
        licensed_addons: Optional[Iterable[str]] = None,
    ) -> bool:
        tier = self.effective_tier(user_id=user_id, user_dict=user_dict)
        addons = {str(a).strip() for a in (licensed_addons or []) if str(a).strip()}
        return can_access_entitlement_or_addon(tier, entitlement_key, addons)
