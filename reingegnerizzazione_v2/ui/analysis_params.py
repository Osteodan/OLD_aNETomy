from __future__ import annotations

from typing import Any, Optional

DEFAULT_TIPO_RILEVAZIONE = "PTF,Disfunzione_Somatica,Trigger_Point"

_FALLBACK_SOAP_MARKER = "Analisi non disponibile - verificare configurazione API"


def decidi_modalita_analisi_da_num_colloqui(num_colloqui: int) -> str:
    """Ritorna modalita analisi: intelligente al primo, evolutiva dai successivi."""
    return "intelligente" if num_colloqui <= 1 else "evolutiva"


def conta_colloqui_analizzati_precedenti(
    db: Any,
    paziente_id: str,
    colloquio_id: Optional[int] = None,
) -> int:
    """
    Conta colloqui del paziente con analisi salvata, escluso il colloquio corrente.
    Usato per scegliere intelligente vs evolutiva in rianalisi.
    """
    if not db or not paziente_id:
        return 0
    try:
        with db.get_connection() as conn:
            cursor = conn.cursor()
            if colloquio_id is not None:
                row = cursor.execute(
                    """
                    SELECT COUNT(DISTINCT c.id)
                    FROM colloqui c
                    INNER JOIN analisi a ON c.id = a.colloquio_id
                    WHERE c.paziente_id = ? AND c.id != ?
                    """,
                    (paziente_id, colloquio_id),
                ).fetchone()
            else:
                row = cursor.execute(
                    """
                    SELECT COUNT(DISTINCT c.id)
                    FROM colloqui c
                    INNER JOIN analisi a ON c.id = a.colloquio_id
                    WHERE c.paziente_id = ?
                    """,
                    (paziente_id,),
                ).fetchone()
            return int(row[0] or 0)
    except Exception:
        return 0


def decidi_modalita_analisi_per_paziente(
    db: Any,
    paziente_id: str,
    colloquio_id: Optional[int] = None,
    *,
    tipo_seduta_percorso: Any = None,
    profilo_percorso_json: Any = None,
) -> str:
    """
    Preferisce il profilo tipo seduta (router) sul fallthrough da conteggio.

    Tipi ≠ inquadramento → ``evolutiva``. Altrimenti: intelligente se non esistono
    altri colloqui analizzati (escluso quello corrente).
    """
    try:
        from core.analisi_tipo_seduta_router import resolve_analisi_route

        profilo = profilo_percorso_json
        if (
            profilo is None
            and tipo_seduta_percorso is None
            and db is not None
            and colloquio_id is not None
        ):
            try:
                with db.get_connection() as conn:
                    row = conn.cursor().execute(
                        "SELECT profilo_percorso_json FROM colloqui WHERE id = ?",
                        (colloquio_id,),
                    ).fetchone()
                if row:
                    profilo = row[0]
            except Exception:
                profilo = None
        route = resolve_analisi_route(
            tipo_seduta_percorso=tipo_seduta_percorso,
            profilo_percorso_json=profilo,
        )
        if route.force_modalita:
            return str(route.force_modalita)
    except Exception:
        pass
    try:
        from core.legacy_direct_soap import is_legacy_direct_soap_enabled, legacy_analisi_modalita

        if is_legacy_direct_soap_enabled():
            return legacy_analisi_modalita()
    except Exception:
        pass
    precedenti = conta_colloqui_analizzati_precedenti(db, paziente_id, colloquio_id)
    return "intelligente" if precedenti == 0 else "evolutiva"


def soap_e_fallback_ai(soap: Any) -> bool:
    """True se la SOAP è il placeholder di errore Gemini, non un'analisi reale."""
    if not isinstance(soap, dict):
        return False
    subjective = soap.get("subjective") or {}
    if not isinstance(subjective, dict):
        return False
    desc = (subjective.get("descrizione_sintomi") or "").strip()
    return desc == _FALLBACK_SOAP_MARKER


def normalizza_tipo_rilevazione_anatomica(
    tipo_rilevazione_anatomica,
    *,
    default_value: str = DEFAULT_TIPO_RILEVAZIONE,
) -> str:
    """
    Normalizza il tipo rilevazione in stringa CSV stabile.
    Supporta input string/list/None con fallback al default.
    """
    if isinstance(tipo_rilevazione_anatomica, list):
        return ",".join(tipo_rilevazione_anatomica) if tipo_rilevazione_anatomica else default_value
    if isinstance(tipo_rilevazione_anatomica, str):
        val = tipo_rilevazione_anatomica.strip()
        return val if val else default_value
    return default_value
