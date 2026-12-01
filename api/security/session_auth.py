from __future__ import annotations

from typing import Optional

from fastapi import Header, HTTPException, status


async def require_session_token(
    authorization: Optional[str] = Header(None),
    x_anetomy_session_token: Optional[str] = Header(None, alias="X-Anetomy-Session-Token"),
) -> str:
    """
    Accetta:
    - ``X-Anetomy-Session-Token``: stesso token usato da Streamlit dopo il gate
    - ``Authorization: Bearer <token>``
    """
    if x_anetomy_session_token and x_anetomy_session_token.strip():
        return x_anetomy_session_token.strip()
    if authorization:
        parts = authorization.split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip()
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Autenticazione richiesta: inviare X-Anetomy-Session-Token o Authorization Bearer con il token di sessione.",
    )
