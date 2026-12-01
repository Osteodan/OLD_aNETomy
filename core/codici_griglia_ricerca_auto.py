# -*- coding: utf-8 -*-
"""Ricerca automatica codici per la griglia Codici & VAS (MMS locale → WHO API)."""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from core.codici_griglia_editor import (
    _codice_mancante,
    asse_codice,
    codice_str,
    is_confermato,
)


def _label_voce(c: dict) -> str:
    from core.classification_card_search import termine_ricerca_who_auto

    q = termine_ricerca_who_auto(c)
    code = codice_str(c)
    if code and code.upper() not in ("N/D", "ND", "—"):
        return f"{code} · {q[:48]}"
    return q[:72] or "(senza testo)"


def voce_candidata_ricerca_auto(c: dict, *, sportiva: bool = False) -> bool:
    """True se conviene tentare una risoluzione automatica del codice.

    Solo voci **senza codice** (N/D / vuoto): non riassegna ICF/ICD già presenti
    (anche se ``stato_pipeline`` è ancora in attesa di verifica).
    """
    if not isinstance(c, dict):
        return False
    # Continuità con codice già valorizzato: non ri-cercare WHO
    try:
        from core.codici_anchor_evolutivi import voce_consente_ricerca_who

        if not voce_consente_ricerca_who(c):
            return False
    except Exception:
        pass
    try:
        from core.codici_terapia_condizione import terapia_richiede_icd_autonomo

        if not terapia_richiede_icd_autonomo(c):
            return False
    except Exception:
        pass
    if is_confermato(c) and not _codice_mancante(c):
        return False
    # Ricerca auto = completa N/D; non sovrascrivere codici già assegnati (es. ICF P3).
    return _codice_mancante(c)


def _applica_risoluzione_icd(row: dict, resolved: dict, query: str) -> None:
    # Mai applicare risoluzione ICD a una voce ICF/P3 (omogeneizzerebbe Termine WHO).
    try:
        from core.codici_termine_who_strato import voce_is_icf_p3

        if voce_is_icf_p3(row) or asse_codice(row) == "ICF":
            return
    except Exception:
        if asse_codice(row) == "ICF":
            return
    code = str(resolved.get("codice") or "").strip()
    desc = str(resolved.get("descrizione_codice") or resolved.get("descrizione") or "").strip()
    if code:
        row["codice"] = code
        if asse_codice(row) == "ICF":
            row["codice_icf"] = code
        else:
            row["codice_icd11"] = code
    if desc:
        row["descrizione_codice"] = desc
        row["descrizione"] = desc
        # Termine WHO = titolo ufficiale; non sostituire il dato clinico originale.
        row["termine_who_operatore"] = desc[:140]
        try:
            from core.codici_oms_associazione import oms_associazione_strict_enabled

            if oms_associazione_strict_enabled():
                # Preserva condizione/concetto; il titolo OMS resta in descrizione_codice.
                pass
            else:
                from core.classification_card_search import _sembra_italiano

                if not _sembra_italiano(desc):
                    row["condizione"] = desc[:200]
        except Exception:
            try:
                from core.classification_card_search import _sembra_italiano

                if not _sembra_italiano(desc):
                    row["condizione"] = desc[:200]
            except Exception:
                pass
    elif query and not str(row.get("condizione") or "").strip():
        row["condizione"] = query[:200]
    fonte = str(resolved.get("fonte_codifica") or "")
    if fonte == "who_api":
        row["verificato_who"] = True
        row.pop("salta_verifica_who", None)
    elif fonte == "tabella_icd_locale":
        row["verificato_lookup_locale"] = True
        row["salta_verifica_who"] = True
    row.pop("confermato_umano", None)
    row["stato_pipeline"] = "da_verificare_operatore"


