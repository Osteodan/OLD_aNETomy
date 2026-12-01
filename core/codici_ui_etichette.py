# -*- coding: utf-8 -*-
"""
Etichette compatte per voci Codici & VAS (expander Visualizza).

Priorità: **disturbo** (citazione S in IT se c'è) · **codice** · **VAS** · metadati voce.

Include anche le etichette del select «riga selezionata» (pannello intervento / WHO):
snippet utili 160–280 char a parola intera, senza prefissi SOAP che mangiano il budget.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Tuple

_PREFIX_EVIDENZA = re.compile(
    r"^(?:Da storia clinica \(SOAP S\):|Da interventi chirurgici \(SOAP S\):|"
    r"Da anamnesi patologica \(SOAP S\):|"
    r"Prima documentazione in seduta[^:]*:|Riporto deterministico da anamnesi remota:)\s*",
    re.I,
)
_HISTORY_OF = re.compile(r"^History of\s+", re.I)
_RX_LEAD_ANAGRAFICO = re.compile(
    r"(?i)^(?:il\s+paziente(?:,?\s+di\s+\d+\s+anni)?\s*[,:]?\s*)+"
    r"(?:riferisce|lamenta|presenta|descrive)\s+(?:una?\s+|di\s+)?"
)
_CODICE_VUOTO = frozenset({"", "N/D", "N/A", "—", "-"})
_FONTI_P2 = frozenset(
    {
        "prima_seduta_anamnesi",
        "baseline_master",
        "anamnesi_patologica_remota",
        "anamnesi_remota_intervento",
    }
)
_ORIGINI_P2 = frozenset(
    {
        "core_anamnesi_baseline",
        "core_anamnesi_primo_colloquio",
        "intervento_chirurgico_da_anamnesi",
    }
)

# Budget clinico nel select riga (oltre a ``#n`` + pallino).
MAX_LEN_MOTIVAZIONE_SELECT = 220
MIN_LEN_MOTIVAZIONE_SELECT = 160
MAX_LEN_MOTIVAZIONE_SELECT_HARD = 280


def _pulisci_testo_disturbo(testo: str) -> str:
    t = " ".join(str(testo or "").split())
    if not t:
        return ""
    t = _PREFIX_EVIDENZA.sub("", t).strip()
    t = _HISTORY_OF.sub("", t).strip()
    return t


def _tronca_motivazione_select(testo: str, max_len: int = MAX_LEN_MOTIVAZIONE_SELECT) -> str:
    """Tronca a confine di parola entro ``max_len`` (clamp 160–280)."""
    n = int(max_len or MAX_LEN_MOTIVAZIONE_SELECT)
    n = max(MIN_LEN_MOTIVAZIONE_SELECT, min(MAX_LEN_MOTIVAZIONE_SELECT_HARD, n))
    t = " ".join(str(testo or "").split()).strip()
    if not t:
        return ""
    try:
        from core.clinical_text_truncation import tronca_a_parola

        return tronca_a_parola(t, n, ellipsis=True)
    except Exception:
        if len(t) <= n:
            return t
        cut = t[: n - 1].rsplit(" ", 1)[0].strip(" -–—:;,.")
        return (cut or t[: n - 1]) + "…"


def _codice_sembra_p2_baseline(codice: dict) -> bool:
    """Heuristica leggera P2 (anamnesi) vs P1 — senza classifica completa."""
    if not isinstance(codice, dict):
        return False
    amb = str(codice.get("ambito_ui") or "").strip().lower()
    if amb in ("p2_baseline", "baseline_cronica"):
        return True
    if amb in ("p1_attuali", "motivo_seduta", "p3_valutazione_o", "valutazione_o"):
        return False
    fc = str(codice.get("fonte_codifica") or "").strip().lower()
    if fc in _FONTI_P2:
        return True
    orig = str(codice.get("origine_codifica") or "").strip().lower()
    if orig in _ORIGINI_P2:
        return True
    if str(codice.get("tipo") or "").strip().lower() == "pregresso":
        return True
    mot = str(codice.get("motivazione") or "").strip()
    if mot and _PREFIX_EVIDENZA.match(mot):
        return True
    return False


def _problemi_map_da_soap(soap: Any) -> Dict[Any, dict]:
    if not isinstance(soap, dict):
        return {}
    out: Dict[Any, dict] = {}
    for p in soap.get("problemi_clinici") or []:
        if not isinstance(p, dict):
            continue
        pn = p.get("problema_n")
        if pn is None:
            continue
        out[pn] = p
        try:
            out[int(pn)] = p
        except (TypeError, ValueError):
            pass
    return out


def _togli_lead_anagrafico(testo: str) -> str:
    t = str(testo or "").strip()
    if not t:
        return ""
    stripped = _RX_LEAD_ANAGRAFICO.sub("", t).strip(" ,;.")
    if len(stripped) < 12:
        return t
    if stripped[0].islower():
        stripped = stripped[0].upper() + stripped[1:]
    return stripped


def _testo_p1_per_select(codice: dict, soap: Any = None) -> str:
    """P1/attuali: preferisci snippet da descrizione_sintomi / citazioni S."""
    if soap is not None:
        try:
            from core.codici_coerenza_clinica import citazione_da_subjective_per_codice

            cit = citazione_da_subjective_per_codice(
                soap, codice, _problemi_map_da_soap(soap)
            )
            cit_p = _pulisci_testo_disturbo(cit)
            if len(cit_p) >= 8:
                return cit_p
        except Exception:
            pass
    for k in (
        "citazione_colloquio",
        "citazione_trascrizione",
        "evidenza_testuale",
        "localizzazione_distretto",
    ):
        t = _pulisci_testo_disturbo(str(codice.get(k) or ""))
        if len(t) >= 8:
            return t
    mot = _pulisci_testo_disturbo(str(codice.get("motivazione") or ""))
    mot = _togli_lead_anagrafico(mot)
    if len(mot) >= 6:
        return mot
    return motivo_consultazione_it(codice)


def _testo_p2_per_select(codice: dict, soap: Any = None) -> str:
    """P2: voce clinica + dettaglio utile (niente solo prefisso SOAP)."""
    label = ""
    detail = ""
    try:
        from core.storia_clinica_da_codici_apr import (
            _dettaglio_motivazione_utile,
            _voce_clinica_it,
        )

        label = str(_voce_clinica_it(codice) or "").strip()
        if label:
            detail = str(_dettaglio_motivazione_utile(codice, label) or "").strip()
    except Exception:
        label = ""
        detail = ""

    if label and detail:
        return f"{label} — {detail}"
    if label:
        mot = _pulisci_testo_disturbo(str(codice.get("motivazione") or ""))
        if (
            mot
            and len(mot) > len(label) + 8
            and mot.lower() not in label.lower()
            and label.lower() not in mot.lower()[: len(label) + 12]
        ):
            return f"{label} — {mot}"
        if mot and len(mot) >= len(label):
            # Motivazione già ricca (es. APR atomico) dopo strip prefisso
            if label.lower() in mot.lower():
                return mot
            return f"{label} — {mot}" if mot.lower() != label.lower() else label
        return label

    if soap is not None:
        try:
            from core.codici_coerenza_clinica import citazione_da_storia_per_codice

            cit = citazione_da_storia_per_codice(
                soap, codice, _problemi_map_da_soap(soap)
            )
            cit_p = _pulisci_testo_disturbo(cit)
            if len(cit_p) >= 8:
                return cit_p
        except Exception:
            pass

    mot = _pulisci_testo_disturbo(str(codice.get("motivazione") or ""))
    if len(mot) >= 6:
        return mot
    return motivo_consultazione_it(codice)


def motivazione_select_testo_pieno(
    codice: dict,
    *,
    soap: Any = None,
) -> str:
    """Testo clinico completo (senza ``#n``) per etichetta select / help."""
    if not isinstance(codice, dict):
        codice = {}
    if _codice_sembra_p2_baseline(codice):
        t = _testo_p2_per_select(codice, soap)
    else:
        t = _testo_p1_per_select(codice, soap)
    return " ".join(str(t or "").split()).strip()


def etichetta_motivazione_select_riga(
    codice: dict,
    *,
    idx: int,
    pallino: str = "•",
    soap: Any = None,
    max_len: int = MAX_LEN_MOTIVAZIONE_SELECT,
    fallback_codice: str = "",
) -> Tuple[str, str]:
    """
    Etichetta opzione selectbox Codici & VAS.

    Returns:
        (label_opzione, testo_pieno_per_help) —
        ``label`` = ``#n 🔴 <snippet 160–280 a parola>``;
        ``testo_pieno`` senza prefisso indice (per ``help`` / caption).
    """
    full = motivazione_select_testo_pieno(codice, soap=soap)
    if not full:
        full = str(fallback_codice or "").strip() or "senza codice"
    body = _tronca_motivazione_select(full, max_len=max_len)
    try:
        n = int(idx) + 1
    except (TypeError, ValueError):
        n = idx
    _p = (str(pallino or "").strip() or "•")[:2]
    return f"#{n} {_p} {body}", full


def motivo_consultazione_it(codice: dict, *, citazione_it: str = "") -> str:
    """Motivo/disturbo in italiano (S/O) — stessa priorità della colonna Motivazione in griglia."""
    if not isinstance(codice, dict):
        codice = {}
    candidati = (
        citazione_it,
        codice.get("motivazione"),
        codice.get("citazione_colloquio"),
        codice.get("citazione_trascrizione"),
        codice.get("evidenza_testuale"),
        codice.get("localizzazione_distretto"),
    )
    for raw in candidati:
        t = _pulisci_testo_disturbo(str(raw or ""))
        if len(t) >= 6:
            return t
    return ""


def disturbo_etichetta_voce(
    codice: dict,
    *,
    focus: str = "",
    citazione_it: str = "",
    max_len: int = 88,
) -> str:
    """Titolo clinico breve: preferisce evidenza da S (IT), poi condizione WHO/EN ripulita."""
    if not isinstance(codice, dict):
        codice = {}
    motivo = motivo_consultazione_it(codice, citazione_it=citazione_it)
    if motivo:
        if len(motivo) > max_len:
            return motivo[: max_len - 1] + "…"
        return motivo
    candidati = (
        focus,
        codice.get("condizione"),
        codice.get("descrizione_codice"),
        codice.get("descrizione"),
    )
    for raw in candidati:
        t = _pulisci_testo_disturbo(str(raw or ""))
        if len(t) < 6:
            continue
        if len(t) > max_len:
            return t[: max_len - 1] + "…"
        return t
    return "Disturbo non etichettato"


def codice_etichetta_voce(codice: dict, *, sportiva: bool = False) -> str:
    """Stem ICD/ICF/OSIICS per etichetta (``N/D`` se assente)."""
    if not isinstance(codice, dict):
        return "N/D"
    if sportiva:
        c = str(codice.get("codice_osics") or codice.get("codice") or "").strip()
        return c if c and c.upper() not in _CODICE_VUOTO else "N/D"
    icf = str(codice.get("codice_icf") or "").strip()
    if icf and icf.upper() not in _CODICE_VUOTO:
        stem = icf.upper().replace(" ", "")
        return f"ICF {stem[:12]}"
    icd = str(
        codice.get("codice_icd11") or codice.get("codice") or ""
    ).strip()
    if icd and icd.upper() not in _CODICE_VUOTO:
        return icd.upper().replace(" ", "")[:16]
    return "N/D"


def riassunto_expander_visualizza(
    *,
    codice: dict,
    focus: str,
    citazione_it: str,
    codice_display: str,
    vas: float,
    sched_lbl: str,
    row_icon: str,
    chip_line: str = "",
    trend_compact: str = "",
    sportiva: bool = False,
    max_len: int = 320,
) -> str:
    """
    Riga compatta expander: disturbo · codice · VAS · voce/problema · chip contesto.
    """
    disturbo = disturbo_etichetta_voce(codice, focus=focus, citazione_it=citazione_it)
    if not codice_display or str(codice_display).strip().upper() in _CODICE_VUOTO:
        code_lbl = codice_etichetta_voce(codice, sportiva=sportiva)
    else:
        code_lbl = str(codice_display).strip().upper().replace(" ", "")[:16]

    parts = [
        f"{row_icon} {disturbo}",
        f"Cod. {code_lbl}",
        f"VAS {float(vas):.1f}/10{trend_compact}",
        sched_lbl,
    ]
    if chip_line:
        parts.append(chip_line)
    lbl = " · ".join(p for p in parts if p)
    if len(lbl) > max_len:
        # Accorcia solo il disturbo, preservando codice e VAS in coda
        suffix = " · ".join(parts[1:])
        budget = max_len - len(suffix) - 3
        if budget > 24:
            parts[0] = f"{row_icon} {disturbo[: budget - len(row_icon) - 2].rstrip()}…"
            lbl = " · ".join(parts)
        else:
            lbl = lbl[: max_len - 1] + "…"
    return lbl
