"""Auth cookie per shell Smart (stesso token tabella sessioni)."""
from __future__ import annotations

from typing import Annotated, Any, Dict, Optional

from fastapi import Cookie, Depends, Request
from fastapi.responses import RedirectResponse

from api.deps import _auth_manager
from core.session_transfer import ANETOMY_SESSION_QUERY_PARAM

COOKIE_NAME = "anetomy_session_token"


def extract_token(
    request: Request,
    anetomy_session_token: Optional[str] = None,
) -> Optional[str]:
    """Estrae il token da argomento, cookie o query (sicuro anche fuori dal DI FastAPI)."""
    if isinstance(anetomy_session_token, str) and anetomy_session_token.strip():
        return anetomy_session_token.strip()
    cookie_val = request.cookies.get(COOKIE_NAME)
    if cookie_val and str(cookie_val).strip():
        return str(cookie_val).strip()
    q = request.query_params.get(ANETOMY_SESSION_QUERY_PARAM)
    if q and str(q).strip():
        return str(q).strip()
    return None


async def get_smart_user_optional(
    request: Request,
    anetomy_session_token: Optional[str] = Cookie(None, alias=COOKIE_NAME),
) -> Optional[Dict[str, Any]]:
    token = extract_token(
        request,
        anetomy_session_token if isinstance(anetomy_session_token, str) else None,
    )
    if not token:
        return None
    user = _auth_manager().verify_session_for_http(token)
    if not user:
        return None
    access = (user.get("app_access") or "clinica").strip().lower()
    if access == "anagrafica":
        return None
    return user


class SmartLoginRequired(Exception):
    """Sessione Smart assente/scaduta: gestita con redirect a /smart/login."""


async def require_smart_user(
    request: Request,
    anetomy_session_token: Optional[str] = Cookie(None, alias=COOKIE_NAME),
) -> Dict[str, Any]:
    """Dipendenza: utente Clinica; se assente → SmartLoginRequired (redirect)."""
    cookie = anetomy_session_token if isinstance(anetomy_session_token, str) else None
    user = await get_smart_user_optional(request, cookie)
    if user:
        return user
    token = extract_token(request, cookie)
    if token:
        user = _auth_manager().verify_session_for_http(token)
        if user and (user.get("app_access") or "clinica").strip().lower() != "anagrafica":
            return user
    # Non restituire RedirectResponse come valore di dipendenza (rompe le route → 500).
    raise SmartLoginRequired()


def login_redirect_response(token: str, path: str = "/smart/") -> RedirectResponse:
    resp = RedirectResponse(url=path, status_code=303)
    resp.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 12,
        path="/",
    )
    return resp


def logout_response() -> RedirectResponse:
    resp = RedirectResponse(url="/smart/login", status_code=303)
    resp.delete_cookie(COOKIE_NAME, path="/")
    return resp


# tip alias — sempre dict utente (redirect via SmartLoginRequired → /smart/login)
SmartUser = Annotated[Dict[str, Any], Depends(require_smart_user)]
