# -*- coding: utf-8 -*-
"""
Regole deterministiche per la **distribuzione codici SOAP** in tre blocchi UI:

  **P1** — condizioni attuali (anamnesi soggettiva / motivo seduta) = solo voce paziente
  **P2** — baseline cronica e pregressi stabili
  **P3** — valutazione obiettivo (ICF da esame / disfunzioni somatiche)

Separazione P1↔O (corpus-general): reperti d'esame (palpazione, TART, Tc, sticky,
scaleni/tono, ROM d'esame) finiti in P1 → spostati a P3 o droppati da P1; non restano
come «Attuale» sintomo. Non riscrive O. Holdout utente = colloqui nuovi (no tuning su
grezzi di audit noti).

Il modulo è la **fonte unica** per:
    - catalogo regole (id → descrizione, test, prompt Gemini);
    - normalizzazione post-inferenza (persist, re-save, post-Gemini);
    - classificazione display (``codici_ambito_clinico`` importa gli helper condivisi).

Non sostituisce i prompt LLM: li **rafforza** con vincoli verificabili a runtime.
"""

from __future__ import annotations

import copy
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

from core.codici_pattern_clinici_catalog import (
    CLIN_PATTERN_CATALOG,
    codice_e_baseline_cronica_catalogo,
    codice_escluso_da_baseline,
    genera_cod_regole_da_catalogo,
    pattern_match_codice,
    pattern_per_pid,
    prompt_elenco_pattern_per_blocco,
)

# --- Catalogo regole COD (generato da PAT-* + regole meta) ---
CODICI_DISTRIBUZIONE_REGOLE: Dict[str, str] = genera_cod_regole_da_catalogo()

AMBITO_P1 = "p1_attuali"
AMBITO_P2 = "p2_baseline"
AMBITO_P3 = "p3_valutazione_o"

_FONTI_P1 = frozenset({"sintomi_anamnesi", "icf_paziente", "motivo_consulto", ""})
_FONTI_P2_EXTRA = frozenset({"baseline_master", "prima_seduta_anamnesi"})
_FONTI_P3 = frozenset({"icf_terapista", "funzionamento_o_a", "esame_obiettivo"})
_ORIGINI_P3 = frozenset({"accorpato_nodo_regione", "disfunzione_somatica", "ds_strutturata"})

_PIDS_TRANSITORIO = frozenset({"PAT-EX-PAR-01", "PAT-EX-EPIS-01"})
_PIDS_RISOLTO = frozenset({"PAT-EX-MIG-01", "PAT-EX-ACU-01"})

_FONTI_P1_S = frozenset({"sintomi_anamnesi", "icf_paziente", "motivo_consulto", ""})

_ETICHETTA_DISTRETTO_IT: Dict[str, str] = {
    "collo": "Collo",
    "lombare": "Lombare",
    "dorso": "Dorso",
    "torace": "Torace",
    "spalla": "Spalla",
    "gomito": "Gomito",
    "mano_polso": "Mano/polso",
    "anca": "Anca",
    "ginocchio": "Ginocchio",
    "caviglia": "Caviglia",
    "piede": "Piede",
    "tallone": "Tallone",
    "gluteo": "Gluteo",
    "clavicola": "Clavicola",
    "coscia": "Coscia",
    "atm_trigemino": "ATM",
    "masticazione": "Masticazione",
    "addome": "Addome",
}

_RX_APR_PASSATO = re.compile(
    r"(?i)(?:"
    r"\bpregress|"
    r"da\s+bambin\w*|"
    r"et[aà]\s+(?:pediatric\w*|minore|giovan\w*)|"
    r"giovane\s+et[aà]|"
    r"anni\s+fa|"
    r"due\s+anni\s+fa"
    r")"
)
_RX_APR_INCIDENTE = re.compile(
    r"(?i)\b("
    r"incidente\s+d['']?auto|"
    r"incidente\s+stradale|"
    r"incidente.{0,48}(?:anni\s+fa|due\s+anni|pregress)|"
    r"(?:anni\s+fa|due\s+anni).{0,48}incidente|"
    r"colpo\s+di\s+frusta|"
    r"in\s+occasione\s+di\s+incidente"
    r")\b"
)
_RX_APR_CHIRURGIA = re.compile(
    r"(?i)\b(intervent\w*|operat\w*|chirurg\w*|protesi|nervo\s+ulnare)\b"
)
_RX_APR_EVENTO = re.compile(
    r"(?i)\b(frattur\w*|distorsion\w*|trauma|contusion\w*|sbattut)\b"
)
_RX_SINTOMO_ATTUALE = re.compile(
    r"(?i)\b(dolore|fastidio|formicol|tension|rigidit|parestes|limitaz|"
    r"blocco|bloccante|viene\s+per|"
    r"lombalg\w*|cervicalg\w*|dorsalg\w*|gonalg\w*|coxalg\w*|"
    r"mal\s+di\s+schiena|cefale\w*)\b"
)


