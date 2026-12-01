from __future__ import annotations


def _pick_first_if_list(x):
    if isinstance(x, list):
        return x[0] if x else None
    return x


def resolve_colloquio_id_for_analisi(*, paziente_id, analisi_id, colloquio_model, analisi_model):
    """
    Tenta di ricostruire `colloquio_id` dato un `analisi_id` quando il campo manca nell'analisi.

    Replica la logica legacy: iterare i colloqui del paziente e cercare il primo colloquio
    per cui `get_analisi_by_colloquio_id(colloquio_id)` ritorna quell'analisi.
    """

    if not colloquio_model or not analisi_model or not paziente_id or not analisi_id:
        return None

    try:
        colloqui = colloquio_model.get_colloqui_by_paziente(paziente_id)
    except Exception:
        return None

    if not colloqui:
        return None

    for coll in colloqui:
        try:
            coll_id = coll.get("id") if isinstance(coll, dict) else None
        except Exception:
            coll_id = None
        if not coll_id:
            continue
        try:
            analisi_coll = analisi_model.get_analisi_by_colloquio_id(coll_id)
        except Exception:
            continue
        analisi_coll = _pick_first_if_list(analisi_coll)
        if isinstance(analisi_coll, dict) and analisi_coll.get("id") == analisi_id:
            return coll_id

    return None