def _applica_entita_who(row: dict, entity: dict, *, is_icf: bool, query: str) -> bool:
    try:
        from services.who_service import WHOService

        who = WHOService()
        code = who.risolvi_codice_da_entita_ricerca_who(entity, is_icf) or ""
        tit = entity.get("title", "")
        if isinstance(tit, dict):
            tit = tit.get("@value", "")
        else:
            tit = str(tit or "")
        tit = re.sub(r"<[^>]+>", "", tit).strip()
        if not code:
            return False
        row["codice"] = code
        if is_icf:
            row["codice_icf"] = code
            row["tipo"] = "ICF"
            try:
                from core.codici_termine_who_strato import (
                    arricchisci_voce_icf_termine_who,
                    sembra_frase_sintomo_icd_en,
                )

                # Titolo entità ICF ufficiale; scarta query/titolo sintomo ICD spurio.
                if tit and not sembra_frase_sintomo_icd_en(tit):
                    row["descrizione_codice"] = tit
                    row["descrizione"] = tit
                    row["condizione"] = tit[:200]
                elif query and not sembra_frase_sintomo_icd_en(query):
                    row["condizione"] = query[:200]
                enriched = arricchisci_voce_icf_termine_who(row)
                row.update(enriched)
            except Exception:
                if tit:
                    row["descrizione_codice"] = tit
                    row["descrizione"] = tit
                    row["condizione"] = tit[:200]
                elif query:
                    row["condizione"] = query[:200]
        else:
            row["codice_icd11"] = code
            if tit:
                row["descrizione_codice"] = tit
                row["descrizione"] = tit
                row["termine_who_operatore"] = tit[:140]
                try:
                    from core.codici_oms_associazione import oms_associazione_strict_enabled

                    # Strict: non sovrascrivere il dato clinico con il titolo WHO.
                    if not oms_associazione_strict_enabled():
                        row["condizione"] = tit[:200]
                    elif not str(row.get("condizione") or "").strip():
                        row["condizione"] = tit[:200]
                except Exception:
                    row["condizione"] = tit[:200]
            elif query and not str(row.get("condizione") or "").strip():
                row["condizione"] = query[:200]
        if entity.get("browserUrl"):
            row["link_who"] = entity["browserUrl"]
        row["verificato_who"] = True
        row.pop("salta_verifica_who", None)
        row.pop("confermato_umano", None)
        row["stato_pipeline"] = "da_verificare_operatore"
        return True
    except Exception:
        return False


