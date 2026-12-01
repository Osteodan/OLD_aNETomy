# -*- coding: utf-8 -*-
"""Schema DB per persistenza stato pipeline."""

from __future__ import annotations

PIPELINE_STATUS_COLUMN = "pipeline_status_json"

_META_KEY = "__anetomy_pipeline_status__"


def extract_pipeline_status_from_soap(soap: dict) -> tuple[dict, dict | None]:
    """Rimuove metadati pipeline dalla SOAP prima del persist e ritorna lo status."""
    if not isinstance(soap, dict):
        return soap, None
    out = dict(soap)
    status = out.pop(_META_KEY, None)
    return out, status if isinstance(status, dict) else None


def embed_pipeline_status_in_soap(soap: dict, pipeline_status: dict) -> dict:
    if not isinstance(soap, dict) or not isinstance(pipeline_status, dict):
        return soap
    out = dict(soap)
    out[_META_KEY] = pipeline_status
    return out


def ensure_pipeline_status_column(conn) -> bool:
    """Aggiunge colonna ``pipeline_status_json`` su ``analisi`` se assente."""
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(analisi)")
    cols = {r[1] for r in cur.fetchall()}
    if PIPELINE_STATUS_COLUMN in cols:
        return False
    cur.execute(f"ALTER TABLE analisi ADD COLUMN {PIPELINE_STATUS_COLUMN} TEXT")
    return True
