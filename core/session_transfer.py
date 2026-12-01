"""Handoff sessione DB → Streamlit tramite query param (stesso token della tabella `sessioni`)."""

from __future__ import annotations

from typing import Any, Mapping, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

# Nome parametro URL condiviso tra gate FastAPI e app Streamlit (evita collisione con ?token= portale paziente)
ANETOMY_SESSION_QUERY_PARAM = "anetomy_session_token"
# Deep-link paziente: Clinica (?paziente=) · Anagrafica (?codice=)
ANETOMY_PAZIENTE_QUERY_CLINICA = "paziente"
ANETOMY_PAZIENTE_QUERY_ANAGRAFICA = "codice"
# Deep-link pagina Clinica (es. profilo → Gestione Utenti / Il mio profilo)
ANETOMY_PAGINA_QUERY = "anetomy_pagina"


def query_param_first(query_params: Optional[Mapping[str, Any]], key: str) -> Optional[str]:
    """Restituisce la prima stringa per una chiave query (Streamlit può dare lista)."""
    if query_params is None or not hasattr(query_params, "get"):
        return None
    raw = query_params.get(key)
    if raw is None:
        return None
    if isinstance(raw, list):
        return (raw[0] or "").strip() if raw else None
    return str(raw).strip() or None


def append_query_params(url: str, **params: Optional[str]) -> str:
    """Aggiunge/aggiorna parametri query (valori vuoti ignorati)."""
    if not url:
        return url
    p = urlparse(url)
    q = dict(parse_qsl(p.query, keep_blank_values=True))
    for k, v in params.items():
        if v is None:
            continue
        s = str(v).strip()
        if not s:
            continue
        q[k] = s
    return urlunparse((p.scheme, p.netloc, p.path, p.params, urlencode(q), p.fragment))


def append_session_query_param(url: str, session_token: Optional[str]) -> str:
    """
    Aggiunge (o aggiorna) `anetomy_session_token` nella query string.
    Serve per aprire Clinica/Anagrafica in un'altra porta mantenendo la stessa sessione DB (tabella `sessioni`).
    """
    if not session_token or not str(session_token).strip():
        return url
    return append_query_params(url, **{ANETOMY_SESSION_QUERY_PARAM: str(session_token).strip()})


def build_streamlit_handoff_url(
    base_url: str,
    *,
    session_token: Optional[str],
    app: str,
    paziente_id: Optional[str] = None,
    pagina: Optional[str] = None,
) -> str:
    """
    URL Clinica/Anagrafica con sessione + paziente selezionato (se noto).
    ``app``: ``clinica`` | ``anagrafica``.
    ``pagina``: deep-link opzionale (es. ``profilo`` → Il mio profilo in Clinica).
    """
    url = (base_url or "").strip() or "/"
    url = append_session_query_param(url, session_token)
    pid = str(paziente_id or "").strip()
    app_l = (app or "").strip().lower()
    if pid:
        if app_l in ("clinica", "clinic"):
            url = append_query_params(url, **{ANETOMY_PAZIENTE_QUERY_CLINICA: pid})
        elif app_l in ("anagrafica", "anag"):
            url = append_query_params(url, **{ANETOMY_PAZIENTE_QUERY_ANAGRAFICA: pid})
    page = str(pagina or "").strip().lower()
    if page:
        url = append_query_params(url, **{ANETOMY_PAGINA_QUERY: page})
    return url