def applica_ricerca_automatica_griglia(
    codici: List[Any],
    *,
    sportiva: bool = False,
    usa_who: bool = True,
    api_key: Optional[str] = None,
    db_manager=None,
) -> Tuple[List[Any], List[str], int]:
    """
    Per ogni voce candidata: risolve codice (MMS/OSIICS locale, poi WHO).

    Ritorna ``(lista_aggiornata, messaggi, n_risolte)``.
    """
    from core.classification_card_search import search_who_card_unified, termine_ricerca_who_auto
    from core.codici_selezione_da_soap import risolvi_codice_icd, risolvi_codice_osics

    out: List[Any] = []
    messaggi: List[str] = []
    n_ok = 0

    for c in codici or []:
        if not isinstance(c, dict):
            out.append(c)
            continue
        row = copy.deepcopy(c)
        try:
            from core.codici_lock_operatore import voce_lock_operatore

            # Lock operatore: non riassegnare un codice già presente.
            # Se il codice manca (N/D), completa comunque — il lock da roundtrip
            # griglia (Termine WHO EN ≠ condizione) non deve bloccare Ricerca auto.
            if voce_lock_operatore(row) and not _codice_mancante(row):
                out.append(row)
                continue
        except Exception:
            pass
        if not voce_candidata_ricerca_auto(row, sportiva=sportiva):
            out.append(row)
            continue

        # Contesto P1/P2/P3 + testo originale (staging strict).
        elemento = None
        try:
            from core.codici_oms_associazione import (
                ESITO_CHIARIMENTO,
                ESITO_NESSUNA,
                ESITO_PROPOSTO,
                applica_esito_oms_a_voce,
                arricchisci_voce_contesto_oms,
                elemento_clinico_da_voce,
                oms_associazione_strict_enabled,
                seleziona_candidato_oms,
            )

            if oms_associazione_strict_enabled():
                row = arricchisci_voce_contesto_oms(row)
                elemento = elemento_clinico_da_voce(row)
                query = str(elemento.get("query_oms") or "").strip() or termine_ricerca_who_auto(row)
            else:
                query = termine_ricerca_who_auto(row)
        except Exception:
            query = termine_ricerca_who_auto(row)

        if not query:
            messaggi.append(f"⚠️ {_label_voce(row)}: nessun termine EN per la ricerca.")
            out.append(row)
            continue

        resolved = False
        if sportiva:
            hit = risolvi_codice_osics(
                query,
                contesto=query,
                tipo=str(row.get("tipo") or "attuale"),
                vas=row.get("vas_condizione"),
                problema_n=row.get("problema_n"),
            )
            if hit:
                code = str(hit.get("codice") or "").strip()
                if code:
                    row["codice"] = code
                    row["codice_osics"] = code
                    desc = str(hit.get("descrizione_codice") or "").strip()
                    if desc:
                        row["descrizione_codice"] = desc
                        row["descrizione"] = desc
                    if not str(row.get("condizione") or "").strip():
                        row["condizione"] = query[:200]
                    row["stato_pipeline"] = "da_verificare_operatore"
                    n_ok += 1
                    messaggi.append(f"✅ {_label_voce(c)} → OSIICS `{code}`")
                    resolved = True
        elif asse_codice(row) == "ICF" or (elemento and elemento.get("categoria") == "p3"):
            ents, _st = search_who_card_unified(query, api_key, db_manager=db_manager)
            icf_ents = [
                e
                for e in (ents or [])
                if isinstance(e, dict) and e.get("_anetomy_linearization") == "icf"
            ]
            if elemento is not None:
                try:
                    sel = seleziona_candidato_oms(
                        elemento, icf_ents, api_key=api_key
                    )
                    row = applica_esito_oms_a_voce(row, sel)
                    if sel.get("esito") == ESITO_PROPOSTO and _applica_entita_who(
                        row, sel["candidato"], is_icf=True, query=query
                    ):
                        n_ok += 1
                        messaggi.append(f"✅ {_label_voce(c)} → ICF `{codice_str(row)}` (da confermare)")
                        resolved = True
                    elif sel.get("esito") == ESITO_CHIARIMENTO:
                        messaggi.append(
                            f"❓ {_label_voce(c)}: chiarimento — {sel.get('motivo')}"
                        )
                        resolved = True  # gestito (dato conservato, no codice)
                    else:
                        messaggi.append(
                            f"— {_label_voce(c)}: nessuna ICF adeguata («{query[:48]}»)"
                        )
                        resolved = True
                except Exception:
                    icf_ent = icf_ents[0] if icf_ents else None
                    if icf_ent and _applica_entita_who(row, icf_ent, is_icf=True, query=query):
                        n_ok += 1
                        messaggi.append(f"✅ {_label_voce(c)} → ICF `{codice_str(row)}`")
                        resolved = True
            else:
                icf_ent = icf_ents[0] if icf_ents else None
                if icf_ent and _applica_entita_who(row, icf_ent, is_icf=True, query=query):
                    n_ok += 1
                    messaggi.append(f"✅ {_label_voce(c)} → ICF `{codice_str(row)}`")
                    resolved = True
        else:
            # Raccogli candidati locali (non first-hit cieco in strict mode).
            candidati_locali: List[dict] = []
            hit = None
            try:
                from core.icd11_mms_local_lookup import get_icd11_mms_local_lookup
                from core.codici_selezione_da_soap import _termini_ricerca, _RX_NON_NOSOLOGICO

                L = get_icd11_mms_local_lookup()
                if L.is_available():
                    for en in _termini_ricerca(query, query):
                        for h in L.search(en, limit=5):
                            if _RX_NON_NOSOLOGICO.search(str(h.get("descrizione") or "")):
                                continue
                            candidati_locali.append(
                                {
                                    "codice": h.get("codice"),
                                    "descrizione": h.get("descrizione"),
                                    "title": h.get("descrizione"),
                                    "_anetomy_fonte": "mms_locale",
                                }
                            )
                        if candidati_locali:
                            break
            except Exception:
                pass

            if elemento is not None:
                try:
                    # Se chiarimento già richiesto (es. tensione ambigua), non forzare ricerca.
                    sel_pre = seleziona_candidato_oms(
                        elemento,
                        candidati_locali,
                        api_key=api_key,
                        transcript_snippet=str(
                            elemento.get("testo_originale") or ""
                        )[:280],
                    )
                    if sel_pre.get("esito") == ESITO_CHIARIMENTO:
                        row = applica_esito_oms_a_voce(row, sel_pre)
                        messaggi.append(
                            f"❓ {_label_voce(c)}: chiarimento — {sel_pre.get('motivo')}"
                        )
                        resolved = True
                    elif sel_pre.get("esito") == ESITO_PROPOSTO and sel_pre.get("candidato"):
                        hit = risolvi_codice_icd(
                            query,
                            contesto=str(elemento.get("testo_originale") or query),
                            tipo=str(row.get("tipo") or "attuale"),
                            vas=row.get("vas_condizione"),
                            problema_n=row.get("problema_n"),
                            usa_who=False,
                            api_key=api_key,
                        )
                        # Preferisci il candidato validato
                        cand = sel_pre["candidato"]
                        if hit is None:
                            hit = {
                                "codice": cand.get("codice"),
                                "descrizione_codice": cand.get("descrizione")
                                or cand.get("title"),
                                "fonte_codifica": "tabella_icd_locale",
                            }
                        else:
                            hit["codice"] = cand.get("codice") or hit.get("codice")
                            hit["descrizione_codice"] = (
                                cand.get("descrizione")
                                or cand.get("title")
                                or hit.get("descrizione_codice")
                            )
                        _applica_risoluzione_icd(row, hit, query)
                        row = applica_esito_oms_a_voce(row, sel_pre)
                        n_ok += 1
                        messaggi.append(
                            f"✅ {_label_voce(c)} → `{codice_str(row)}` (proposto, da confermare)"
                        )
                        resolved = True
                    else:
                        # Nessun locale appropriato → opzionale WHO, poi validazione
                        who_cands: List[dict] = []
                        if usa_who:
                            ents, _st = search_who_card_unified(
                                query, api_key, db_manager=db_manager
                            )
                            who_cands = [
                                e
                                for e in (ents or [])
                                if isinstance(e, dict)
                                and e.get("_anetomy_linearization") != "icf"
                            ]
                        sel = seleziona_candidato_oms(
                            elemento,
                            who_cands or candidati_locali,
                            api_key=api_key,
                            transcript_snippet=str(
                                elemento.get("testo_originale") or ""
                            )[:280],
                        )
                        row = applica_esito_oms_a_voce(row, sel)
                        if sel.get("esito") == ESITO_PROPOSTO and sel.get("candidato"):
                            if _applica_entita_who(
                                row, sel["candidato"], is_icf=False, query=query
                            ):
                                n_ok += 1
                                messaggi.append(
                                    f"✅ {_label_voce(c)} → WHO `{codice_str(row)}` (da confermare)"
                                )
                                resolved = True
                        elif sel.get("esito") == ESITO_CHIARIMENTO:
                            messaggi.append(
                                f"❓ {_label_voce(c)}: chiarimento — {sel.get('motivo')}"
                            )
                            resolved = True
                        else:
                            messaggi.append(
                                f"— {_label_voce(c)}: nessuna corrispondenza adeguata "
                                f"(«{query[:48]}»)"
                            )
                            resolved = True
                except Exception:
                    elemento = None  # fallback legacy sotto

            if not resolved and elemento is None:
                hit = risolvi_codice_icd(
                    query,
                    contesto=query,
                    tipo=str(row.get("tipo") or "attuale"),
                    vas=row.get("vas_condizione"),
                    problema_n=row.get("problema_n"),
                    usa_who=usa_who,
                    api_key=api_key,
                )
                if hit and str(hit.get("codice") or "").strip():
                    _applica_risoluzione_icd(row, hit, query)
                    n_ok += 1
                    messaggi.append(f"✅ {_label_voce(c)} → `{codice_str(row)}`")
                    resolved = True
                elif usa_who:
                    ents, _st = search_who_card_unified(query, api_key, db_manager=db_manager)
                    icd_ent = next(
                        (
                            e
                            for e in (ents or [])
                            if isinstance(e, dict) and e.get("_anetomy_linearization") != "icf"
                        ),
                        None,
                    )
                    if icd_ent and _applica_entita_who(row, icd_ent, is_icf=False, query=query):
                        n_ok += 1
                        messaggi.append(f"✅ {_label_voce(c)} → WHO `{codice_str(row)}`")
                        resolved = True

        if not resolved:
            messaggi.append(f"— {_label_voce(c)}: nessun match per «{query[:60]}»")

        out.append(row)

    return out, messaggi, n_ok
