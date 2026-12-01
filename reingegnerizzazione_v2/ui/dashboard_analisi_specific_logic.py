from __future__ import annotations


def parse_analisi_id(raw_analisi_id):
    """Parse robusto dell'ID analisi; ritorna int o None (behavior-invariant)."""
    try:
        return int(raw_analisi_id) if raw_analisi_id is not None else None
    except (TypeError, ValueError):
        return None


def is_analisi_belongs_to_paziente(*, analisi: dict, paziente_id) -> bool:
    """Check sicurezza multi-paziente (string-compare come legacy)."""
    return str((analisi or {}).get("paziente_id", "")) == str(paziente_id or "")


def session_updates_clear_analisi_selezionata() -> dict:
    """Mutazioni session_state per tornare alla vista 'ultima analisi'."""
    return {"KEY_ANALISI_SELEZIONATA": None}

