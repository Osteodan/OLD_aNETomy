# -*- coding: utf-8 -*-
"""Cache process-wide della tabella master anatomia (≈2200 nodi).

Evita ``pd.read_csv`` ripetuti nella stessa analisi / processo
(GeminiService, TartModel, DS da note esame).
"""
from __future__ import annotations

import logging
import os
from typing import Any, Optional

logger = logging.getLogger(__name__)

_CACHE_DF: Any = None
_CACHE_PATH: Optional[str] = None
_CACHE_MISS_LOGGED = False


def _candidate_paths(base_dir: Optional[str] = None) -> list[str]:
    roots: list[str] = []
    if base_dir:
        roots.append(base_dir)
    here = os.path.dirname(os.path.abspath(__file__))
    project = os.path.dirname(here)
    roots.append(project)
    parent = os.path.dirname(project)
    if parent and parent not in roots:
        roots.append(parent)
    names = (
        "tabella_master_nodi_DEFINITIVA.csv",
        "tabella_master_nodi_DEFINITIVA_backup.csv",
    )
    out: list[str] = []
    for root in roots:
        for name in names:
            p = os.path.join(root, name)
            if p not in out:
                out.append(p)
    return out


def get_master_anatomia_df(*, base_dir: Optional[str] = None, force_reload: bool = False):
    """
    Ritorna DataFrame master anatomia (cache process-wide).

    ``force_reload=True`` ricarica dal disco (test / hot-reload CSV).
    """
    global _CACHE_DF, _CACHE_PATH, _CACHE_MISS_LOGGED
    if not force_reload and _CACHE_DF is not None:
        return _CACHE_DF
    try:
        import pandas as pd
    except Exception as e:
        logger.warning("pandas non disponibile per master anatomia: %s", e)
        return None

    master_path = None
    for path in _candidate_paths(base_dir):
        if os.path.isfile(path) and os.path.getsize(path) > 10:
            master_path = path
            break
    if not master_path:
        if not _CACHE_MISS_LOGGED:
            logger.warning(
                "Tabella master anatomia non trovata (cache miss permanente in-process)"
            )
            _CACHE_MISS_LOGGED = True
        _CACHE_DF = None
        _CACHE_PATH = None
        return None
    try:
        df = pd.read_csv(master_path, encoding="utf-8")
        if "Nome_Nodo" in df.columns and "Nome_Nodo_Normalizzato" not in df.columns:
            df["Nome_Nodo_Normalizzato"] = (
                df["Nome_Nodo"]
                .astype(str)
                .str.lower()
                .str.replace(r"[()]", "", regex=True)
                .str.strip()
            )
        _CACHE_DF = df
        _CACHE_PATH = master_path
        logger.info(
            "Tabella master anatomia caricata (cache process-wide) da %s: %s parti",
            master_path,
            len(df),
        )
        return _CACHE_DF
    except Exception as e:
        logger.error("Errore caricamento tabella master anatomia: %s", e)
        _CACHE_DF = None
        _CACHE_PATH = None
        return None


def master_anatomia_cache_path() -> Optional[str]:
    return _CACHE_PATH


def clear_master_anatomia_cache() -> None:
    """Solo test / hot-reload."""
    global _CACHE_DF, _CACHE_PATH, _CACHE_MISS_LOGGED
    _CACHE_DF = None
    _CACHE_PATH = None
    _CACHE_MISS_LOGGED = False