def _norm(s: Any) -> str:
    return str(s or "").strip().lower()


def blob_testo_clinico_codice(codice: dict) -> str:
    return " ".join(
        str(codice.get(k) or "")
        for k in (
            "condizione",
            "descrizione_codice",
            "descrizione",
            "motivazione",
            "citazione_colloquio",
            "diagnosis",
        )
    )


def _match_pattern_ids(codice: dict, pids: frozenset) -> bool:
    for pid in pids:
        p = pattern_per_pid(pid)
        if p and pattern_match_codice(codice, p):
            return True
    return False


def codice_descrive_sintomo_transitorio(codice: dict) -> bool:
    """COD-P1-02 / COD-P2-03 — parestesia, episodio, in decubito…"""
    if not isinstance(codice, dict):
        return False
    if codice_descrive_baseline_cronica(codice):
        return False
    return _match_pattern_ids(codice, _PIDS_TRANSITORIO) or codice_escluso_da_baseline(codice)


def codice_descrive_sintomo_risolto(codice: dict) -> bool:
    """COD-P1-03 — migliorato / non più presente."""
    if not isinstance(codice, dict):
        return False
    return _match_pattern_ids(codice, _PIDS_RISOLTO)


def problema_descrive_sintomo_transitorio(problema: dict) -> bool:
    if not isinstance(problema, dict):
        return False
    fake = {"condizione": str(problema.get("descrizione") or "")}
    return _match_pattern_ids(fake, _PIDS_TRANSITORIO) or codice_escluso_da_baseline(fake)


def codice_descrive_baseline_cronica(codice: dict) -> bool:
    """COD-P2-01 — catalogo PAT-P2-* (esclusi PAT-EX-*)."""
    return codice_e_baseline_cronica_catalogo(codice)


def codice_e_riga_p3(codice: dict) -> bool:
    """COD-P3-01 / COD-P3-02."""
    if not isinstance(codice, dict):
        return False
    fc = _norm(codice.get("fonte_codifica"))
    orig = _norm(codice.get("origine_codifica"))
    if fc in _FONTI_P3:
        return True
    if orig in _ORIGINI_P3:
        return True
    return False


def inferisci_blocco_target(codice: dict, problemi_by_n: Dict[Any, dict]) -> str:
    """
    Restituisce ``p1_attuali`` | ``p2_baseline`` | ``p3_valutazione_o``.
    Usa la stessa logica di ``classifica_ambito_codice_soap`` (UI).
    """
    from core.codici_ambito_clinico import (
        AMBITO_COSTANTE,
        AMBITO_DINAMICO,
        AMBITO_VALUTAZIONE_O,
        classifica_ambito_codice_soap,
    )

    amb = classifica_ambito_codice_soap(codice, problemi_by_n)
    if amb == AMBITO_VALUTAZIONE_O:
        return AMBITO_P3
    if amb == AMBITO_COSTANTE:
        return AMBITO_P2
    return AMBITO_P1


def _problemi_by_n(soap: dict) -> Dict[Any, dict]:
    ass = soap.get("assessment") if isinstance(soap.get("assessment"), dict) else {}
    pc = ass.get("problemi_clinici")
    if not isinstance(pc, list):
        return {}
    return {
        p.get("problema_n"): p
        for p in pc
        if isinstance(p, dict) and p.get("problema_n") is not None
    }


def _fonte_non_p3_per_blocco(blocco: str, codice: dict) -> str:
    """Fonte coerente con P1/P2 dopo uscita da strato esame/ICF."""
    fc = _norm(codice.get("fonte_codifica"))
    if fc and fc not in _FONTI_P3:
        return fc
    if blocco == AMBITO_P2:
        return "sintomi_anamnesi"
    if fc in ("operatore", "manuale_who"):
        return fc or "operatore"
    return "sintomi_anamnesi"


