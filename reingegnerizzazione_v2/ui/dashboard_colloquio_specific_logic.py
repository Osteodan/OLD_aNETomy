from __future__ import annotations

def pick_first_analisi_from_result(analisi_result):
    """Normalizza output di get_analisi_by_colloquio_id (list|dict|None) → dict|None."""
    if not analisi_result:
        return None
    if isinstance(analisi_result, list):
        return analisi_result[0] if analisi_result else None
    return analisi_result if isinstance(analisi_result, dict) else None


def is_colloquio_belongs_to_paziente(*, colloquio: dict | None, paziente_id) -> bool:
    if not colloquio:
        return True
    return str(colloquio.get("paziente_id") or "") == str(paziente_id or "")


def is_analisi_belongs_to_paziente(*, analisi: dict | None, paziente_id) -> bool:
    if not analisi:
        return True
    return str(analisi.get("paziente_id") or "") == str(paziente_id or "")


def ensure_analisi_fields_for_render(*, analisi: dict, paziente_id, colloquio_id) -> dict:
    """
    Assicura che `analisi` contenga i campi minimi per il rendering legacy.
    Ritorna una copia shallow modificabile.
    """
    out = dict(analisi or {})
    if "paziente_id" not in out:
        out["paziente_id"] = paziente_id
    if "colloquio_id" not in out:
        out["colloquio_id"] = colloquio_id
    return out


def normalize_analisi_soap_json_field(*, analisi: dict) -> dict:
    """Converte analisi['analisi_soap'] da JSON string a dict quando possibile (behavior-invariant)."""
    # Deprecated: usare `reingegnerizzazione_v2.ui.analisi_soap_field.normalize_analisi_soap_field`
    return dict(analisi or {})

