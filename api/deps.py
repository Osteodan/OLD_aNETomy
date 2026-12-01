from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Any, Dict

from fastapi import Depends, HTTPException, status

from api.security.session_auth import require_session_token
from core.auth import AuthManager
from core.config import Config
from core.database import DatabaseManager


@lru_cache(maxsize=1)
def _auth_manager() -> AuthManager:
    db = DatabaseManager(Config.DB_PATH)
    db.init_all_databases()
    return AuthManager(db)


async def get_current_user(
    session_token: Annotated[str, Depends(require_session_token)],
) -> Dict[str, Any]:
    auth = _auth_manager()
    user = auth.verify_session_for_http(session_token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sessione non valida o scaduta.",
        )
    access = (user.get("app_access") or "clinica").strip().lower()
    if access == "anagrafica":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="L'upload documenti clinici richiede accesso all'app Clinica.",
        )
    return user


async def get_current_user_any_app(
    session_token: Annotated[str, Depends(require_session_token)],
) -> Dict[str, Any]:
    """Utente autenticato (Clinica o Anagrafica) — per entitlements / profilo."""
    auth = _auth_manager()
    user = auth.verify_session_for_http(session_token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sessione non valida o scaduta.",
        )
    return user


def require_entitlement(entitlement_key: str):
    """Dependency factory: 403 se il piano utente non include la capability."""

    async def _check(
        current_user: Annotated[Dict[str, Any], Depends(get_current_user_any_app)],
    ) -> Dict[str, Any]:
        from application.entitlements import EntitlementsService

        svc = EntitlementsService()
        if not svc.can(
            entitlement_key,
            user_id=current_user.get("user_id"),
            user_dict=current_user,
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Funzione non inclusa nel piano corrente ({entitlement_key}).",
            )
        return current_user

    return _check
