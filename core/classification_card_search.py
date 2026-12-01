"""
Ricerca ICD-11 da scheda/UI combinando WHO API e tabelle locali (CSV MMS, SQLite opzionale).

Le entità restituite usano lo stesso formato “WHO-like” atteso da `risolvi_codice_da_entita_ricerca_who`.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, List, Optional, Tuple

from core.config import Config
from core.icd11_mms_local_lookup import get_icd11_mms_local_lookup
from services.who_service import WHOService


def icd11_mms_local_record_to_entity(rec: dict) -> dict[str, Any]:
    code = str(rec.get("codice") or "").strip()
    desc = str(rec.get("descrizione") or "").strip()
    return {
        "@id": "",
        "id": "",
        "theCode": code,
        "code": code,
        "title": desc,
        "_anetomy_fonte": "mms_locale",
    }


def search_icd11_mms_sqlite(query: str, limit: int = 40) -> List[dict[str, Any]]:
    path = Path(Config.ICD11_MMS_EN_SQLITE_PATH)
    if not path.is_file():
        return []
    q = (query or "").strip()
    if len(q) < 2:
        return []
    needle = f"%{q}%"
    try:
        conn = sqlite3.connect(str(path))
        try:
            cur = conn.execute(
                """
                SELECT code, title FROM icd11_mms_en
                WHERE lower(code) LIKE lower(?) OR lower(title) LIKE lower(?)
                LIMIT ?
                """,
                (needle, needle, limit),
            )
            out = []
            for r in cur.fetchall():
                code = str(r[0] or "").strip()
                if not code:
                    continue
                out.append(
                    {"codice": code, "descrizione": str(r[1] or "").strip()}
                )
            return out
        finally:
            conn.close()
    except Exception:
        return []


def query_semplice_codice_icf(query: str) -> bool:
    """True se la query è in forma codice ICF (es. b710, s7202)."""
    return WHOService._sembra_codice_icf_stile((query or "").strip())


def query_semplice_codice_clinico(query: str) -> bool:
    """True se la query è un codice MMS/ICF/ICD-11, non un termine clinico libero."""
    q = (query or "").strip()
    if not q:
        return False
    return (
        WHOService._sembra_codice_icf_stile(q)
        or WHOService._sembra_codice_mms_stile(q)
        or WHOService._sembra_codice_clinico_who(q)
    )


def gather_icd11_local_table_rows(query: str, limit_each: int = 40) -> List[dict[str, Any]]:
    rows: List[dict[str, Any]] = []
    seen: set[str] = set()

    def add_row(rec: dict) -> None:
        code = str(rec.get("codice") or "").strip()
        nk = WHOService._normalize_icd_token(code)
        key = nk or code.lower()
        if key in seen:
            return
        seen.add(key)
        rows.append(rec)

    look = get_icd11_mms_local_lookup()
    q = (query or "").strip()
    if (
        look.is_available()
        and q
        and query_semplice_codice_clinico(q)
        and not query_semplice_codice_icf(q)
    ):
        try:
            exact = look.get_exact(q)
        except Exception:
            exact = None
        if exact:
            add_row(exact)
    if look.is_available():
        for r in look.search(query, limit_each):
            add_row(r)
    for r in search_icd11_mms_sqlite(query, limit_each):
        add_row(r)
    return rows


def _pulisci_termine_who(raw: str) -> str:
    import re

    history_of = re.compile(r"^History of\s+", re.I)
    raw = re.sub(r"<[^>]+>", "", str(raw or "").strip())
    raw = history_of.sub("", raw).strip()
    return " ".join(raw.split())


_CAMPI_MOTIVAZIONE = (
    "motivazione",
    "citazione_colloquio",
    "citazione_trascrizione",
    "evidenza_testuale",
    "localizzazione_distretto",
)


def _testo_motivazione_codice(codice: Optional[dict]) -> str:
    """Stesso ordine della colonna Motivazione (IT) in griglia."""
    if not isinstance(codice, dict):
        return ""
    for k in _CAMPI_MOTIVAZIONE:
        v = str(codice.get(k) or "").strip()
        if v:
            return v
    return ""


def _condizione_motivazione_in_conflitto(codice: Optional[dict]) -> bool:
    """True se titolo/focus WHO e motivazione IT indicano distretti anatomici diversi."""
    if not isinstance(codice, dict):
        return False
    try:
        from core.codici_problema_n_geo import region_labels_da_testo
    except Exception:
        return False
    rc = region_labels_da_testo(
        " ".join(
            str(codice.get(k) or "")
            for k in ("condizione", "descrizione_codice", "descrizione", "diagnosis")
        )
    )
    rm = region_labels_da_testo(
        f"{_testo_motivazione_codice(codice)} {codice.get('localizzazione_distretto') or ''}"
    )
    if not rc or not rm:
        return False
    return not (rc & rm)


def _campi_termine_ricerca_who(codice: Optional[dict]) -> Tuple[str, ...]:
    """Ordine campi sorgente: in conflitto anatomico prevale la motivazione IT."""
    if not isinstance(codice, dict):
        return (
            "termine_who_operatore",
            "condizione",
            "condition",
            "descrizione_codice",
            "descrizione",
            "_motivazione",
        )
    two = str(codice.get("termine_who_operatore") or "").strip()
    # Termine operatore EN “puro”: usalo come focus; se IT (o etichetta ripopola),
    # includi anche condizione/condition EN del catalogo baseline.
    if two and not _sembra_italiano(two) and not _en_da_catalogo_it(two):
        return ("termine_who_operatore",)
    if _condizione_motivazione_in_conflitto(codice):
        return (
            "_motivazione",
            "localizzazione_distretto",
            "condizione",
            "condition",
            "descrizione_codice",
            "descrizione",
            "termine_who_operatore",
        )
    return (
        "condizione",
        "condition",
        "descrizione_codice",
        "descrizione",
        "termine_who_operatore",
        "_motivazione",
    )


def _valore_campo_ricerca_who(codice: dict, field: str) -> str:
    if field == "_motivazione":
        return _testo_motivazione_codice(codice)
    if field == "termine_who_operatore":
        return str(codice.get("termine_who_operatore") or "").strip()
    return str(codice.get(field) or "").strip()


def _contesto_ricerca_who(codice: dict) -> str:
    return " ".join(
        _valore_campo_ricerca_who(codice, f)
        for f in _campi_termine_ricerca_who(codice)
        if _valore_campo_ricerca_who(codice, f)
    )


def _sembra_italiano(testo: str) -> bool:
    import re

    if not testo:
        return False
    t = testo.lower()
    # Catalogo / prosa EN tipica: non classificare come IT (evita di scartare «… trauma …»)
    if re.search(
        r"(?i)\b(history of|fracture of|osteoarthritis|hypertension|diabetes mellitus|"
        r"arthroplasty|concussion|intracranial|hypercholesterola?emia|essential hypertension|"
        r"low back pain|cervical pain|cervical spine pain|pain in joint|nasal fracture|"
        r"voice disorder|phonation|headache|capsulitis)\b",
        t,
    ):
        return False
    try:
        from core.storia_clinica_da_codici_apr import _looks_english_clinical

        if _looks_english_clinical(testo):
            return False
    except Exception:
        pass
    if re.search(r"[àèéìòù]", testo, re.I):
        return True
    # Latinate IT labels often mistaken for EN (cervicalgia, cefalea, fonazione…)
    if re.search(
        r"(?i)\b(?:cervicalgia|lombalgia|dorsalgia|gonalgia|coxalgia|omalgia|"
        r"sciatalgia|cervicobrachialgia|cefalea|emicrania|fonazione|"
        r"mal\s+di\s+(?:testa|collo|schiena|denti)|"
        r"problema\s+di\s+voce|voce\s*/\s*fonazione|voce/fonazione)\b",
        t,
    ):
        return True
    if re.search(
        r"(?i)\b(?:problema|disturbo)\s+di\b",
        t,
    ):
        return True
    if re.search(
        r"(?i)\b(dolore|limitazione|lombare|cervic|ginocchio|anca|schien|"
        r"rigidit|mastic|trigemin|notturn|frattura|ipertension|artroplastic|"
        r"coxartrosi|osteoartrosi|diabete|ipercolesterol|ematoma|"
        r"intervento|chirurgia|terapia|antiaggregant|pregress|"
        r"formicol|parestes|fonazion|\bvoce\b|incidente|automobilistic|"
        r"vestibolar|vertigin|sballo|lavoro|stressante|peggiorament|"
        r"capacit[aà]|praticare|riferit)\b",
        t,
    ):
        return True
    markers = (
        " dolore",
        "/dolore",
        " della ",
        " del ",
        " dell'",
        " di ",
        " storia ",
        " lombare",
        " cervical",
        " ginocchio",
        " frattura",
        " in età",
        " paziente",
        " riferisce",
        " da storia",
        " intervento",
        " patologia",
        "limitazione",
        " rigidit",
        "ipertensione",
        "artroplastica",
        "coxartrosi",
        " mal di ",
        "fonazione",
        " incidente",
        " lavoro",
    )
    return any(m in t for m in markers)


def _en_da_catalogo_it(testo: str) -> str:
    """IT label P2 / WHO → EN condition catalogo (vuoto se assente)."""
    try:
        from core.storia_clinica_da_codici_apr import en_condition_da_termine_who_it

        return (en_condition_da_termine_who_it(testo) or "").strip()
    except Exception:
        return ""


def _en_da_baseline_rule(codice: dict) -> str:
    try:
        from core.storia_clinica_da_codici_apr import en_condition_da_baseline_rule_name

        return (en_condition_da_baseline_rule_name(str(codice.get("baseline_rule_name") or "")) or "").strip()
    except Exception:
        return ""


def _termine_en_da_lessico(codice: dict) -> str:
    """Traduce IT→EN per ricerca MMS/WHO (lessico locale in ``codici_selezione_da_soap``)."""
    try:
        from core.codici_selezione_da_soap import _termini_ricerca
    except Exception:
        return ""
    ctx = _contesto_ricerca_who(codice)
    for field in _campi_termine_ricerca_who(codice):
        raw = _valore_campo_ricerca_who(codice, field)
        if len(raw) < 3:
            continue
        mapped = _en_da_catalogo_it(raw)
        if mapped and not _sembra_italiano(mapped):
            return mapped[:120]
        for en in _termini_ricerca(raw, ctx or raw):
            if en and not _sembra_italiano(en):
                return en[:120]
    return ""


def _candidato_en_pulito(raw: str) -> str:
    """Normalizza un candidato: catalogo/lessico IT→EN, altrimenti testo se già EN."""
    cleaned = _pulisci_termine_who(raw)
    if len(cleaned) < 3:
        return ""
    mapped = _en_da_catalogo_it(cleaned)
    if mapped and not _sembra_italiano(mapped):
        return mapped[:120]
    # Lessico IT→EN prima di accettare come EN (evita cervicalgia/cefalea/voce IT→IT).
    try:
        from core.codici_selezione_da_soap import _termini_ricerca

        for en in _termini_ricerca(cleaned, cleaned):
            if (
                en
                and en.lower() != cleaned.lower()
                and not _sembra_italiano(en)
            ):
                return en[:120]
    except Exception:
        pass
    if not _sembra_italiano(cleaned):
        return cleaned[:120]
    return ""


def termine_ricerca_who_default(codice: Optional[dict]) -> str:
    """Termine suggerito per ricerca WHO (API e MMS: preferire focus in inglese)."""
    if not isinstance(codice, dict):
        return ""
    en_rule = _en_da_baseline_rule(codice)
    if en_rule and not _sembra_italiano(en_rule):
        return en_rule[:120]
    # Preferisci condizione/condition EN (catalogo) anche se termine_who è IT
    for field in (
        "condizione",
        "condition",
        "descrizione_codice",
        "descrizione",
        "termine_who_operatore",
        "_motivazione",
    ):
        raw = _valore_campo_ricerca_who(codice, field)
        if not raw:
            continue
        en = _candidato_en_pulito(raw)
        if en:
            return en
    candidati: list[str] = []
    for field in _campi_termine_ricerca_who(codice):
        raw = _valore_campo_ricerca_who(codice, field)
        if not raw:
            continue
        cleaned = _pulisci_termine_who(raw)
        if len(cleaned) >= 3:
            candidati.append(cleaned)
    if not candidati:
        return ""
    for c in candidati:
        mapped = _en_da_catalogo_it(c)
        if mapped:
            return mapped[:120]
        if not _sembra_italiano(c):
            return c[:120]
    return candidati[0][:120]


def termine_ricerca_who_auto(codice: Optional[dict]) -> str:
    """Termine EN per griglia / ricerca bulk: catalogo EN, IT→EN, lessico locale.

    Strato P3/ICF: titolo funzione ICF (mai frase sintomo ICD dello stesso tema).
    Strict OMS: preferisci query da testo originale / concetto normalizzato (no diagnosi inventata).
    """
    if not isinstance(codice, dict):
        return ""
    # Strict: query contestuale da originale (evita «Disorders of muscles» spurio).
    try:
        import re as _re_oms

        from core.codici_oms_associazione import (
            elemento_clinico_da_voce,
            oms_associazione_strict_enabled,
        )

        conflict_early = _condizione_motivazione_in_conflitto(codice)
        if oms_associazione_strict_enabled():
            el = elemento_clinico_da_voce(codice)
            q_oms = str(el.get("query_oms") or "").strip()
            sub = str(el.get("sottotipo") or "")
            # Per tensione/parestesia/intervento: usa sempre la query vincolata
            if sub in (
                "sensazione_tensione",
                "parestesia",
                "intervento_pregresso",
                "reperto_sensoriale",
            ):
                if q_oms:
                    return q_oms[:140]
            # Lemma clinico attestato (capsulite, lombalgia…) = query primaria griglia/OMS
            # In conflitto anatomico Mot↔condizione: escludi condizione (evita low back
            # da titolo mentre Mot dice cervicale).
            try:
                from core.codici_associazione_regole import query_oms_da_lemma_attestato

                lemma_fields = (
                    (
                        "testo_originale",
                        "motivazione",
                        "citazione_colloquio",
                        "localizzazione_distretto",
                    )
                    if conflict_early
                    else (
                        "testo_originale",
                        "condizione",
                        "motivazione",
                        "citazione_colloquio",
                        "localizzazione_distretto",
                    )
                )
                blob_lem = " ".join(str(codice.get(k) or "") for k in lemma_fields)
                q_lem = query_oms_da_lemma_attestato(
                    blob_lem,
                    sede=str(el.get("sede") or ""),
                    lateralita=str(el.get("lateralita") or ""),
                )
                if q_lem:
                    # Stem nudo (es. «fracture») non deve battere il termine catalogo
                    # più specifico («fracture of forearm») dalla condizione.
                    if not conflict_early:
                        for field in (
                            "condizione",
                            "condition",
                            "descrizione_codice",
                            "descrizione",
                        ):
                            richer = _candidato_en_pulito(
                                _valore_campo_ricerca_who(codice, field)
                            )
                            if (
                                richer
                                and not _sembra_italiano(richer)
                                and q_lem.lower() in richer.lower()
                                and len(richer) > len(q_lem) + 2
                            ):
                                return richer[:140]
                    return q_lem[:140]
            except Exception:
                pass
            # Se condizione è titolo patogenetico ma c'è originale → query da concetto
            cond = str(codice.get("condizione") or "")
            if q_oms and _re_oms.search(
                r"(?i)\bdisorders?\s+of\s+muscles?|myalgia|lesion\s+of\s+ulnar\s+nerve\b",
                cond,
            ):
                return q_oms[:140]
    except Exception:
        pass
    # P3 / ICF terapista: non mappare «Mobilità cervicale» → cervical spine pain (ICD).
    try:
        from core.codici_termine_who_strato import termine_who_icf_da_voce, voce_is_icf_p3

        if voce_is_icf_p3(codice):
            icf_term = termine_who_icf_da_voce(codice)
            if icf_term:
                return icf_term[:140]
    except Exception:
        pass
    # Conflitto anatomico condizione↔motivazione: non usare condizione EN fuorviante
    if _condizione_motivazione_in_conflitto(codice):
        en = _termine_en_da_lessico(codice)
        if en:
            return en
        q = termine_ricerca_who_default(codice)
        if q and not _sembra_italiano(q):
            return q
        mapped_q = _en_da_catalogo_it(q) if q else ""
        return (mapped_q or q or "")[:120] if (mapped_q or q) else ""
    # 1) Condition EN originale / descrizione catalogo (anche se termine_who è IT)
    for field in ("condizione", "condition", "descrizione_codice", "descrizione"):
        raw = _valore_campo_ricerca_who(codice, field)
        en = _candidato_en_pulito(raw)
        if en:
            return en
    # 2) baseline_rule_name → condition EN
    en_rule = _en_da_baseline_rule(codice)
    if en_rule and not _sembra_italiano(en_rule):
        return en_rule[:120]
    # 3) termine_who_operatore: EN as-is, IT via catalogo
    explicit = _pulisci_termine_who(str(codice.get("termine_who_operatore") or ""))
    if len(explicit) >= 3:
        mapped = _en_da_catalogo_it(explicit)
        if mapped and not _sembra_italiano(mapped):
            return mapped[:120]
        if not _sembra_italiano(explicit):
            return explicit[:120]
    # 4) Lessico IT→EN (motivazione / campi misti)
    en = _termine_en_da_lessico(codice)
    if en:
        return en
    q = termine_ricerca_who_default(codice)
    if q and not _sembra_italiano(q):
        return q
    mapped_q = _en_da_catalogo_it(q) if q else ""
    if mapped_q:
        return mapped_q[:120]
    return q


def prepara_query_who_in_session(session_state, q_key: str, codice: Optional[dict]) -> None:
    """Imposta ``q_key`` con il focus WHO in inglese se assente o solo in italiano."""
    default_q = termine_ricerca_who_auto(codice)
    if not default_q:
        session_state.setdefault(q_key, "")
        return
    cur_q = str(session_state.get(q_key) or "").strip()
    try:
        from core.codici_lock_operatore import voce_lock_operatore

        if voce_lock_operatore(codice):
            session_state[q_key] = default_q
            return
    except Exception:
        pass
    if not cur_q or (_sembra_italiano(cur_q) and not _sembra_italiano(default_q)):
        session_state[q_key] = default_q


def equivalenti_testo_clinico(a: str, b: str) -> bool:
    """Confronto normalizzato per focus/condizione (spazi, maiuscole)."""
    na = " ".join(str(a or "").split()).strip().lower()
    nb = " ".join(str(b or "").split()).strip().lower()
    return bool(na) and na == nb


def termine_who_da_applicazione_who(query_ricerca: str, titolo_who: str = "") -> str:
    """
    Termine WHO (EN) da persistere in griglia dopo **Applica codice WHO**.

    Preferisce sempre il **titolo ufficiale** dell'entità; se assente, la query
    solo se non è un codice clinico (BA00.Z non deve finire in «Termine WHO»).
    """
    import re

    tit = re.sub(r"<[^>]+>", "", str(titolo_who or ""))
    tit = " ".join(tit.split()).strip()
    if len(tit) >= 3:
        return tit[:140]
    q = " ".join(str(query_ricerca or "").split()).strip()
    if not q:
        return ""
    try:
        if WHOService._sembra_codice_clinico_who(q):
            return ""
    except Exception:
        if re.match(r"^[A-Za-z][A-Za-z0-9.]{1,14}$", q) and any(ch.isdigit() for ch in q):
            return ""
    return q[:140]


def condizione_da_ricerca_who(
    condizione_corrente: str,
    query_ricerca: str,
    titolo_who: str = "",
) -> Optional[str]:
    """
    Nuova condizione/focus quando l'operatore cerca o applica un concetto diverso.

    Priorità:
    - se la query è un **codice** (es. BA00.Z) → usa il **titolo WHO** (non il codice come focus);
    - altrimenti query diversa dal focus attuale → query;
    - altrimenti titolo WHO se utile.
    """
    import re

    q = " ".join(str(query_ricerca or "").split()).strip()
    cur = " ".join(str(condizione_corrente or "").split()).strip()
    tit = re.sub(r"<[^>]+>", "", str(titolo_who or ""))
    tit = " ".join(tit.split()).strip()

    q_is_code = False
    try:
        q_is_code = WHOService._sembra_codice_clinico_who(q)
    except Exception:
        q_is_code = bool(re.match(r"^[A-Za-z][A-Za-z0-9.]{1,14}$", q)) and any(
            ch.isdigit() for ch in q
        )

    # Ricerca per codice: il focus clinico è il titolo, non "BA00.Z"
    if q_is_code:
        if tit and not equivalenti_testo_clinico(tit, cur):
            return tit[:200]
        return None

    if q and not equivalenti_testo_clinico(q, cur):
        return q[:200]
    if tit and not equivalenti_testo_clinico(tit, cur):
        return tit[:200]
    return None


def merge_icd11_search_entities(
    who_entities: Optional[List[dict]],
    local_rows: Optional[List[dict]],
    who_svc: WHOService,
    *,
    limit_local: int = 40,
) -> List[dict]:
    out: List[dict] = []
    seen: set[str] = set()
    for e in who_entities or []:
        if not isinstance(e, dict):
            continue
        c = who_svc._estrai_codice_superficiale_entity(e)
        if c:
            seen.add(WHOService._normalize_icd_token(c))
        out.append(e)
    for rec in (local_rows or [])[:limit_local]:
        code = str(rec.get("codice") or "").strip()
        nk = WHOService._normalize_icd_token(code)
        if nk and nk in seen:
            continue
        if nk:
            seen.add(nk)
        out.append(icd11_mms_local_record_to_entity(rec))
    return out


def entity_search_fonte_breve(ent: dict) -> str:
    """Etichetta breve per elenco risultati (ricerca unificata ICD + ICF)."""
    if not isinstance(ent, dict):
        return "?"
    lin = str(ent.get("_anetomy_linearization") or "").strip().lower()
    if ent.get("_anetomy_fonte") == "mms_locale":
        return "ICD-11 · MMS locale"
    if lin == "icf":
        return "ICF · WHO API"
    if lin == "icd11":
        return "ICD-11 · WHO API"
    return "WHO API"


def search_icd11_unified(
    query: str,
    api_key: Optional[str],
    *,
    db_manager=None,
) -> Tuple[List[dict], List[str]]:
    """Ritorna (entità in formato WHO-like, messaggi di stato per l'UI)."""
    msgs: List[str] = []
    q = (query or "").strip()
    if not q:
        return [], []

    who_list: List[dict] = []
    if Config.WHO_CLIENT_ID and Config.WHO_CLIENT_SECRET:
        who = WHOService(db_manager=db_manager)
        if who.authenticate():
            ris = who.search_icd11(q, api_key)
            if ris and ris.get("destinationEntities"):
                who_list = list(ris["destinationEntities"])
                n = len(who_list)
                msgs.append(
                    f"WHO API: **{n}** risultat{'o' if n == 1 else 'i'}"
                )
            else:
                msgs.append("WHO API: nessun risultato")
        else:
            msgs.append("WHO API: autenticazione non riuscita")
    else:
        msgs.append("WHO API: credenziali non configurate")

    local_rows = gather_icd11_local_table_rows(q)
    if local_rows:
        msgs.append(
            f"Tabelle MMS locali (CSV / SQLite): **{len(local_rows)}** righe"
        )
    elif not who_list:
        msgs.append(
            "Tabelle MMS locali: nessun file indicizzato o nessun match "
            "(CSV `icd11_mms_en.csv` e/o SQLite `icd11_mms_en.sqlite`)"
        )

    who_svc = WHOService(db_manager=db_manager)
    merged = merge_icd11_search_entities(who_list, local_rows, who_svc)
    return merged, msgs


def search_icf_unified(
    query: str,
    api_key: Optional[str],
    *,
    db_manager=None,
) -> Tuple[List[dict], List[str]]:
    msgs: List[str] = []
    q = (query or "").strip()
    if not q:
        return [], []

    if not Config.WHO_CLIENT_ID or not Config.WHO_CLIENT_SECRET:
        msgs.append(
            "ICF: in questa app non è disponibile un indice locale — servono le credenziali WHO API."
        )
        return [], msgs

    who = WHOService(db_manager=db_manager)
    if not who.authenticate():
        msgs.append("ICF: autenticazione WHO non riuscita")
        return [], msgs

    ris = who.search_icf(q, api_key)
    if ris and ris.get("destinationEntities"):
        ents = list(ris["destinationEntities"])
        n = len(ents)
        msgs.append(f"WHO API (ICF): **{n}** risultat{'o' if n == 1 else 'i'}")
        return ents, msgs

    msgs.append("WHO API (ICF): nessun risultato")
    return [], msgs


def search_who_card_unified(
    query: str,
    api_key: Optional[str],
    *,
    db_manager=None,
) -> Tuple[List[dict], List[str]]:
    """
    Ricerca singola per scheda: **ICD-11** (WHO API + tabelle MMS locali) e **ICF** (WHO API).

    Ogni entità include ``_anetomy_linearization`` = ``\"icd11\"`` | ``\"icf\"``
    così l’UI può risolvere e applicare il codice con la linearizzazione corretta.
    """
    msgs_all: List[str] = []
    icd_ents, msgs_icd = search_icd11_unified(query, api_key, db_manager=db_manager)
    msgs_all.extend(msgs_icd)
    for e in icd_ents:
        if isinstance(e, dict):
            e.setdefault("_anetomy_linearization", "icd11")
    icf_ents, msgs_icf = search_icf_unified(query, api_key, db_manager=db_manager)
    msgs_all.extend(msgs_icf)
    for e in icf_ents:
        if isinstance(e, dict):
            e["_anetomy_linearization"] = "icf"
    merged: List[dict] = list(icd_ents) + list(icf_ents)
    return merged, msgs_all


def inferisce_asse_codice_ricerca(codice: str, asse: Optional[str] = None) -> str:
    """ICF vs ICD-11 vs OSICS per risultati ricerca griglia «Nuovo codice»."""
    if asse:
        a = str(asse).strip().upper()
        if a == "ICF":
            return "ICF"
        if a == "OSICS":
            return "OSICS"
        if a in ("ICD", "ICD-11"):
            return "ICD"
    c = (codice or "").strip()
    if WHOService._sembra_codice_icf_stile(c):
        return "ICF"
    return "ICD"


def _etichetta_asse_ricerca_griglia(codice: str, asse: Optional[str] = None) -> str:
    a = inferisce_asse_codice_ricerca(codice, asse)
    if a == "ICF":
        return "ICF"
    if a == "OSICS":
        return "OSICS"
    return "ICD-11"


def _fonte_breve_ricerca_griglia(fonte: str) -> str:
    f = (fonte or "").strip()
    fl = f.lower()
    if "locale" in fl or "mms locale" in fl:
        return "MMS locale"
    if "who" in fl:
        return "WHO"
    return f or "?"


def format_riga_risultato_ricerca_griglia(r: dict) -> str:
    """Selectbox griglia: ``ME84.2 — … [ICD-11 · WHO]`` vs ``b710 — … [ICF · WHO]``."""
    codice = str(r.get("codice") or "").strip()
    desc = str(r.get("descrizione") or "").strip()
    badge = _etichetta_asse_ricerca_griglia(codice, r.get("asse"))
    tail = _fonte_breve_ricerca_griglia(str(r.get("fonte") or ""))
    return f"{codice} — {desc} [{badge} · {tail}]"


def _dedupe_risultati_griglia(results: List[dict]) -> List[dict]:
    seen: set[str] = set()
    ded: List[dict] = []
    for r in results or []:
        if not isinstance(r, dict):
            continue
        k = (r.get("codice") or "").upper()
        if not k or k in seen:
            continue
        seen.add(k)
        ded.append(r)
    return ded


def _risultato_griglia_da_entity(
    e: dict,
    svc: WHOService,
    pulisci_titolo,
) -> Optional[dict[str, Any]]:
    if not isinstance(e, dict):
        return None
    is_icf = str(e.get("_anetomy_linearization") or "").lower() == "icf"
    if e.get("_anetomy_fonte") == "mms_locale":
        code = str(e.get("theCode") or e.get("code") or "").strip()
        if not code:
            return None
        return {
            "codice": code,
            "descrizione": pulisci_titolo(e.get("title")),
            "fonte": entity_search_fonte_breve(e),
            "asse": inferisce_asse_codice_ricerca(code),
        }
    code = ""
    try:
        # Preferisci campi search; deep-resolve solo se assenti (budget lato WHOService)
        code = svc._estrai_codice_superficiale_entity(e) or ""
        if not code:
            code = svc._risolvi_codice_who_per_entita(e, is_icf) or ""
    except Exception:
        code = ""
    if not code:
        code = str(e.get("theCode") or e.get("code") or "").strip()
    if not code:
        return None
    return {
        "codice": code,
        "descrizione": pulisci_titolo(e.get("title")),
        "fonte": entity_search_fonte_breve(e),
        "asse": inferisce_asse_codice_ricerca(code, "ICF" if is_icf else "ICD"),
    }


def cerca_codici_griglia_standard(
    term: str,
    api_key: Optional[str] = None,
    *,
    db_manager=None,
    limit: int = 20,
) -> List[dict[str, Any]]:
    """Ricerca unificata per griglia codici (modalità standard, non sportiva)."""
    from core.codici_selezione_da_soap import _pulisci_titolo_who

    term = (term or "").strip()
    if not term:
        return []
    out: List[dict[str, Any]] = []
    svc = WHOService(db_manager=db_manager)
    if query_semplice_codice_clinico(term):
        entities, _ = search_who_card_unified(term, api_key, db_manager=db_manager)
    else:
        entities, _ = search_icd11_unified(term, api_key, db_manager=db_manager)
    svc._begin_entity_resolve_budget()
    try:
        for e in (entities or [])[:limit]:
            row = _risultato_griglia_da_entity(e, svc, _pulisci_titolo_who)
            if row:
                out.append(row)
    finally:
        svc._end_entity_resolve_budget()
    return _dedupe_risultati_griglia(out)


def cerca_codici_griglia_sportiva(term: str, limit: int = 15) -> List[dict[str, Any]]:
    """Ricerca OSIICS locale per griglia codici (modalità sportiva)."""
    from core.osiics_local_lookup import get_osiics_local_lookup

    term = (term or "").strip()
    if not term:
        return []
    L = get_osiics_local_lookup()
    if not L or not L.is_available():
        return []
    out: List[dict[str, Any]] = []
    try:
        exact = L.get_exact(term)
    except Exception:
        exact = None
    if exact:
        out.append(
            {
                "codice": str(exact.get("codice") or "").strip(),
                "descrizione": str(exact.get("descrizione") or "").strip(),
                "fonte": "OSIICS locale",
                "asse": "OSICS",
            }
        )
    for h in L.search(term, limit=limit):
        out.append(
            {
                "codice": str(h.get("codice") or "").strip(),
                "descrizione": str(h.get("descrizione") or "").strip(),
                "fonte": "OSIICS locale",
                "asse": "OSICS",
            }
        )
    return _dedupe_risultati_griglia(out)