def _applica_campi_codice_per_blocco(codice: dict, blocco: str) -> None:
    """Scrive `tipo`, `tipo_problema_suggested`, `ambito_ui`, `sezione_ui` coerenti."""
    codice["sezione_ui"] = "codici_soap"
    codice["ambito_ui"] = blocco

    if blocco == AMBITO_P3:
        codice["tipo"] = "attuale"
        codice["tipo_problema_suggested"] = "attuale"
        fc = _norm(codice.get("fonte_codifica"))
        orig = _norm(codice.get("origine_codifica"))
        if orig in _ORIGINI_P3 and fc not in _FONTI_P3:
            codice["fonte_codifica"] = "icf_terapista"
        elif fc in ("sintomi_anamnesi", "icf_paziente") and orig in _ORIGINI_P3:
            codice["fonte_codifica"] = "icf_terapista"
        return

    if blocco == AMBITO_P2:
        codice["tipo"] = "pregresso"
        codice["tipo_problema_suggested"] = "pregresso"
        if _norm(codice.get("stato_clinico_voce")) == "risolto":
            codice.pop("stato_clinico_voce", None)
        fc = _norm(codice.get("fonte_codifica"))
        # Scelta P2 (anche operatore da Strato): non ricacciare in P3 per sola fonte ICF/esame.
        if fc in _FONTI_P3:
            codice["fonte_codifica"] = _fonte_non_p3_per_blocco(AMBITO_P2, codice)
        return

    # P1
    codice["tipo"] = "attuale"
    codice["tipo_problema_suggested"] = "attuale"
    if codice_descrive_sintomo_risolto(codice):
        codice["stato_clinico_voce"] = "risolto"
    fc = _norm(codice.get("fonte_codifica"))
    # Uscita da P3: rimappa fonte P3 così classifica/persist non re-forzano valutazione O.
    if fc in _FONTI_P3:
        codice["fonte_codifica"] = _fonte_non_p3_per_blocco(AMBITO_P1, codice)


def _blocco_da_ambito_ui_operatore(codice: dict) -> Optional[str]:
    """Se l'operatore ha fissato lo strato in griglia, restituisce il blocco target."""
    if not isinstance(codice, dict) or not codice.get("ambito_ui_operatore"):
        return None
    amb = _norm(codice.get("ambito_ui"))
    if amb in (AMBITO_P3, "valutazione_o"):
        return AMBITO_P3
    if amb in (AMBITO_P2, "baseline_cronica"):
        return AMBITO_P2
    if amb in (AMBITO_P1, "motivo_seduta"):
        return AMBITO_P1
    t = _norm(codice.get("tipo"))
    if t == "pregresso":
        return AMBITO_P2
    if t == "attuale":
        return AMBITO_P1
    return None


def _voce_lock_o_confermata(codice: dict) -> bool:
    if not isinstance(codice, dict):
        return True
    if codice.get("confermato_umano") or _norm(codice.get("stato_pipeline")) == "confermato_umano":
        return True
    try:
        from core.codici_lock_operatore import voce_lock_operatore

        if voce_lock_operatore(codice):
            return True
    except Exception:
        pass
    return False


def _voce_is_p3(codice: dict) -> bool:
    if codice_e_riga_p3(codice):
        return True
    try:
        from core.codici_termine_who_strato import voce_is_icf_p3

        return bool(voce_is_icf_p3(codice))
    except Exception:
        return False


def _blob_condizione(codice: dict) -> str:
    return " ".join(
        str(codice.get(k) or "")
        for k in ("condizione", "diagnosis", "descrizione_codice", "descrizione")
    )


def _blob_evidenza_distretto(codice: dict) -> str:
    return " ".join(
        str(codice.get(k) or "")
        for k in (
            "motivazione",
            "citazione_colloquio",
            "citazione_trascrizione",
            "evidenza_testuale",
            "localizzazione_distretto",
            "distretto",
            "etichetta",
            "etichetta_distretto",
        )
    )


def _labs_da_testo(text: str) -> Set[str]:
    try:
        from core.codici_problema_n_geo import region_labels_da_testo

        return set(region_labels_da_testo(text) or ())
    except Exception:
        return set()


