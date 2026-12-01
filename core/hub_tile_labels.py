# -*- coding: utf-8 -*-
"""
Etichette personalizzabili delle mattonelle dell'hub clinico (Dashboard paziente).

Solo presentazione: i `blocco` interni restano ``generali`` / ``strumentali`` /
``clinici``, cambia unicamente il testo mostrato. Persistenza per utente in
``configurazione_sistema`` (stesso pattern di ``fase_2_globale``), con cache in
``st.session_state`` per evitare una query a ogni rerun.
"""

from __future__ import annotations

import json
from typing import Dict, Optional

BLOCCHI_HUB = ("generali", "strumentali", "clinici")

DEFAULT_HUB_TILE_LABELS: Dict[str, str] = {
    "generali": "Dati generali",
    "strumentali": "Dati strumentali",
    "clinici": "Dati clinici",
}

ICONE_HUB_TILE: Dict[str, str] = {
    "generali": "👤",
    "strumentali": "🔬",
    "clinici": "📊",
}

MAX_LEN_ETICHETTA = 32

_SESSION_CACHE_KEY = "_hub_tile_labels_cache"
_CHIAVE_CONFIG_PREFIX = "hub_tile_labels_u"


def _session():
    try:
        import streamlit as st

        return st.session_state
    except Exception:
        return None


def _user_id() -> Optional[int]:
    ss = _session()
    if ss is None:
        return None
    user = ss.get("user") or {}
    try:
        uid = user.get("id")
        return int(uid) if uid is not None else None
    except Exception:
        return None


def _chiave_config(user_id: int) -> str:
    return f"{_CHIAVE_CONFIG_PREFIX}{int(user_id)}"


def normalizza_etichetta(testo: str) -> str:
    """Ripulisce l'etichetta digitata: una riga, senza HTML, lunghezza limitata."""
    raw = str(testo or "")
    raw = raw.replace("<", " ").replace(">", " ")
    raw = " ".join(raw.split())
    return raw[:MAX_LEN_ETICHETTA].strip()


def _leggi_override_db(user_id: int) -> Dict[str, str]:
    try:
        from core.config import Config
        from core.database import DatabaseManager

        db = DatabaseManager(Config.DB_PATH)
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT valore FROM configurazione_sistema WHERE chiave = ?",
                (_chiave_config(user_id),),
            )
            row = cursor.fetchone()
        if not row:
            return {}
        blob = row["valore"] if hasattr(row, "keys") else row[0]
        dati = json.loads(blob or "{}")
    except Exception:
        return {}
    if not isinstance(dati, dict):
        return {}
    out: Dict[str, str] = {}
    for blocco in BLOCCHI_HUB:
        val = normalizza_etichetta(dati.get(blocco, ""))
        if val:
            out[blocco] = val
    return out


def _scrivi_override_db(user_id: int, override: Dict[str, str]) -> bool:
    try:
        from core.config import Config
        from core.database import DatabaseManager

        db = DatabaseManager(Config.DB_PATH)
        with db.get_connection() as conn:
            cursor = conn.cursor()
            if override:
                cursor.execute(
                    """
                    INSERT OR REPLACE INTO configurazione_sistema
                    (chiave, valore, descrizione, aggiornato_da, data_aggiornamento)
                    VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                    """,
                    (
                        _chiave_config(user_id),
                        json.dumps(override, ensure_ascii=False),
                        "Etichette personalizzate mattonelle hub clinico",
                        user_id,
                    ),
                )
            else:
                cursor.execute(
                    "DELETE FROM configurazione_sistema WHERE chiave = ?",
                    (_chiave_config(user_id),),
                )
            conn.commit()
        return True
    except Exception:
        return False


def _override_correnti() -> Dict[str, str]:
    """Override attivi: cache di sessione, altrimenti DB (una volta per sessione)."""
    ss = _session()
    if ss is None:
        return {}
    cache = ss.get(_SESSION_CACHE_KEY)
    if isinstance(cache, dict):
        return cache
    uid = _user_id()
    override = _leggi_override_db(uid) if uid is not None else {}
    ss[_SESSION_CACHE_KEY] = override
    return override


def get_hub_tile_labels() -> Dict[str, str]:
    """Etichette effettive per i tre blocchi hub (default + personalizzazioni)."""
    out = dict(DEFAULT_HUB_TILE_LABELS)
    out.update(_override_correnti())
    return out


def get_hub_tile_label(blocco: str) -> str:
    """Etichetta effettiva di un blocco (fallback: il nome del blocco stesso)."""
    return get_hub_tile_labels().get(blocco, str(blocco or ""))


def set_hub_tile_label(blocco: str, etichetta: str) -> bool:
    """
    Salva l'etichetta di un blocco. Testo vuoto (o uguale al default) rimuove
    la personalizzazione e ripristina l'etichetta originale.
    """
    if blocco not in BLOCCHI_HUB:
        return False
    ss = _session()
    if ss is None:
        return False
    nuova = normalizza_etichetta(etichetta)
    override = dict(_override_correnti())
    if not nuova or nuova == DEFAULT_HUB_TILE_LABELS.get(blocco):
        override.pop(blocco, None)
    else:
        override[blocco] = nuova
    ss[_SESSION_CACHE_KEY] = override
    uid = _user_id()
    if uid is None:
        return True  # solo sessione: nessun utente collegato
    return _scrivi_override_db(uid, override)
