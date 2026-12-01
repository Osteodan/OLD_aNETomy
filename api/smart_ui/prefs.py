# -*- coding: utf-8 -*-
"""Preferenze utente Smart (cookie browser — niente menu nascosto)."""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import Request, Response

COOKIE_ENTRY = "anetomy_entry_pref"
ENTRY_CHOICES = ("smart", "anagrafica", "clinica", "ask")

ENTRY_LABELS: Dict[str, str] = {
    "smart": "App Smart",
    "anagrafica": "App Anagrafica",
    "clinica": "App Clinica",
    "ask": "Chiedi al login",
}

ENTRY_HELP: Dict[str, str] = {
    "smart": "Dopo l’accesso apri subito il percorso essenziale su tablet e telefono.",
    "anagrafica": "Dopo l’accesso apri l’App Anagrafica.",
    "clinica": "Dopo l’accesso apri l’App Clinica completa.",
    "ask": "Al login scegli ogni volta dove entrare.",
}


def normalize_entry_pref(raw: Optional[str]) -> str:
    v = (raw or "").strip().lower()
    return v if v in ENTRY_CHOICES else "ask"


def get_entry_pref(request: Request) -> str:
    return normalize_entry_pref(request.cookies.get(COOKIE_ENTRY))


def set_entry_pref_cookie(response: Response, value: str) -> None:
    pref = normalize_entry_pref(value)
    response.set_cookie(
        key=COOKIE_ENTRY,
        value=pref,
        max_age=60 * 60 * 24 * 400,
        httponly=False,
        samesite="lax",
        path="/",
    )


def entry_pref_context(request: Request) -> Dict[str, Any]:
    current = get_entry_pref(request)
    return {
        "entry_pref": current,
        "entry_pref_label": ENTRY_LABELS.get(current, ENTRY_LABELS["ask"]),
        "entry_choices": [
            {"id": k, "label": ENTRY_LABELS[k], "help": ENTRY_HELP[k], "selected": k == current}
            for k in ENTRY_CHOICES
        ],
    }