def _allinea_campi_distretto_voce(codice: dict) -> bool:
    """Allinea etichetta/distretto a condizione solo se i campi si contraddicono."""
    if _voce_lock_o_confermata(codice) or _voce_is_p3(codice):
        return False
    rc = _labs_da_testo(_blob_condizione(codice))
    loc_blob = " ".join(
        str(codice.get(k) or "")
        for k in (
            "localizzazione_distretto",
            "distretto",
            "etichetta",
            "etichetta_distretto",
        )
    )
    loc_labs = _labs_da_testo(loc_blob)
    if len(rc) != 1 or not loc_labs:
        return False
    lab = next(iter(rc))
    if lab in loc_labs:
        return False
    etichetta = _ETICHETTA_DISTRETTO_IT.get(lab) or lab.replace("_", " ").title()
    changed = False
    loc = str(codice.get("localizzazione_distretto") or "").strip()
    if loc and lab not in _labs_da_testo(loc):
        codice["localizzazione_distretto"] = etichetta
        changed = True
    if _norm(codice.get("regione_anatomica")) and _norm(codice.get("regione_anatomica")) != lab:
        codice["regione_anatomica"] = lab
        changed = True
    for k in ("distretto", "etichetta_distretto", "etichetta"):
        raw = str(codice.get(k) or "").strip()
        if not raw:
            continue
        if _labs_da_testo(raw) and lab not in _labs_da_testo(raw):
            codice[k] = etichetta
            changed = True
    mot = str(codice.get("motivazione") or "").strip()
    mot_labs = _labs_da_testo(mot)
    if mot and mot_labs and lab not in mot_labs:
        cond = str(codice.get("condizione") or "").strip()
        if cond:
            codice["motivazione"] = cond
            changed = True
    return changed


def _blob_apr_voce(codice: dict) -> str:
    return " ".join(
        str(codice.get(k) or "")
        for k in (
            "condizione",
            "motivazione",
            "citazione_colloquio",
            "testo_originale",
            "descrizione_codice",
        )
    )


def _voce_apr_pregresso_in_p1(codice: dict) -> bool:
    """True se riga S/attuale descrive evento APR (trauma/chirurgia storica), non motivo odierno."""
    if not isinstance(codice, dict) or _voce_is_p3(codice):
        return False
    fc = _norm(codice.get("fonte_codifica"))
    if fc not in _FONTI_P1_S:
        return False
    tipo = _norm(codice.get("tipo"))
    amb = _norm(codice.get("ambito_ui"))
    if tipo not in ("attuale", "") and amb not in (AMBITO_P1, "motivo_seduta", ""):
        return False
    if tipo == "pregresso" or amb in (AMBITO_P2, "baseline_cronica"):
        return False
    blob = _blob_apr_voce(codice)
    if not _contenuto_apr_pregresso(blob):
        return False
    cond = _blob_condizione(codice)
    mot = " ".join(
        str(codice.get(k) or "")
        for k in ("motivazione", "citazione_colloquio", "citazione_trascrizione")
    )
    # Titolo APR + evidenza S attuale su altro distretto: mashup, non spostare (coerenza condizione).
    if _contenuto_apr_pregresso(cond) and mot.strip() and not _contenuto_apr_pregresso(mot):
        rc = _labs_da_testo(cond)
        rm = _labs_da_testo(mot)
        if rc and rm and not (rc & rm) and _RX_SINTOMO_ATTUALE.search(mot):
            return False
    # Titolo = sintomo attuale (lombalgia/dolore/…) senza evento APR nel titolo:
    # resta P1 anche se motivazione cita incidente/anni fa come onset (SOAP 464 / 188).
    if not _contenuto_apr_pregresso(cond) and _RX_SINTOMO_ATTUALE.search(cond):
        return False
    return True


def _contenuto_apr_pregresso(blob: str) -> bool:
    if not str(blob or "").strip():
        return False
    if _RX_APR_INCIDENTE.search(blob) or _RX_APR_CHIRURGIA.search(blob):
        return True
    if _RX_APR_EVENTO.search(blob) and _RX_APR_PASSATO.search(blob):
        return True
    return False


def _sposta_voce_a_p2(codice: dict) -> None:
    codice["tipo"] = "pregresso"
    codice["tipo_problema_suggested"] = "pregresso"
    codice["ambito_ui"] = AMBITO_P2
    codice["stato_temporale"] = str(codice.get("stato_temporale") or "stabile")
    if _norm(codice.get("stato_clinico_voce")) == "risolto":
        codice.pop("stato_clinico_voce", None)
    codice["coerenza_p1_p2_auto"] = "apr_spostato_p2"


