"""
API entitlements: piano prodotto e capability dell'utente autenticato.
"""
from __future__ import annotations

from typing import Annotated, Any, Dict

from fastapi import APIRouter, Depends

from api.deps import get_current_user_any_app
from application.entitlements import EntitlementsService

router = APIRouter()
_svc = EntitlementsService()


@router.get(
    "/me/entitlements",
    summary="Piano prodotto e entitlement dell'utente corrente",
    response_description="Tier effettivo, label commerciale e lista capability",
)
async def get_my_entitlements(
    current_user: Annotated[Dict[str, Any], Depends(get_current_user_any_app)],
) -> Dict[str, Any]:
    return _svc.payload_for_user(
        user_id=current_user.get("user_id"),
        user_dict=current_user,
    )
