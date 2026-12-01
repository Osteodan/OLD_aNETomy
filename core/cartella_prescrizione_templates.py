# -*- coding: utf-8 -*-
"""
Catalogo template cartella / scheda di prescrizione fisioterapica.

Ogni utente ha un template assegnato (default: scheda standard).
SportHealth → Cartella SHAPE (sintesi SportHealth × aNETomy × OFI, senza doppioni).
"""

from __future__ import annotations

import os
from typing import Any, Dict, Mapping, Optional, Tuple

TEMPLATE_STANDARD = "standard"
TEMPLATE_SPORTHEALTH = "sporthealth"

DEFAULT_TEMPLATE = TEMPLATE_STANDARD

TEMPLATE_ORDER: Tuple[str, ...] = (TEMPLATE_STANDARD, TEMPLATE_SPORTHEALTH)

TEMPLATE_META: Dict[str, Dict[str, str]] = {
    TEMPLATE_STANDARD: {
        "id": TEMPLATE_STANDARD,
        "nome": "Scheda di Prescrizione Fisioterapica",
        "sottotitolo": "Direttive di trattamento per colleghi della struttura",
        "filename_prefix": "Prescrizione",
        "label_ui": "Scheda standard",
    },
    TEMPLATE_SPORTHEALTH: {
        "id": TEMPLATE_SPORTHEALTH,
        "nome": "Cartella SHAPE",
        "sottotitolo": "SportHealth × aNETomy × OFI — Assessment · Plan · Evolution",
        "filename_prefix": "Cartella_SHAPE",
        "label_ui": "Cartella SHAPE (sintesi)",
    },
}

_ALIASES: Dict[str, str] = {
    "standard": TEMPLATE_STANDARD,
    "default": TEMPLATE_STANDARD,
    "scheda": TEMPLATE_STANDARD,
    "prescrizione": TEMPLATE_STANDARD,
    "prescrizione_standard": TEMPLATE_STANDARD,
    "sporthealth": TEMPLATE_SPORTHEALTH,
    "sport_health": TEMPLATE_SPORTHEALTH,
    "sport-health": TEMPLATE_SPORTHEALTH,
    "ofi": TEMPLATE_SPORTHEALTH,
    "cartella_ofi": TEMPLATE_SPORTHEALTH,
    "anetomy_sporthealth": TEMPLATE_SPORTHEALTH,
}


def normalize_cartella_template(raw: Any) -> str:
    if raw is None:
        return DEFAULT_TEMPLATE
    s = str(raw).strip().lower().replace(" ", "_")
    if not s:
        return DEFAULT_TEMPLATE
    return _ALIASES.get(s, s if s in TEMPLATE_META else DEFAULT_TEMPLATE)


def template_meta(template_id: Any) -> Dict[str, str]:
    tid = normalize_cartella_template(template_id)
    return dict(TEMPLATE_META.get(tid) or TEMPLATE_META[DEFAULT_TEMPLATE])


def is_sporthealth_template(template_id: Any) -> bool:
    return normalize_cartella_template(template_id) == TEMPLATE_SPORTHEALTH


def _env_override() -> Optional[str]:
    raw = (os.environ.get("ANETOMY_CARTELLA_TEMPLATE") or "").strip()
    if not raw:
        return None
    return normalize_cartella_template(raw)


def resolve_cartella_template(
    *,
    user_dict: Optional[Mapping[str, Any]] = None,
    user_id: Any = None,
    db_manager: Any = None,
) -> str:
    """
    Risoluzione template (primo match vince):
      1. ANETOMY_CARTELLA_TEMPLATE
      2. user_dict.cartella_prescrizione_template
      3. colonna DB utenti (se db_manager + user_id)
      4. default standard
    """
    env = _env_override()
    if env:
        return env

    if isinstance(user_dict, Mapping):
        raw = user_dict.get("cartella_prescrizione_template")
        if raw is not None and str(raw).strip():
            return normalize_cartella_template(raw)

    if db_manager is not None and user_id is not None:
        try:
            from core.auth import AuthManager

            raw = AuthManager(db_manager).get_user_cartella_prescrizione_template(user_id)
            if raw is not None and str(raw).strip():
                return normalize_cartella_template(raw)
        except Exception:
            pass

    return DEFAULT_TEMPLATE