def sposta_voce_reperto_o_a_p3(codice: dict) -> None:
    """Rialloca riga P1 spuria (reperto O) nello strato P3 — non lascia «Attuale» sintomo."""
    if not isinstance(codice, dict):
        return
    codice["tipo"] = "attuale"
    codice["tipo_problema_suggested"] = "attuale"
    codice["ambito_ui"] = AMBITO_P3
    codice["fonte_codifica"] = "icf_terapista"
    orig = _norm(codice.get("origine_codifica"))
    if orig not in _ORIGINI_P3 and orig not in (
        "componente_o",
        "esame_obiettivo_componente",
        "o_da_p1",
    ):
        codice["origine_codifica"] = "esame_obiettivo_componente"
    codice["coerenza_p1_p3_auto"] = "o_reperto_spostato_p3"
    codice.pop("ambito_ui_operatore", None)


def _kind_apr_filone(blob: str) -> str:
    t = _norm(blob)
    if re.search(r"(?i)\b(intervent\w*|operat\w*|chirurg\w*|protesi|ulnare)\b", t):
        return "intervento"
    if re.search(r"(?i)\bfrattur\w*\b", t):
        return "frattura"
    if re.search(r"(?i)\bdistorsion\w*\b", t):
        return "distorsione"
    if re.search(r"(?i)\b(incident\w*|frusta|whiplash)\b", t):
        return "incidente"
    if re.search(r"(?i)\b(trauma|contusion\w*|sbattut)\b", t):
        return "trauma"
    return "altro"


def _filone_apr_key(codice: dict) -> Tuple[frozenset, str]:
    blob = f"{_blob_condizione(codice)} {_blob_evidenza_distretto(codice)}"
    regs = frozenset(_labs_da_testo(blob))
    kind = _kind_apr_filone(blob)
    return (regs, kind)


def _filoni_apr_compatibili(a: Tuple[frozenset, str], b: Tuple[frozenset, str]) -> bool:
    regs_a, kind_a = a
    regs_b, kind_b = b
    if kind_a == "altro" or kind_b == "altro":
        return False
    famiglia = {
        "trauma": "trauma",
        "incidente": "trauma",
        "frattura": "trauma",
        "distorsione": "trauma",
        "intervento": "intervento",
    }
    if famiglia.get(kind_a) != famiglia.get(kind_b):
        return False
    if not regs_a and not regs_b:
        return famiglia.get(kind_a) == famiglia.get(kind_b)
    if not regs_a or not regs_b:
        return False
    return bool(regs_a & regs_b)


def _e_p2_baseline_voce(codice: dict) -> bool:
    if _voce_is_p3(codice):
        return False
    if _norm(codice.get("tipo")) == "pregresso":
        return True
    if _norm(codice.get("ambito_ui")) in (AMBITO_P2, "baseline_cronica"):
        return True
    return False


