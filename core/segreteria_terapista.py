"""
Regole per utenze «segreteria» (solo App Anagrafica): referente clinico = supervisore che ha creato il profilo.

La segreteria non deve comparire come ``terapista_referente_id`` sui pazienti; sul record resta il supervisore.
Retrocompatibilità: profili ancora salvati come ``operatore`` + ``app_access = anagrafica``.
"""
from __future__ import annotations

from typing import Any, Optional


def is_utente_segretaria_solo_anagrafica(ruolo: Any, app_access: Any) -> bool:
    r = str(ruolo or "").strip().lower()
    a = str(app_access or "clinica").strip().lower()
    return r == "segreteria" or (r == "operatore" and a == "anagrafica")


def id_supervisore_terapista_per_segretaria_conn(conn, user_id: Any) -> Optional[Any]:
    """
    Se ``user_id`` è segreteria (solo anagrafica), restituisce ``creato_da`` solo se punta a un supervisore.
    Altrimenti None.
    """
    if user_id is None:
        return None
    cur = conn.cursor()
    cur.execute(
        """
        SELECT ruolo, COALESCE(app_access, 'clinica'), creato_da
        FROM utenti WHERE id = ?
        """,
        (user_id,),
    )
    row = cur.fetchone()
    if not row:
        return None
    ruolo_raw, app_raw, creato_da = row[0], row[1], row[2]
    if not is_utente_segretaria_solo_anagrafica(ruolo_raw, app_raw):
        return None
    if creato_da is None:
        return None
    cur.execute(
        "SELECT LOWER(TRIM(COALESCE(ruolo, ''))) FROM utenti WHERE id = ?",
        (creato_da,),
    )
    r2 = cur.fetchone()
    if not r2 or r2[0] != "supervisore":
        return None
    return creato_da


def terapista_referente_id_effettivo_per_creatore_conn(conn, creatore_user_id: Any) -> Any:
    """
    ID da scrivere in ``pazienti.terapista_referente_id`` quando ``creatore_user_id`` crea il paziente.
    Per la segreteria: ID del supervisore creatore; altrimenti ``creatore_user_id``.
    """
    if creatore_user_id is None:
        return None
    sup = id_supervisore_terapista_per_segretaria_conn(conn, creatore_user_id)
    return sup if sup is not None else creatore_user_id
