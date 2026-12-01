from __future__ import annotations

from datetime import datetime


def trova_colloquio_recente_duplicato(
    *,
    colloqui_recenti: list[dict],
    testo_colloquio: str,
    max_items: int = 5,
    testo_prefix_len: int = 100,
    finestra_secondi: int = 120,
):
    """
    Restituisce il colloquio recente duplicato se trovato, altrimenti None.
    Criterio: stesso prefisso testo + creazione entro finestra_secondi.
    """
    if not colloqui_recenti:
        return None

    testo_clean = (testo_colloquio or "").strip()[:testo_prefix_len]
    if not testo_clean:
        return None

    from core.date_utils import DateUtils

    for coll in colloqui_recenti[:max_items]:
        coll_testo = (coll.get("testo_colloquio") or "")[:testo_prefix_len]
        if coll_testo != testo_clean:
            continue
        try:
            data_creazione = coll.get("data_creazione") or coll.get("data_colloquio")
            if not data_creazione:
                continue
            data_obj = DateUtils.parse_date(data_creazione) if isinstance(data_creazione, str) else data_creazione
            if data_obj and (datetime.now() - data_obj).total_seconds() < finestra_secondi:
                return coll
        except Exception:
            continue
    return None