def allinea_coerenza_distribuzione_p1_p2(
    codici: Any, soap: Any = None
) -> List[dict]:
    """
    Post-AI deterministico (no LLM): allinea distretto P1 e sposta APR/trauma da P1 a P2.

    - ``localizzazione_distretto`` / etichetta / motivazione sullo stesso distretto.
    - Evento APR in riga ``sintomi_anamnesi``+``attuale`` → P2, o drop se duplicato P2.
    - P1 tossici: EMPTY / stub anatomico / mismatch sede↔WHO (se ``soap`` dato).
    - Reperti O in P1 (palpazione/TART/…) → drop (via ``ripara_o_drop_p1_tossici``;
      non P3: P3 = attività di vita, non esame).
    - Non tocca ICF P3 / lock operatore; non inventa ICD da O; non riscrive O.

    Holdout utente = colloqui nuovi (regole corpus-general, no grezzi di audit noti).
    """
    if not isinstance(codici, list):
        return []
    rows = [c for c in codici if isinstance(c, dict)]
    # Gate anti-mismatch + drop EMPTY/stub + separazione P1↔O prima dell'allineamento
    try:
        from core.codici_mapping_anatomia import ripara_o_drop_p1_tossici

        rows = [
            c
            for c in ripara_o_drop_p1_tossici(rows, soap)
            if isinstance(c, dict)
        ]
    except Exception:
        pass
    for c in rows:
        if _voce_is_p3(c) or _voce_lock_o_confermata(c):
            continue
        _allinea_campi_distretto_voce(c)
        # Anche mismatch residuo su motivazione/WHO dopo allinea campi
        try:
            from core.codici_mapping_anatomia import (
                is_sede_mismatch_voce,
                ripara_sede_mismatch_voce,
            )

            if is_sede_mismatch_voce(c):
                ripara_sede_mismatch_voce(c)
        except Exception:
            pass
        if _e_p2_baseline_voce(c) and _contenuto_apr_pregresso(_blob_apr_voce(c)):
            if not c.get("coerenza_p1_p2_auto"):
                c["coerenza_p1_p2_auto"] = "apr_p2_pin"

    p2_keys = [_filone_apr_key(c) for c in rows if _e_p2_baseline_voce(c)]
    kept: List[dict] = []
    for c in rows:
        if _voce_is_p3(c) or _voce_lock_o_confermata(c) or not _voce_apr_pregresso_in_p1(c):
            kept.append(c)
            continue
        key = _filone_apr_key(c)
        if any(_filoni_apr_compatibili(key, pk) for pk in p2_keys):
            continue
        _sposta_voce_a_p2(c)
        p2_keys.append(_filone_apr_key(c))
        kept.append(c)

    # Dedup residuo stesso filone APR: tieni P2, scarta P1.
    p2_final = [c for c in kept if _e_p2_baseline_voce(c)]
    out: List[dict] = []
    for c in kept:
        if _voce_is_p3(c) or _voce_lock_o_confermata(c):
            out.append(c)
            continue
        if _e_p2_baseline_voce(c):
            out.append(c)
            continue
        if not _voce_apr_pregresso_in_p1(c) and not (
            _norm(c.get("fonte_codifica")) in _FONTI_P1_S
            and _kind_apr_filone(_blob_apr_voce(c)) != "altro"
            and _RX_APR_PASSATO.search(_blob_apr_voce(c))
        ):
            out.append(c)
            continue
        key = _filone_apr_key(c)
        if any(_filoni_apr_compatibili(key, _filone_apr_key(p)) for p in p2_final):
            continue
        out.append(c)
    return out


def normalizza_riga_codice_distribuzione(
    codice: dict,
    problemi_by_n: Dict[Any, dict],
) -> dict:
    """Normalizza una singola riga secondo COD-P1/P2/P3."""
    if not isinstance(codice, dict):
        return codice
    c = codice
    blocco_op = _blocco_da_ambito_ui_operatore(c)
    if (
        not blocco_op
        and _norm(c.get("coerenza_p1_p2_auto")) in ("apr_spostato_p2", "apr_p2_pin")
        and not _voce_is_p3(c)
    ):
        blocco = AMBITO_P2
    else:
        blocco = blocco_op if blocco_op else inferisci_blocco_target(c, problemi_by_n)
    _applica_campi_codice_per_blocco(c, blocco)
    if blocco_op:
        c["ambito_ui_operatore"] = True
    return c


