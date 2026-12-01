"""
Regole di accesso ai codici P- nell'App Anagrafica.

Logica estratta in modulo dedicato così l'app non dipende da metodi opzionali su
``PazienteModel`` (evita ``AttributeError`` se ``models/pazienti.py`` non è allineato).
"""
from __future__ import annotations

from typing import Any, List


def norm_codice_paziente(x: Any) -> str:
    """
    Allinea il codice P- a quello in DB: spazi, BOM, maiuscole e trattini «tipografici»
    (copia da Word/PDF) → trattino ASCII come in ``GeneratoreCodiciPaziente``.
    """
    s = str(x or "").strip().strip("\ufeff").upper()
    for ch in ("\u2212", "\u2013", "\u2014", "\uff0d"):
        s = s.replace(ch, "-")
    return s


def _norm_codice_paziente(x: Any) -> str:
    return norm_codice_paziente(x)


def is_tipo_consulente_clinico(tipo_supervisore: Any) -> bool:
    """True se il profilo supervisore è «Consulente Clinico» (tollerante a maiuscole/spazi)."""
    return str(tipo_supervisore or "").strip().lower() == "consulente clinico"


def ruolo_puo_usare_app_anagrafica(ruolo: Any) -> bool:
    """
    L'amministratore di piattaforma non usa App Anagrafica (identità pazienti):
    opera da Gestione utenti in Clinica (utenti, documenti, dati anonimi).
    """
    return (str(ruolo or "").strip().lower()) != "admin"


def get_codici_per_app_anagrafica(
    paziente_model: Any, user_id, user_role=None, tipo_supervisore=None
) -> List[str]:
    """
    Codici P- consentiti nell'App Anagrafica.

    - Admin: solo referente / operatore autorizzato sul paziente.
    - Supervisore «Consulente Clinico»: stesso perimetro clinico degli altri ruoli (``get_pazienti_accessibili_ids``);
      in precedenza si usava solo l'anagrafica e il supervisore vedeva **meno** codici della segreteria di studio.
    - Altri ruoli: stesso perimetro dell'App Clinica.
    """
    if user_id is None:
        return []
    role = (user_role or "").strip().lower()
    tipo = tipo_supervisore
    if tipo is not None:
        tipo = str(tipo).strip() or None
        if not tipo:
            tipo = None

    if role == "admin":
        return paziente_model.get_pazienti_ids_solo_referente_autorizzato(user_id)

    return paziente_model.get_pazienti_accessibili_ids(user_id, role, tipo)


def ha_accesso_app_anagrafica_per_codice(
    paziente_model: Any, user_id, user_role, tipo_supervisore, codice_paziente
) -> bool:
    """
    True se l'utente può aprire o creare l'anagrafica per ``codice_paziente``.

    Si usa ``verifica_accesso_paziente`` (allineato all'App Clinica), inclusi **Consulente Clinico** e codici **solo in Clinica**
    (senza riga in ``pazienti_anagrafica``) non vengono negati all'apertura con ``?codice=``.
    L'admin resta allineato alla Clinica tramite la stessa verifica.
    """
    c = _norm_codice_paziente(codice_paziente)
    if not c or user_id is None:
        return False
    role = (user_role or "").strip().lower()
    tipo = tipo_supervisore
    if tipo is not None:
        tipo = str(tipo).strip() or None
        if not tipo:
            tipo = None

    if role == "admin":
        # Allineato all'App Clinica: ``verifica_accesso_paziente`` consente agli admin
        # ogni paziente esistente (l'elenco Anagrafica resta ristretto via ``get_codici_per_app_anagrafica``).
        return bool(
            paziente_model.verifica_accesso_paziente(c, user_id, user_role, tipo_supervisore)
        )

    return bool(
        paziente_model.verifica_accesso_paziente(c, user_id, user_role, tipo_supervisore)
    )