def allinea_problemi_clinici_a_distribuzione(
    soap: dict,
    codici: List[dict],
) -> dict:
    """
    COD-PC-01 — aggiorna ``problemi_clinici[].tipo`` e ``stato_evolutivo``
    in base ai codici normalizzati dello stesso ``problema_n``.
    """
    if not isinstance(soap, dict):
        return soap
    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        return soap
    pc = ass.get("problemi_clinici")
    if not isinstance(pc, list):
        return soap

    pb = _problemi_by_n(soap)
    by_pn: Dict[Any, List[dict]] = defaultdict(list)
    for c in codici:
        if not isinstance(c, dict):
            continue
        pn = c.get("problema_n")
        if pn is not None:
            by_pn[pn].append(c)

    for p in pc:
        if not isinstance(p, dict) or p.get("problema_n") is None:
            continue
        pn = p.get("problema_n")
        rows = by_pn.get(pn) or []
        if not rows:
            continue

        blocchi = {inferisci_blocco_target(c, pb) for c in rows}
        trans_prob = problema_descrive_sintomo_transitorio(p)
        trans_cod = any(codice_descrive_sintomo_transitorio(c) for c in rows)
        risolto_p1 = any(
            inferisci_blocco_target(c, pb) == AMBITO_P1
            and (
                _norm(c.get("stato_clinico_voce")) == "risolto"
                or codice_descrive_sintomo_risolto(c)
            )
            for c in rows
        )
        baseline = any(codice_descrive_baseline_cronica(c) for c in rows)

        if AMBITO_P3 in blocchi and blocchi == {AMBITO_P3}:
            if _norm(p.get("tipo")) not in ("attuale", "pregresso"):
                p["tipo"] = "attuale"
            continue

        if AMBITO_P2 in blocchi and AMBITO_P1 not in blocchi:
            p["tipo"] = "pregresso"
            if _norm(p.get("stato_evolutivo")) in ("", "iniziale", "in_valutazione_iniziale", "emerso_in_seduta"):
                p["stato_evolutivo"] = "stabile"
            continue

        if trans_prob or trans_cod or risolto_p1:
            p["tipo"] = "attuale"
            if risolto_p1:
                p["stato_evolutivo"] = "risolto"
            elif _norm(p.get("stato_evolutivo")) in ("", "stabile"):
                p["stato_evolutivo"] = "evoluto_stesso_filone"
            continue

        if AMBITO_P2 in blocchi and baseline:
            p["tipo"] = "pregresso"
            if _norm(p.get("stato_evolutivo")) in ("", "iniziale", "in_valutazione_iniziale", "emerso_in_seduta"):
                p["stato_evolutivo"] = "stabile"
            continue

        if AMBITO_P1 in blocchi and AMBITO_P2 not in blocchi:
            p["tipo"] = "attuale"

    ass["problemi_clinici"] = pc
    soap["assessment"] = ass
    return soap


def applica_regole_distribuzione_codici(
    soap: Any,
    codici: Any,
) -> Tuple[Any, List[dict]]:
    """
    Punto d'ingresso pipeline: normalizza **tutte** le righe e allinea i problemi.

    Ordine consigliato nel persist (``analisi._applica_master_e_cache_pre_serializza``):
      usare ``core.codici_pipeline.normalizza_codici_soap_sessione`` (mode persist/display).
    """
    if not isinstance(codici, list):
        return soap, []
    soap_d = copy.deepcopy(soap) if isinstance(soap, dict) else {}
    raw_rows: List[dict] = [copy.deepcopy(c) for c in codici if isinstance(c, dict)]
    raw_rows = allinea_coerenza_distribuzione_p1_p2(raw_rows, soap=soap_d)
    out: List[dict] = []
    pb = _problemi_by_n(soap_d) if soap_d else {}

    for c in raw_rows:
        normalizza_riga_codice_distribuzione(c, pb)
        out.append(c)

    if soap_d:
        soap_d = allinea_problemi_clinici_a_distribuzione(soap_d, out)
        pb = _problemi_by_n(soap_d)
        for c in out:
            normalizza_riga_codice_distribuzione(c, pb)

    return soap_d if isinstance(soap, dict) else soap, out


def prompt_testo_distribuzione_blocchi() -> str:
    """Testo per REGOLE CORE Gemini §2b-bis (generato dal catalogo COD-*)."""
    lines = [
        "**2b-bis) Tre blocchi UI — P1 / P2 / P3 (normalizzazione automatica aNETomy)**",
        "L'app partiziona `classificazione_icd` in **tre aree**; rispetta **sempre** queste regole "
        "già alla generazione JSON (il backend le riapplica se incoerenti):",
        "",
    ]
    for rid, desc in CODICI_DISTRIBUZIONE_REGOLE.items():
        lines.append(f"- **{rid}:** {desc}")
    lines.extend(
        [
            "",
            prompt_elenco_pattern_per_blocco(),
            "",
            "**Checklist obbligatoria prima di chiudere `classificazione_icd`:**",
            "1. Ogni riga ha `sezione_ui: codici_soap` e `fonte_codifica` coerente con S vs O (§2a).",
            "2. Nessun sintomo transitorio/risolto con `tipo: pregresso` (COD-P1-02, COD-P1-03).",
            "3. Nessuna baseline cronica in P1 senza evidenza pluriennale (COD-P2-01).",
            "4. Ogni distretto con DS in `disfunzioni_somatiche` (Tc≥1) ha copertura ICF in P3 "
            "(COD-P3-02; preferisci B710 accorpato).",
            "5. `problemi_clinici[].tipo` coerente con i codici dello stesso `problema_n` (COD-PC-01).",
        ]
    )
    return "\n".join(lines)
