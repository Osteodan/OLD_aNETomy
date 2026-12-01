# -*- coding: utf-8 -*-
"""Logica **pura** (no Streamlit) per la griglia editabile dei codici clinici.

Obiettivo UX: il terapista vede tutti i codici in un'unica tabella click-to-select,
con i casi **da verificare** in cima; modifica Codice/Motivazione/VAS/WHO nel
pannello riga e salva una volta sola.

Qui stanno solo le trasformazioni dati (triage, righe-griglia, applica-modifiche,
conferma): la UI (``ui/dashboard.py``) le usa con ``st.dataframe`` (focus) + form
pannello e poi persiste con ``_persist_codici_icd_con_soap``. Niente I/O, così è
testabile.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

# Stati di triage (ordine = priorità di attenzione, 0 = più urgente).
STATO_DA_VERIFICARE = "da_verificare"
STATO_AUTO = "auto"
STATO_CONFERMATO = "confermato"

_ORDINE_TRIAGE = {STATO_DA_VERIFICARE: 0, STATO_AUTO: 1, STATO_CONFERMATO: 2}

_ETICHETTE = {
    STATO_DA_VERIFICARE: "🔴 Da verificare",
    STATO_AUTO: "🤖 Automatico",
    STATO_CONFERMATO: "✅ Confermato",
}

_CODICI_VUOTI = {"", "N/D", "ND", "—", "-", "NONE", "NAN"}

# Colonne editabili esposte nella griglia (in quest'ordine, oltre a Stato/Asse).
COL_CODICE = "Codice"
COL_DESCRIZIONE = "Descrizione"
COL_MOTIVAZIONE = "Motivazione (IT)"
COL_TIPO = "Tipo"
COL_VAS = "VAS"
COL_CONFERMA = "Conferma"
COL_ELIMINA = "Elimina"
COL_SEL = "Sel"  # marker focus interno bozza/sessione (non più colonna UI); SSOT = session `_idx`
COL_SEL_MARKER = "▶"
COL_SEL_IDLE = "·"  # mai "" → pandas NaN → Streamlit mostra "None"
# Legacy: SelectboxColumn options (non più usate in UI; tenute per import/test residui).
COL_SEL_OPTIONS = (COL_SEL_IDLE, COL_SEL_MARKER)
COL_NUM = "#"  # display 1..N / ▶N (read-only in UI); focus SSOT da click riga / pills / Riga attiva
COL_STATO = "Stato"
COL_ASSE = "Asse"
COL_BLOCCO = "Blocco"
COL_ORIGINE = "Origine"
COL_RUOLO = "Ruolo percorso"
COL_BLOCCO_FILTRO = "_blocco_filtro"
COL_IDX = "_idx"

_RUOLI_PERCORSO_ETICHETTE = (
    "🎯 Motivo centrale",
    "🆕 Novità in trattamento",
    "⚡ Episodio isolato",
    "📌 Baseline / anamnesi",
    "📦 Ex-motivo (archivio)",
    "✅ Sintomo risolto",
)
_RUOLO_LABEL_TO_KEY = {
    "🎯 Motivo centrale": "motivo_centrale",
    "🆕 Novità in trattamento": "novita_in_trattamento",
    "⚡ Episodio isolato": "episodio_isolato",
    "📌 Baseline / anamnesi": "baseline",
    "📦 Ex-motivo (archivio)": "ex_motivo_archivio",
    "✅ Sintomo risolto": "sintomo_risolto",
}

FILTRO_TUTTI = "all"
FILTRO_P1 = "p1"
FILTRO_P2_TRAUMA = "p2_trauma"
FILTRO_P2_CHIR = "p2_chir"
FILTRO_P2_MORB = "p2_morb"
FILTRO_P2_FARM = "p2_farm"
FILTRO_P3 = "p3"

# Ordine righe griglia: P1 → sottosezioni P2 → P3 (poi triage dentro ogni blocco).
_BLOCCO_P1 = 0
_BLOCCO_P2_TRAUMA = 10
_BLOCCO_P2_CHIR = 20
_BLOCCO_P2_MORB = 30
_BLOCCO_P2_FARM = 40
_BLOCCO_P3 = 50

_ORD_TO_FILTRO: Dict[int, str] = {
    _BLOCCO_P1: FILTRO_P1,
    _BLOCCO_P2_TRAUMA: FILTRO_P2_TRAUMA,
    _BLOCCO_P2_CHIR: FILTRO_P2_CHIR,
    _BLOCCO_P2_MORB: FILTRO_P2_MORB,
    _BLOCCO_P2_FARM: FILTRO_P2_FARM,
    _BLOCCO_P3: FILTRO_P3,
}

BLOCCHI_FILTRO_GRIGLIA: Tuple[Dict[str, Any], ...] = (
    {"key": FILTRO_P1, "ord": _BLOCCO_P1, "label": "P1 HPI (oggi)", "color": "#2E86AB"},
    {"key": FILTRO_P2_TRAUMA, "ord": _BLOCCO_P2_TRAUMA, "label": "P2 Anamnesi · trauma", "color": "#795548"},
    {"key": FILTRO_P2_CHIR, "ord": _BLOCCO_P2_CHIR, "label": "P2 Anamnesi · chirurgia", "color": "#6A1B9A"},
    {"key": FILTRO_P2_MORB, "ord": _BLOCCO_P2_MORB, "label": "P2 Anamnesi · croniche", "color": "#C62828"},
    {"key": FILTRO_P2_FARM, "ord": _BLOCCO_P2_FARM, "label": "P2 Anamnesi · farmaci", "color": "#00838F"},
    {"key": FILTRO_P3, "ord": _BLOCCO_P3, "label": "P3 Esame", "color": "#20c997"},
)


def _s(v: Any) -> str:
    return str(v if v is not None else "").strip()


def _is_nan(v: Any) -> bool:
    return isinstance(v, float) and math.isnan(v)


def _casella_spuntata(v: Any) -> bool:
    """True solo se la checkbox è esplicitamente attiva (evita bool(NaN)==True)."""
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)) and not _is_nan(v):
        return int(v) == 1
    if isinstance(v, str) and v.strip().lower() in ("true", "1", "yes", "on"):
        return True
    return False


def codice_str(c: Dict[str, Any]) -> str:
    """Codice "visibile" della voce, qualunque sia l'asse."""
    for k in ("codice", "codice_icd11", "codice_icf", "codice_osics"):
        v = _s(c.get(k))
        if v and v.upper() not in _CODICI_VUOTI:
            return v
    # se solo placeholder, restituisci comunque il primo non vuoto (es. "N/D")
    for k in ("codice", "codice_icd11", "codice_icf", "codice_osics"):
        v = _s(c.get(k))
        if v:
            return v
    return ""


def asse_codice(c: Dict[str, Any]) -> str:
    """ICF / OSICS / ICD in base ai campi presenti (asse funzionale vs nosologico)."""
    tipo = _s(c.get("tipo")).upper()
    if c.get("codice_icf") or tipo == "ICF":
        return "ICF"
    if c.get("codice_osics") or tipo == "OSICS":
        return "OSICS"
    return "ICD"


def is_confermato(c: Dict[str, Any]) -> bool:
    if bool(c.get("confermato_umano")):
        return True
    return _s(c.get("stato_pipeline")).lower() == "confermato_umano"


def _codice_mancante(c: Dict[str, Any]) -> bool:
    return codice_str(c).upper() in _CODICI_VUOTI or not codice_str(c)


def stato_triage(c: Dict[str, Any]) -> str:
    """Classifica la voce: confermato (operatore) · da verificare · automatico."""
    if not isinstance(c, dict):
        return STATO_AUTO
    if is_confermato(c):
        return STATO_CONFERMATO
    sp = _s(c.get("stato_pipeline")).lower()
    if _codice_mancante(c) or sp in ("da_verificare_operatore", "da_completare", "da_verificare"):
        return STATO_DA_VERIFICARE
    return STATO_AUTO


def etichetta_stato(stato: str) -> str:
    return _ETICHETTE.get(stato, stato)


def riordina_triage(codici: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Ordina (stabile) mettendo in cima i 'da verificare', poi automatici, poi confermati."""
    idxed = list(enumerate(c for c in codici if isinstance(c, dict)))
    idxed.sort(key=lambda it: (_ORDINE_TRIAGE.get(stato_triage(it[1]), 1), it[0]))
    return [c for _, c in idxed]


PairIdx = Tuple[int, Dict[str, Any]]


def ordina_pairs_triage(pairs: List[PairIdx]) -> List[PairIdx]:
    """Ordina ``(global_idx, codice)`` per priorità triage (da verificare in cima)."""
    return sorted(
        ((gi, c) for gi, c in (pairs or []) if isinstance(c, dict)),
        key=lambda it: (_ORDINE_TRIAGE.get(stato_triage(it[1]), 1), it[0]),
    )


def conteggi_triage(codici: List[Dict[str, Any]]) -> Dict[str, int]:
    out = {STATO_DA_VERIFICARE: 0, STATO_AUTO: 0, STATO_CONFERMATO: 0}
    for c in codici or []:
        if isinstance(c, dict):
            out[stato_triage(c)] = out.get(stato_triage(c), 0) + 1
    return out


def _vas_int(c: Dict[str, Any]) -> Optional[int]:
    v = c.get("vas_condizione", c.get("vas"))
    try:
        if v is None or v == "":
            return None
        return int(round(float(v)))
    except (TypeError, ValueError):
        return None


def _descrizione_griglia(c: Dict[str, Any]) -> str:
    """Termine di ricerca WHO (EN) o nota terapia↔indicazione per la colonna griglia."""
    try:
        from core.codici_baseline_tipologia import (
            TIPO_FARMACOLOGICO,
            classifica_tipologia_baseline,
        )

        if isinstance(c, dict):
            ind = str(c.get("indicazione_associata_condizione") or "").strip()
            if ind and classifica_tipologia_baseline(c) == TIPO_FARMACOLOGICO:
                ter = str(c.get("condizione") or c.get("descrizione_codice") or "").strip()
                if ter:
                    return f"{ter} → {ind}"[:140]
                return ind[:140]
            prop = str(c.get("indicazione_proposta_condizione") or "").strip()
            if prop and classifica_tipologia_baseline(c) == TIPO_FARMACOLOGICO:
                ter = str(c.get("condizione") or "").strip()
                base = f"{ter} → {prop} (proposta)" if ter else f"{prop} (indicazione proposta)"
                return base[:140]
    except Exception:
        pass
    try:
        from core.classification_card_search import (
            _candidato_en_pulito,
            _sembra_italiano,
            termine_ricerca_who_auto,
        )

        # Dopo Applica WHO: termine_who_operatore EN ufficiale guida la colonna.
        two = _s(c.get("termine_who_operatore"))
        if two and not _sembra_italiano(two):
            return two[:140]
        q = (termine_ricerca_who_auto(c) or "").strip()
        if q and not _sembra_italiano(q):
            return q[:140]
        for field in ("condizione", "descrizione_codice", "descrizione"):
            raw = _s(c.get(field))
            if not raw:
                continue
            en = _candidato_en_pulito(raw)
            if en and not _sembra_italiano(en):
                return en[:140]
            if not _sembra_italiano(raw):
                return raw[:140]
    except Exception:
        two = _s(c.get("termine_who_operatore"))
        if two:
            return two[:140]
    # Mai ricopiare Motivazione IT nella colonna Termine WHO.
    return ""

def _motivazione_griglia(c: Dict[str, Any]) -> str:
    """Testo clinico italiano (S/O) mostrato e editabile in griglia."""
    if not isinstance(c, dict):
        return ""
    for k in (
        "motivazione",
        "citazione_colloquio",
        "citazione_trascrizione",
        "evidenza_testuale",
        "localizzazione_distretto",
    ):
        v = _s(c.get(k))
        if v:
            return v[:140]
    return ""


def imposta_motivazione_operatore_su_nuova_riga(
    row: Dict[str, Any],
    motivazione: Any,
) -> Dict[str, Any]:
    """Motivazione IT opzionale alla creazione manuale (tab Nuovo): lock se compilata."""
    mot = _s(motivazione)
    if not mot:
        return row
    out = dict(row)
    out["motivazione"] = mot
    from core.codici_lock_operatore import marca_lock_operatore

    marca_lock_operatore(out)
    return out


def imposta_blocco_operatore_su_nuova_riga(
    row: Dict[str, Any],
    *,
    tipo: str,
) -> Dict[str, Any]:
    """
    Tab ➕ Nuovo / Intervento riga: allinea ``ambito_ui``/``tipo`` al P scelto.

    Regola: ``attuale`` → P1 · ``pregresso`` → P2 · ``valutazione_o`` → P3.
    La scelta ha priorità su ``classifica_ambito_codice_soap`` per voci operatore.
    """
    from core.codici_distribuzione_regole import (
        AMBITO_P1,
        AMBITO_P2,
        AMBITO_P3,
        _applica_campi_codice_per_blocco,
    )

    out = dict(row)
    t = _s(tipo).lower()
    if t in ("valutazione_o", "p3", "p3_valutazione_o", "esame"):
        blocco = AMBITO_P3
    elif t == "pregresso":
        blocco = AMBITO_P2
    else:
        blocco = AMBITO_P1
    _applica_campi_codice_per_blocco(out, blocco)
    if blocco == AMBITO_P3:
        out["fonte_codifica"] = "icf_terapista"
    # P1/P2: _applica già rimappa fonti P3; riafferma lo strato scelto in griglia.
    out["ambito_ui"] = blocco
    out["ambito_ui_operatore"] = True
    return out


def strato_operatore_da_voce(row: Dict[str, Any]) -> str:
    """``attuale``|``pregresso``|``valutazione_o`` da ambito/tipo esistenti."""
    if not isinstance(row, dict):
        return "attuale"
    amb = _s(row.get("ambito_ui")).lower()
    if amb == "p3_valutazione_o":
        return "valutazione_o"
    if amb == "p2_baseline":
        return "pregresso"
    if amb == "p1_attuali":
        return "attuale"
    if _s(row.get("tipo")).lower() == "pregresso":
        return "pregresso"
    fc = _s(row.get("fonte_codifica")).lower()
    if fc in ("icf_terapista", "funzionamento_o_a"):
        return "valutazione_o"
    return "attuale"


def imposta_ruolo_percorso_su_riga(
    row: Dict[str, Any],
    ruolo: Any,
) -> Dict[str, Any]:
    """Applica ruolo percorso (incl. sintomo risolto) con sync stato clinico."""
    try:
        from core.percorso_clinico_profilo import applica_ruolo_percorso_operatore

        return applica_ruolo_percorso_operatore(row, ruolo)
    except Exception:
        out = dict(row) if isinstance(row, dict) else {}
        key = _s(ruolo)
        if key:
            out["ruolo_percorso"] = key
            out["ruolo_percorso_operatore"] = True
            if key == "sintomo_risolto":
                out["stato_clinico_voce"] = "risolto"
        return out


def _marca_focus_dopo_edit_griglia(
    out: Dict[str, Any],
    base: Dict[str, Any],
    r: Dict[str, Any],
) -> None:
    """Se l'operatore cambia focus/motivazione in griglia, blocca riallineamenti automatici."""
    from core.codici_lock_operatore import marca_lock_operatore
    from core.codici_problema_n_geo import region_labels_da_testo

    old_cond = _s(base.get("condizione"))
    old_mot = _s(base.get("motivazione"))
    new_cond = _s(r.get(COL_DESCRIZIONE))
    new_mot = _s(r.get(COL_MOTIVAZIONE))
    old_code = codice_str(base)
    new_code = _s(r.get(COL_CODICE))
    new_tipo = _s(r.get(COL_TIPO)).lower()
    # COL_DESCRIZIONE in griglia = Termine WHO EN derivato (spesso ≠ condizione grezza).
    # Non trattarlo come edit operatore se coincide col termine auto della voce base.
    desc_e_solo_display = False
    if new_cond and new_cond != old_cond:
        try:
            from core.classification_card_search import (
                equivalenti_testo_clinico,
                termine_ricerca_who_auto,
            )

            derived = (termine_ricerca_who_auto(base) or "").strip()
            if derived and (
                equivalenti_testo_clinico(new_cond, derived)
                or equivalenti_testo_clinico(new_cond, old_cond)
            ):
                desc_e_solo_display = True
        except Exception:
            desc_e_solo_display = False
    vas_changed = False
    new_vas = r.get(COL_VAS)
    old_vas = base.get("vas_condizione", base.get("vas"))
    if new_vas is not None and not _is_nan(new_vas):
        try:
            nv = int(round(float(new_vas)))
            ov = (
                None
                if old_vas in (None, "")
                else int(round(float(old_vas)))
            )
            vas_changed = nv != ov
        except (TypeError, ValueError):
            vas_changed = True
    changed = (
        (new_cond and new_cond != old_cond and not desc_e_solo_display)
        or (new_mot and new_mot != old_mot)
        or (
            new_code
            and new_code.upper() not in _CODICI_VUOTI
            and new_code != old_code
        )
        or vas_changed
        or (
            new_tipo in ("attuale", "pregresso", "valutazione_o")
            and new_tipo != strato_operatore_da_voce(base)
        )
    )
    if not changed:
        return
    marca_lock_operatore(out)
    out.pop("condizione_correzione_auto", None)

    if new_mot and new_mot != old_mot and (not new_cond or new_cond == old_cond):
        try:
            from core.classification_card_search import termine_ricerca_who_auto

            probe = dict(base)
            probe["motivazione"] = new_mot
            probe.pop("focus_griglia_operatore", None)
            probe.pop("lock_modifica_operatore", None)
            q = termine_ricerca_who_auto(probe)
            if q:
                out["condizione"] = q
                out["termine_who_operatore"] = q
                if region_labels_da_testo(old_cond) != region_labels_da_testo(q):
                    out.pop("descrizione_codice", None)
                    out.pop("descrizione", None)
                    out["verificato_who"] = False
                    out["verificato_lookup_locale"] = False
        except Exception:
            pass

    if new_cond and new_cond != old_cond:
        if region_labels_da_testo(old_cond) != region_labels_da_testo(new_cond):
            out.pop("descrizione_codice", None)
            out.pop("descrizione", None)
            out["verificato_who"] = False
            out["verificato_lookup_locale"] = False
            if _s(out.get("stato_pipeline")).lower() == "confermato_umano" and not _casella_spuntata(
                r.get(COL_CONFERMA)
            ):
                out["stato_pipeline"] = "da_verificare_operatore"


def _resolve_blocco_griglia(
    c: Dict[str, Any],
    problemi_by_n: Optional[Dict[Any, dict]] = None,
) -> Tuple[int, str, str]:
    """(ordine, etichetta UI, chiave filtro) per una voce codice."""
    from core.codici_ambito_clinico import (
        AMBITO_COSTANTE,
        AMBITO_DINAMICO,
        AMBITO_VALUTAZIONE_O,
        classifica_ambito_codice_soap,
    )
    from core.codici_baseline_tipologia import (
        TIPO_CHIRURGICO,
        TIPO_FARMACOLOGICO,
        TIPO_MORBIDITA,
        TIPO_TRAUMATOLOGICO,
        classifica_tipologia_baseline,
    )

    pb = problemi_by_n or {}
    amb = classifica_ambito_codice_soap(c, pb)
    if amb == AMBITO_DINAMICO:
        return _BLOCCO_P1, "P1 HPI (oggi)", FILTRO_P1
    if amb == AMBITO_VALUTAZIONE_O:
        return _BLOCCO_P3, "P3 Esame", FILTRO_P3
    if amb != AMBITO_COSTANTE:
        return _BLOCCO_P1, "P1 HPI (oggi)", FILTRO_P1
    tipo = classifica_tipologia_baseline(c)
    _p2: Dict[str, Tuple[int, str, str]] = {
        TIPO_TRAUMATOLOGICO: (_BLOCCO_P2_TRAUMA, "P2 Anamnesi · trauma", FILTRO_P2_TRAUMA),
        TIPO_CHIRURGICO: (_BLOCCO_P2_CHIR, "P2 Anamnesi · chirurgia", FILTRO_P2_CHIR),
        TIPO_MORBIDITA: (_BLOCCO_P2_MORB, "P2 Anamnesi · croniche", FILTRO_P2_MORB),
        TIPO_FARMACOLOGICO: (_BLOCCO_P2_FARM, "P2 Anamnesi · farmaci", FILTRO_P2_FARM),
    }
    return _p2.get(tipo, (_BLOCCO_P2_MORB, "P2 Anamnesi · croniche", FILTRO_P2_MORB))


def chiave_filtro_blocco_griglia(
    c: Dict[str, Any],
    problemi_by_n: Optional[Dict[Any, dict]] = None,
) -> str:
    return _resolve_blocco_griglia(c, problemi_by_n)[2]


def chiave_etichetta_blocco_griglia(
    c: Dict[str, Any],
    problemi_by_n: Optional[Dict[Any, dict]] = None,
) -> Tuple[int, str]:
    ordine, etichetta, _ = _resolve_blocco_griglia(c, problemi_by_n)
    return ordine, etichetta


def conteggi_filtro_blocchi_griglia(
    codici: List[Dict[str, Any]],
    problemi_clinici: Optional[List[Any]] = None,
) -> Dict[str, int]:
    """Conteggi per filtro blocco (solo chiavi con almeno una voce + ``all``)."""
    from core.codici_ui_blocchi import problemi_by_n

    pb = problemi_by_n(problemi_clinici or [])
    out: Dict[str, int] = {FILTRO_TUTTI: 0}
    for c in codici or []:
        if not isinstance(c, dict):
            continue
        out[FILTRO_TUTTI] = out.get(FILTRO_TUTTI, 0) + 1
        fk = chiave_filtro_blocco_griglia(c, pb)
        out[fk] = out.get(fk, 0) + 1
    return out


def filtra_righe_griglia(
    righe: List[Dict[str, Any]],
    filtro: str,
) -> List[Dict[str, Any]]:
    """Restituisce le righe visibili per il filtro blocco attivo (view-only)."""
    if not filtro or filtro == FILTRO_TUTTI:
        return list(righe or [])
    return [r for r in (righe or []) if r.get(COL_BLOCCO_FILTRO) == filtro]


def _ordine_filtro_blocco(fk: Any) -> int:
    for meta in BLOCCHI_FILTRO_GRIGLIA:
        if meta["key"] == fk:
            return int(meta["ord"])
    if fk == FILTRO_P1:
        return _BLOCCO_P1
    if fk == FILTRO_P3:
        return _BLOCCO_P3
    return _BLOCCO_P2_MORB


def ordina_righe_griglia(
    righe: List[Dict[str, Any]],
    filtro_focus: str = FILTRO_TUTTI,
) -> List[Dict[str, Any]]:
    """Ordina per blocco/triage. Con filtro ≠ Tutti: solo reorder legacy (non nasconde).

    Per la griglia Codici & VAS usare ``righe_visibili_griglia`` (filtro stretto).
    """
    rows = list(righe or [])
    if not filtro_focus or filtro_focus == FILTRO_TUTTI:
        return rows

    def _key(r: Dict[str, Any]) -> tuple:
        fk = r.get(COL_BLOCCO_FILTRO)
        in_focus = 0 if fk == filtro_focus else 1
        return (
            in_focus,
            _ordine_filtro_blocco(fk),
            _ORDINE_TRIAGE.get(_stato_da_etichetta(r.get(COL_STATO)), 1),
            r.get(COL_IDX, 0),
        )

    return sorted(rows, key=_key)


def righe_visibili_griglia(
    righe: List[Dict[str, Any]],
    filtro: str = FILTRO_TUTTI,
) -> List[Dict[str, Any]]:
    """View filter: solo le righe del blocco selezionato (Tutti = tutte).

    Non muta la bozza/lista persistita; ordine blocco→triage già in ``codici_a_righe_griglia``.
    """
    return filtra_righe_griglia(righe, filtro)


def _idx_riga_griglia(r: Dict[str, Any]) -> Optional[int]:
    idx = r.get(COL_IDX)
    if idx is None or _is_nan(idx):
        return None
    try:
        return int(idx)
    except (TypeError, ValueError):
        return None


def normalizza_query_ricerca_who(query: Any) -> str:
    """Ultimo segmento se la query è una catena ``A → B → B`` (storico/Gemini)."""
    q = _s(query)
    if not q:
        return q
    if "→" in q or "->" in q:
        parts = re.split(r"\s*(?:→|->)\s*", q)
        parts = [p.strip() for p in parts if p and str(p).strip()]
        if parts:
            q = parts[-1]
    return q.strip()


# Alias usato anche da WHOService (stessa regola, senza import circolare).
_normalizza_query_ricerca_who = normalizza_query_ricerca_who


def chiave_sessione_termine_who(analisi_id: Any, global_idx: int) -> str:
    """Chiave Streamlit condivisa tra pannello ricerca WHO e griglia."""
    return f"icd_who_card_q_{analisi_id}_{global_idx}"


def sincronizza_termine_who_in_righe(
    righe: List[Dict[str, Any]],
    global_idx: int,
    termine: str,
) -> bool:
    """Imposta ``COL_DESCRIZIONE`` (Termine WHO EN) sulla riga con ``_idx == global_idx``."""
    q = _s(termine)[:140]
    if not q:
        return False
    changed = False
    for r in righe or []:
        if not isinstance(r, dict):
            continue
        if _idx_riga_griglia(r) != global_idx:
            continue
        if _s(r.get(COL_DESCRIZIONE)) != q:
            r[COL_DESCRIZIONE] = q
            changed = True
    return changed


def sincronizza_termine_who_in_data_editor(
    session: Any,
    editor_key: str,
    global_idx: int,
    termine: str,
) -> bool:
    """Allinea lo stato interno di ``st.data_editor`` al termine WHO scelto dall'operatore."""
    q = _s(termine)[:140]
    if not q or not editor_key:
        return False
    ed = session.get(editor_key)
    if ed is None:
        return False
    try:
        import pandas as pd

        if isinstance(ed, pd.DataFrame):
            if COL_IDX not in ed.columns or COL_DESCRIZIONE not in ed.columns:
                return False
            mask = ed[COL_IDX] == global_idx
            if not mask.any():
                return False
            if (ed.loc[mask, COL_DESCRIZIONE].astype(str).str.strip() == q).all():
                return False
            ed = ed.copy()
            ed.loc[mask, COL_DESCRIZIONE] = q
            session[editor_key] = ed
            return True
    except Exception:
        pass
    return False


def propaga_termine_who_griglia_a_ricerca(
    session: Any,
    analisi_id: Any,
    righe: List[Dict[str, Any]],
) -> int:
    """
    Regola bidirezionale: **Termine WHO (EN)** editato in griglia → casella ricerca sotto.

    Aggiorna ``icd_who_card_q_{analisi_id}_{idx}`` **prima** del render dei widget WHO
    (Streamlit consente scrittura session_state solo prima dell'istanza del widget).

    Non propaga stringhe che sembrano **codici** ICD/ICF (restano nella colonna Codice;
    la ricerca usa il titolo/termine, non il codice come frase da tradurre).
    """
    if session is None:
        return 0
    n = 0
    for r in righe or []:
        if not isinstance(r, dict):
            continue
        gi = _idx_riga_griglia(r)
        if gi is None:
            continue
        term = _s(r.get(COL_DESCRIZIONE))
        if not term:
            continue
        try:
            from services.who_service import WHOService

            if WHOService._salta_traduzione_per_codice_o_icf(term):
                continue
        except Exception:
            pass
        qk = chiave_sessione_termine_who(analisi_id, gi)
        last_k = f"icd_who_card_last_q_{analisi_id}_{gi}"
        t = term[:120]
        session[qk] = t
        session[last_k] = t
        n += 1
    return n


def termine_who_da_riga_griglia(riga: Dict[str, Any]) -> str:
    """Termine WHO (EN) mostrato/sync per una riga griglia."""
    return _s(riga.get(COL_DESCRIZIONE)) if isinstance(riga, dict) else ""


def sincronizza_termine_who_griglia_sessione(
    session: Any,
    analisi_id: Any,
    global_idx: int,
    termine: str,
    *,
    aggiorna_chiave_ricerca: bool = True,
) -> bool:
    """
    Regola generale griglia: il termine digitato nella casella ricerca WHO
    aggiorna subito la colonna **Termine WHO (EN)** (bozza + data_editor).

    ``aggiorna_chiave_ricerca=False``: non scrivere ``icd_who_card_q_*`` (widget Streamlit
    già legato a quella chiave nello stesso rerun).
    """
    bozza_k = f"griglia_bozza_{analisi_id}"
    ed_k = f"griglia_codici_editor_{analisi_id}"
    bozza = session.get(bozza_k)
    if not isinstance(bozza, list):
        return False
    changed = sincronizza_termine_who_in_righe(bozza, global_idx, termine)
    if changed:
        session[bozza_k] = bozza
    if sincronizza_termine_who_in_data_editor(session, ed_k, global_idx, termine):
        changed = True
    qk = chiave_sessione_termine_who(analisi_id, global_idx)
    session[f"icd_who_card_last_q_{analisi_id}_{global_idx}"] = _s(termine)
    if aggiorna_chiave_ricerca:
        session[qk] = _s(termine)[:120]
    return changed or bool(_s(termine))


def sincronizza_tutti_termini_who_griglia_da_sessione(
    session: Any,
    analisi_id: Any,
    n_codici: int,
) -> bool:
    """Allinea bozza griglia a tutte le caselle ricerca WHO già valorizzate in sessione."""
    changed = False
    for gi in range(max(0, int(n_codici))):
        qk = chiave_sessione_termine_who(analisi_id, gi)
        q = _s(session.get(qk))
        if not q:
            continue
        if sincronizza_termine_who_griglia_sessione(session, analisi_id, gi, q):
            changed = True
    return changed


def _streamlit_callback_sync_termine_who_griglia() -> None:
    """Callback ``on_change`` Streamlit: ricerca WHO → colonna Termine WHO in griglia."""
    try:
        import streamlit as st
    except Exception:
        return
    ctx = st.session_state.get("_griglia_who_sync_ctx")
    if not isinstance(ctx, dict):
        return
    termine = str(st.session_state.get(ctx.get("q_key") or "") or "")
    # Codici digitati (BA00.Z) restano solo nella casella ricerca, non in «Termine WHO»
    try:
        from services.who_service import WHOService

        if WHOService._sembra_codice_clinico_who(termine.strip()):
            return
    except Exception:
        pass
    sincronizza_termine_who_griglia_sessione(
        st.session_state,
        ctx.get("analisi_id"),
        int(ctx.get("global_idx", -1)),
        termine,
        aggiorna_chiave_ricerca=False,
    )


def _payload_e_editing_state(payload: Any) -> bool:
    """True se ``payload`` è lo stato interno Streamlit (non un DataFrame)."""
    return isinstance(payload, dict) and (
        "edited_rows" in payload
        or "added_rows" in payload
        or "deleted_rows" in payload
    )


def applica_editing_state_a_righe(
    righe: List[Dict[str, Any]],
    editing_state: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Applica ``edited_rows`` (indice posizione tabella visibile) su copia righe."""
    if not righe or not isinstance(editing_state, dict):
        return [dict(r) for r in (righe or []) if isinstance(r, dict)]
    edited_rows = editing_state.get("edited_rows") or {}
    if not edited_rows:
        return [dict(r) for r in righe if isinstance(r, dict)]
    out = [dict(r) for r in righe if isinstance(r, dict)]
    for row_id, row_changes in edited_rows.items():
        try:
            row_pos = int(row_id)
        except (TypeError, ValueError):
            continue
        if row_pos < 0 or row_pos >= len(out) or not isinstance(row_changes, dict):
            continue
        for col_name, value in row_changes.items():
            if col_name not in out[row_pos]:
                continue
            if isinstance(value, float) and _is_nan(value):
                out[row_pos][col_name] = None
            else:
                out[row_pos][col_name] = value
    return out


def righe_da_payload_editor(
    payload: Any,
    righe_visibili: Optional[List[Dict[str, Any]]] = None,
) -> Optional[List[Dict[str, Any]]]:
    """
    Normalizza il valore di ``st.data_editor`` (DataFrame, righe, EditingState).

    Per ``EditingState`` in ``session_state[key]`` serve ``righe_visibili``
    (ordine dell'ultimo render della tabella).
    """
    if payload is None:
        return None
    if _payload_e_editing_state(payload):
        if righe_visibili is None:
            return None
        return applica_editing_state_a_righe(righe_visibili, payload)
    if hasattr(payload, "to_dict"):
        try:
            recs = payload.to_dict("records")
            if isinstance(recs, list):
                return [dict(r) for r in recs if isinstance(r, dict)]
        except Exception:
            return None
        return None
    if isinstance(payload, list):
        if not payload:
            return []
        if all(isinstance(r, dict) for r in payload):
            return [dict(r) for r in payload]
        return None
    return None


def sync_bozza_da_stato_editor(
    session: Any,
    analisi_id: Any,
    *,
    filtro: str = FILTRO_TUTTI,
) -> bool:
    """Allinea ``griglia_bozza_*`` al payload editor legacy in sessione (pre-render).

    No-op se la chiave ``griglia_codici_editor_*`` non c'è (UI attuale: solo
    ``st.dataframe`` + form pannello → bozza aggiornata direttamente).
    """
    bozza_k = f"griglia_bozza_{analisi_id}"
    ed_k = f"griglia_codici_editor_{analisi_id}"
    bozza = list(session.get(bozza_k) or [])
    if not bozza or ed_k not in session:
        return False
    # Stesso insieme della griglia visibile (filtro stretto, non solo reorder).
    righe_vis = righe_visibili_griglia(bozza, filtro)
    records = righe_da_payload_editor(session.get(ed_k), righe_vis)
    if records is None:
        return False
    session[bozza_k] = merge_righe_editor_in_bozza(bozza, records)
    return True


def chiave_edit_campo_riga(analisi_id: Any, global_idx: int, campo: str) -> str:
    """Key widget form edit per campo della riga in focus."""
    return f"griglia_edit_{campo}_{analisi_id}_{int(global_idx)}"


def is_codice_placeholder(val: Any) -> bool:
    """True se il valore è vuoto o un placeholder tipo N/D (non un codice clinico)."""
    s = str(val or "").strip()
    return (not s) or s.upper() in _CODICI_VUOTI


def seed_edit_codice_widget(session: Any, key: str, value: Any) -> str:
    """Seed / heal della key ``st.text_input`` Codice (pre-widget).

    - Se la key manca → valorizza da riga/bozza.
    - Se la key è vuota/N/D ma la riga ha un codice reale (es. dopo WHO senza remount)
      → allinea il widget al codice acquisito.
    Non sovrascrive un codice già digitato dall'operatore.
    """
    target = "" if value is None else str(value).strip()
    if key not in session:
        session[key] = target
        return target
    cur = "" if session.get(key) is None else str(session.get(key)).strip()
    if (not is_codice_placeholder(target)) and is_codice_placeholder(cur):
        session[key] = target
        return target
    return cur


def codice_widget_per_bozza(widget_val: Any, bozza_val: Any) -> Any:
    """Valore Codice da portare in bozza: non wipe di un codice reale con widget vuoto.

    Dopo WHO la chip/griglia possono avere PK… mentre ``st.text_input`` resta
    su key stale vuota: sync form→bozza non deve cancellare il codice acquisito.
    """
    w = "" if widget_val is None else str(widget_val).strip()
    b = "" if bozza_val is None else str(bozza_val).strip()
    if is_codice_placeholder(w) and not is_codice_placeholder(b):
        return b
    return w


def aggiorna_campi_riga_bozza(
    session: Any,
    analisi_id: Any,
    global_idx: int,
    campi: Dict[str, Any],
) -> bool:
    """Aggiorna i campi editabili della riga ``global_idx`` nella bozza sessione."""
    bozza_k = f"griglia_bozza_{analisi_id}"
    bozza = session.get(bozza_k)
    if not isinstance(bozza, list):
        return False
    try:
        gi = int(global_idx)
    except (TypeError, ValueError):
        return False
    changed = False
    out: List[Dict[str, Any]] = []
    for r in bozza:
        if not isinstance(r, dict):
            continue
        row = dict(r)
        try:
            if int(row.get(COL_IDX)) == gi:
                for k, v in (campi or {}).items():
                    if k not in (
                        COL_CODICE,
                        COL_MOTIVAZIONE,
                        COL_DESCRIZIONE,
                        COL_TIPO,
                        COL_VAS,
                        COL_CONFERMA,
                        COL_RUOLO,
                        COL_ELIMINA,
                    ):
                        continue
                    if k == COL_CODICE:
                        v = codice_widget_per_bozza(v, row.get(COL_CODICE))
                    if row.get(k) != v:
                        row[k] = v
                        changed = True
        except (TypeError, ValueError):
            pass
        out.append(row)
    if changed:
        session[bozza_k] = out
    return changed


def pop_chiavi_edit_form_riga(session: Any, analisi_id: Any, global_idx: int) -> None:
    """Rimuove i widget key del form edit per forzare re-init da bozza."""
    for campo in ("codice", "motivazione", "descrizione", "vas", "conferma", "tipo", "ruolo"):
        session.pop(chiave_edit_campo_riga(analisi_id, global_idx, campo), None)


def pop_chiavi_edit_form_analisi(
    session: Any,
    analisi_id: Any,
    *,
    n_righe: int = 0,
) -> None:
    """Pop form edit su tutte le righe (dopo persist WHO / clear bozza)."""
    if session is None:
        return
    try:
        n = max(int(n_righe or 0), 32)
    except (TypeError, ValueError):
        n = 32
    for gi in range(n):
        pop_chiavi_edit_form_riga(session, analisi_id, gi)


def codici_da_bozza_griglia(
    codici_orig: List[Dict[str, Any]],
    righe_bozza: Optional[List[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    """Applica righe griglia (bozza) ai codici persistiti — include lock operatore.

    **Non** applica ``Elimina``: spunte fantasma non devono accorciare la lista live
    né sfasare gli ``_idx`` globali. Eliminazione solo dopo conferma esplicita.

    Usa ``parziale=True``: una bozza incompleta/filtrata **non** deve ricostruire
    la lista solo da quelle righe (wipe massivo). Gli ``_idx`` restano indici
    nella lista originale; l'ordine DB è preservato.
    """
    if not righe_bozza:
        return [dict(c) for c in (codici_orig or []) if isinstance(c, dict)]
    return applica_modifiche_griglia(
        codici_orig,
        righe_bozza,
        parziale=True,
        applica_elimina=False,
    )


def bozza_differisce_da_codici(
    codici_orig: List[Dict[str, Any]],
    righe_bozza: Optional[List[Dict[str, Any]]],
) -> bool:
    """True se la bozza griglia contiene modifiche rispetto ai codici DB."""
    if not righe_bozza:
        return False
    try:
        baseline = codici_a_righe_griglia(codici_orig)
    except Exception:
        return True
    by_idx_base = {
        r.get(COL_IDX): r
        for r in baseline
        if isinstance(r, dict) and r.get(COL_IDX) is not None
    }
    editable = (
        COL_CODICE,
        COL_MOTIVAZIONE,
        COL_DESCRIZIONE,
        COL_TIPO,
        COL_VAS,
        COL_CONFERMA,
        COL_ELIMINA,
    )
    # COL_SEL è solo focus UI: non conta come modifica da salvare.
    for r in righe_bozza:
        if not isinstance(r, dict):
            continue
        idx = r.get(COL_IDX)
        base = by_idx_base.get(idx)
        if base is None:
            if any(
                _s(r.get(k))
                for k in editable
                if k not in (COL_CONFERMA, COL_ELIMINA, COL_VAS)
            ):
                return True
            continue
        for k in editable:
            if k in (COL_CONFERMA, COL_ELIMINA):
                if bool(r.get(k)) != bool(base.get(k)):
                    return True
            elif k == COL_VAS:
                rv, bv = r.get(k), base.get(k)
                if rv is None and bv is None:
                    continue
                try:
                    if rv is not None and bv is not None and int(round(float(rv))) == int(
                        round(float(bv))
                    ):
                        continue
                except (TypeError, ValueError):
                    pass
                if _s(rv) != _s(bv):
                    return True
            elif _s(r.get(k)) != _s(base.get(k)):
                return True
    return False


def merge_righe_editor_in_bozza(
    bozza: List[Dict[str, Any]],
    editate: Any,
) -> List[Dict[str, Any]]:
    """Unisce le righe di ``st.data_editor`` nella bozza (match per ``_idx``).

    Non elimina voci se il payload editor è vuoto, senza ``_idx``, o ha perso
    righe (click accidentale sul bordo / cestino «−» di ``num_rows=dynamic``).
    L'eliminazione ufficiale resta **🗑 Elimina** + Salva + conferma.
    """
    if editate is None:
        return list(bozza or [])
    if _payload_e_editing_state(editate):
        return list(bozza or [])
    records = righe_da_payload_editor(editate)
    if records is None:
        try:
            records = (
                editate.to_dict("records")
                if hasattr(editate, "to_dict")
                else list(editate)
            )
        except Exception:
            return list(bozza or [])
    if not isinstance(records, list):
        return list(bozza or [])

    bozza_list = [b for b in (bozza or []) if isinstance(b, dict)]
    if not records:
        return list(bozza_list)

    def _riga_utile(r: Dict[str, Any]) -> bool:
        if r.get(COL_ELIMINA) or r.get(COL_CONFERMA):
            return True
        for k in (COL_CODICE, COL_DESCRIZIONE, COL_TIPO, COL_MOTIVAZIONE, COL_VAS, COL_RUOLO):
            v = r.get(k)
            if v is None:
                continue
            if isinstance(v, float) and math.isnan(v):
                continue
            if str(v).strip():
                return True
        return False

    by_idx: Dict[int, Dict[str, Any]] = {}
    nuove_senza_idx: List[Dict[str, Any]] = []
    for r in records:
        if not isinstance(r, dict):
            continue
        # Sel / # non sono di proprietà dell'editor (focus UI + numerazione display).
        clean = {k: v for k, v in r.items() if k not in (COL_SEL, COL_NUM)}
        i = _idx_riga_griglia(clean)
        if i is None:
            if _riga_utile(clean):
                nuove_senza_idx.append(dict(clean))
            continue
        by_idx[i] = dict(clean)

    idx_bozza = {_idx_riga_griglia(b) for b in bozza_list}
    idx_bozza.discard(None)

    # Payload senza _idx o con perdita di righe: aggiorna solo i match, non droppare.
    drop_unsafe = (bool(idx_bozza) and not by_idx) or (
        bool(idx_bozza) and len(by_idx) < len(idx_bozza)
    )

    out: List[Dict[str, Any]] = []
    for b in bozza_list:
        i = _idx_riga_griglia(b)
        if i is not None and i in by_idx:
            merged = dict(b)
            sel_bozza = merged.get(COL_SEL)
            merged.update(by_idx[i])
            # Focus resta dalla bozza/session, mai dal payload editor.
            merged[COL_SEL] = sel_bozza
            out.append(merged)
        else:
            # Manca in editor → tieni bozza (no cestino «−»).
            out.append(dict(b))

    if not drop_unsafe:
        for i, r in by_idx.items():
            if i not in idx_bozza:
                out.append(dict(r))
        out.extend(nuove_senza_idx)
    return out


def fingerprint_sorgente_griglia(codici: List[Dict[str, Any]]) -> Tuple[int, Tuple[str, ...]]:
    """Segnatura leggera per reinizializzare la bozza quando cambia la sorgente DB."""
    sig: List[str] = []
    for i, c in enumerate(codici or []):
        if not isinstance(c, dict):
            continue
        sig.append(
            f"{i}:{codice_str(c)}:{_s(c.get('condizione'))}:{bool(c.get('confermato_umano'))}"
        )
    return len(sig), tuple(sig[:80])


def chiave_focus_codici(analisi_id: Any) -> str:
    """Single source of truth: ``_idx`` globale della riga attiva (pannello / Elimina / WHO)."""
    return f"codici_focus_{analisi_id}"


def chiave_selectbox_riga_attiva(analisi_id: Any) -> str:
    """Chiave widget Streamlit del select «Riga attiva» (mai sovrascritta dalla griglia)."""
    return f"codici_riga_attiva_{analisi_id}"


def chiave_focus_src_rowsel(analisi_id: Any) -> str:
    """Flag one-shot: focus aggiornato da click griglia → allinea selectbox una volta."""
    return f"codici_focus_src_rowsel_{analisi_id}"


def marca_focus_da_rowsel(session: Any, analisi_id: Any) -> None:
    """Segna che il focus SSOT arriva dal click tabella (non remount rowsel)."""
    if session is None:
        return
    session[chiave_focus_src_rowsel(analisi_id)] = True


def consuma_focus_da_rowsel(session: Any, analisi_id: Any) -> bool:
    """True se il focus è stato appena impostato da click griglia (poi consuma il flag)."""
    if session is None:
        return False
    return bool(session.pop(chiave_focus_src_rowsel(analisi_id), None))


def rows_selected_da_stato_dataframe(raw: Any) -> List[int]:
    """Estrae ``selection.rows`` da ritorno/`session_state` di ``st.dataframe`` on_select."""
    if raw is None:
        return []
    sel = None
    if isinstance(raw, dict):
        sel = raw.get("selection")
    else:
        sel = getattr(raw, "selection", None)
        if sel is None and hasattr(raw, "get"):
            try:
                sel = raw.get("selection")
            except Exception:
                sel = None
    if sel is None:
        return []
    if isinstance(sel, dict):
        rows = sel.get("rows")
    else:
        rows = getattr(sel, "rows", None)
        if rows is None and hasattr(sel, "get"):
            try:
                rows = sel.get("rows")
            except Exception:
                rows = None
    if not rows:
        return []
    out: List[int] = []
    for x in rows:
        try:
            out.append(int(x))
        except (TypeError, ValueError):
            continue
    return out


def chiave_gi_selezione_griglia(analisi_id: Any) -> str:
    """Alias SSOT (compat test/import). Preferire ``chiave_focus_codici``."""
    return chiave_focus_codici(analisi_id)


def chiave_set_selezione_griglia(analisi_id: Any) -> str:
    """Legacy snapshot multi-Sel (compat); il focus SSOT è ``chiave_focus_codici``."""
    return f"griglia_riga_sel_set_{analisi_id}"


_LEGACY_FOCUS_PREFIX = "griglia_riga_sel_gi_"


def focus_gi_da_sessione(session: Any, analisi_id: Any) -> Optional[int]:
    """Legge il focus ``_idx`` dalla sessione (SSOT ``codici_focus_*``; fallback legacy)."""
    if session is None:
        return None
    raw = session.get(chiave_focus_codici(analisi_id))
    if raw is None:
        raw = session.get(f"{_LEGACY_FOCUS_PREFIX}{analisi_id}")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def imposta_focus_gi_sessione(
    session: Any,
    analisi_id: Any,
    global_idx: Optional[int],
) -> Optional[int]:
    """Scrive il focus SSOT e lo snapshot set (sempre un solo ``_idx``)."""
    if session is None:
        return None
    gi_k = chiave_focus_codici(analisi_id)
    set_k = chiave_set_selezione_griglia(analisi_id)
    legacy_k = f"{_LEGACY_FOCUS_PREFIX}{analisi_id}"
    if global_idx is None:
        session.pop(gi_k, None)
        session.pop(legacy_k, None)
        session[set_k] = []
        return None
    gi = int(global_idx)
    session[gi_k] = gi
    session.pop(legacy_k, None)
    session[set_k] = [gi]
    return gi


def clamp_focus_codici(focus: Optional[int], n_codici: int) -> Optional[int]:
    """Dopo ``pop``/elimina: focus resta valido in ``0..n-1`` (None se lista vuota)."""
    try:
        n = int(n_codici)
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        return None
    if focus is None:
        return 0
    try:
        gi = int(focus)
    except (TypeError, ValueError):
        return 0
    return max(0, min(gi, n - 1))


def elimina_voce_per_indice_globale(
    codici: List[Dict[str, Any]],
    focus_gi: Optional[int],
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Rimuove **esattamente una** voce all'indice globale ``focus_gi``.

    Mai per «stesso codice» / stem / motivazione: i duplicati WHO restano intatti.
    ``focus_gi`` è l'indice nella lista codici (SSOT ``codici_focus_*``), non il
    numero display ``#`` né un match su stringa codice.
    """
    base = [dict(c) for c in (codici or []) if isinstance(c, dict)]
    if focus_gi is None:
        return base, None
    try:
        gi = int(focus_gi)
    except (TypeError, ValueError):
        return base, None
    if gi < 0 or gi >= len(base):
        return base, None
    removed = base.pop(gi)
    return base, removed


def applica_eliminazione_focus_su_lista(
    codici: List[Dict[str, Any]],
    focus_gi: Optional[int],
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]], int]:
    """Delete sicuro: pop per indice; garanzia ``len_out == len_in - 1`` se ok.

    Returns
    -------
    (nuovi, removed, n_rimossi) — ``n_rimossi`` è 0 o 1.
    """
    before = len([c for c in (codici or []) if isinstance(c, dict)])
    nuovi, removed = elimina_voce_per_indice_globale(codici, focus_gi)
    if removed is None:
        return nuovi, None, 0
    if len(nuovi) != before - 1:
        # Difesa: non applicare un wipe accidentale.
        return (
            [dict(c) for c in (codici or []) if isinstance(c, dict)],
            None,
            0,
        )
    return nuovi, removed, 1


def sincronizza_widget_riga_attiva(
    session: Any,
    analisi_id: Any,
    global_idx: Optional[int],
    *,
    vis_pos: Optional[int] = None,
    invalida_rowsel: bool = False,
) -> None:
    """Allinea selectbox alla SSOT; mai assign post-istanza Streamlit.

    - Dict di test: assign diretto ok.
    - Streamlit: ``session[sb_k]=…`` solo se il widget non è ancora in questo run;
      altrimenti skip (il pannello riseeda da ``codici_focus_*`` al prossimo pre-widget).
    - Rowsel dataframe: ``pop`` + bump nonce se ``invalida_rowsel`` / ``vis_pos``.
    """
    if session is None:
        return
    sb_k = chiave_selectbox_riga_attiva(analisi_id)
    if global_idx is None:
        _safe_pop_session_key(session, sb_k)
        invalida_rowsel_codici(session, analisi_id)
        return
    gi = int(global_idx)
    if not _safe_set_selectbox_riga_attiva(session, sb_k, gi):
        # Widget già istanziato in questo run: pop + flag → seed pre-widget al prossimo render/rerun.
        _safe_pop_session_key(session, sb_k)
        marca_focus_da_rowsel(session, analisi_id)
    if invalida_rowsel or vis_pos is not None:
        invalida_rowsel_codici(session, analisi_id)


def _safe_pop_session_key(session: Any, key: str) -> None:
    try:
        session.pop(key, None)
    except Exception:
        pass


def _selectbox_widget_gia_istanziato(user_key: str) -> bool:
    """True se ``st.selectbox(key=user_key)`` è già stato creato in questo run."""
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        ctx = get_script_run_ctx()
        if ctx is None:
            return False
        ss = getattr(ctx, "session_state", None)
        state = getattr(ss, "_state", ss)
        mapper = getattr(state, "_key_id_mapper", None)
        if mapper is None:
            return False
        widget_id = mapper.get_id_from_key(user_key, None)
        if widget_id is None:
            return False
        return widget_id in (ctx.widget_ids_this_run or set())
    except Exception:
        return False


def _safe_set_selectbox_riga_attiva(session: Any, sb_k: str, gi: int) -> bool:
    """Imposta il valore selectbox solo se consentito (pre-widget o dict test)."""
    if _session_is_plain_mapping(session):
        session[sb_k] = int(gi)
        return True
    if _selectbox_widget_gia_istanziato(sb_k):
        return False
    try:
        session[sb_k] = int(gi)
        return True
    except Exception as exc:
        if "cannot be modified" in str(exc):
            return False
        raise


def seed_selectbox_da_focus_pre_widget(
    session: Any,
    analisi_id: Any,
    focus_gi: Optional[int],
    idx_options: List[int],
) -> None:
    """Chiamare **solo prima** di ``st.selectbox``: allinea key da SSOT se serve.

    - Flag click-griglia (one-shot) → forza valore da focus.
    - Key assente/invalida → seed da focus.
    Mai chiamare dopo ``st.selectbox``.
    """
    if session is None or focus_gi is None:
        return
    if focus_gi not in idx_options:
        return
    sb_k = chiave_selectbox_riga_attiva(analisi_id)
    from_rowsel = consuma_focus_da_rowsel(session, analisi_id)
    cur = session.get(sb_k)
    if from_rowsel or cur not in idx_options:
        _safe_set_selectbox_riga_attiva(session, sb_k, int(focus_gi))


def marker_sel_per_display(is_focus: bool) -> str:
    """Valore colonna ▶ in griglia (solo lettura, non checkbox/selectbox)."""
    return COL_SEL_MARKER if is_focus else COL_SEL_IDLE


def etichetta_num_riga(vis_n: int, is_focus: bool) -> str:
    """Etichetta colonna ``#``: ``3`` oppure ``▶3`` (mai vuota / None)."""
    try:
        n = int(vis_n)
    except (TypeError, ValueError):
        n = 1
    if n < 1:
        n = 1
    return f"{COL_SEL_MARKER}{n}" if is_focus else str(n)


def parse_vis_n_da_etichetta_num(val: Any) -> Optional[int]:
    """Estrae N da ``3`` / ``▶3``; None se assente o 'None'."""
    if val is None or _is_nan(val):
        return None
    s = str(val).strip()
    if not s or s.lower() in ("none", "nan", "nat"):
        return None
    for prefix in (COL_SEL_MARKER, "▶", "►", ">"):
        if s.startswith(prefix):
            s = s[len(prefix) :].strip()
            break
    try:
        n = int(s)
    except (TypeError, ValueError):
        return None
    return n if n >= 1 else None


def opzioni_select_col_num(n_righe: int) -> List[str]:
    """Opzioni SelectboxColumn ``#``: per ogni riga ``N`` e ``▶N`` (niente None)."""
    try:
        n = int(n_righe)
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        return [etichetta_num_riga(1, False), etichetta_num_riga(1, True)]
    out: List[str] = []
    for i in range(1, n + 1):
        out.append(etichetta_num_riga(i, False))
        out.append(etichetta_num_riga(i, True))
    return out


def etichette_num_per_righe_vis(
    righe_vis: List[Dict[str, Any]],
    focus_gi: Optional[int],
) -> List[Tuple[int, int, str]]:
    """
    Per ogni riga visibile: ``(global_idx, vis_n, etichetta)``.

    ``vis_n`` = posizione 1..N nell'ordine griglia; marker ▶ solo sul focus.
    """
    out: List[Tuple[int, int, str]] = []
    vis_n = 0
    for r in righe_vis or []:
        if not isinstance(r, dict):
            continue
        gi = _idx_riga_griglia(r)
        if gi is None:
            continue
        vis_n += 1
        is_focus = focus_gi is not None and int(gi) == int(focus_gi)
        out.append((int(gi), vis_n, etichetta_num_riga(vis_n, is_focus)))
    return out


def rileva_focus_gi_da_edit_col_num(
    expected: List[Tuple[int, int, str]],
    payload_records: Optional[List[Dict[str, Any]]],
) -> Optional[int]:
    """
    Se l'utente ha modificato ``#`` su una riga, ritorna quel ``global_idx``.

    Confronta etichette attese (da SSOT pre-editor) col payload: **nessun**
    cambio → ``None`` (non riscrivere il focus con valori stale dell'editor).
    """
    if not expected or not payload_records:
        return None
    exp_by_gi = {gi: label for gi, _vn, label in expected}
    order_gi = [gi for gi, _vn, _lbl in expected]
    changed: List[Tuple[int, str]] = []
    for pos, r in enumerate(payload_records):
        if not isinstance(r, dict):
            continue
        gi = _idx_riga_griglia(r)
        if gi is None and 0 <= pos < len(order_gi):
            gi = order_gi[pos]
        if gi is None or gi not in exp_by_gi:
            continue
        raw = r.get(COL_NUM)
        if raw is None or _is_nan(raw):
            continue
        got = str(raw).strip()
        if not got or got.lower() in ("none", "nan"):
            continue
        if got != str(exp_by_gi[gi]):
            changed.append((int(gi), got))
    if not changed:
        return None
    # Preferisci la riga su cui l'utente ha messo il marker ▶.
    for gi, got in reversed(changed):
        if COL_SEL_MARKER in got or got.startswith("▶") or got.startswith("►"):
            return gi
    return changed[-1][0]


def applica_focus_da_col_num(
    session: Any,
    analisi_id: Any,
    global_idx: Optional[int],
) -> Optional[int]:
    """Click griglia: solo SSOT ``codici_focus_*`` (+ flag). Niente sync selectbox qui.

    Il select «Riga attiva» si allinea **prima** di ``st.selectbox`` via
    ``seed_selectbox_da_focus_pre_widget``. Mai ``sincronizza_widget_riga_attiva``
    dal click tabella (assign post-istanza / remount → doppio click).
    """
    if session is None or global_idx is None:
        return None
    gi = imposta_focus_gi_sessione(session, analisi_id, int(global_idx))
    marca_focus_da_rowsel(session, analisi_id)
    return gi


def _session_is_plain_mapping(session: Any) -> bool:
    """True per dict di test; False per SessionState Streamlit (no write su data_editor)."""
    if session is None:
        return False
    if isinstance(session, dict):
        return True
    # SafeSessionState / SessionStateProxy: assegnare la key del data_editor
    # solleva StreamlitValueAssignmentNotAllowedError (writes_allowed=False).
    return False


def _editor_state_needs_num_cleanup(
    ed: Any,
    want_by_gi: Dict[int, str],
) -> bool:
    """True se EditingState/DataFrame ha ``#`` fuori sync rispetto all'SSOT."""
    if ed is None or not want_by_gi:
        return False
    try:
        import pandas as pd

        if isinstance(ed, pd.DataFrame):
            if COL_IDX not in ed.columns or COL_NUM not in ed.columns:
                return False
            for _, row in ed.iterrows():
                try:
                    gi = int(row[COL_IDX])
                except (TypeError, ValueError):
                    continue
                if gi not in want_by_gi:
                    continue
                cur = row[COL_NUM]
                cur_s = "" if cur is None or _is_nan(cur) else str(cur).strip()
                if cur_s != want_by_gi[gi]:
                    return True
            return False
    except Exception:
        pass
    if _payload_e_editing_state(ed):
        edited_rows = ed.get("edited_rows") or {}
        for row_changes in edited_rows.values():
            if isinstance(row_changes, dict) and COL_NUM in row_changes:
                return True
    return False


def sincronizza_num_in_data_editor(
    session: Any,
    editor_key: str,
    expected: List[Tuple[int, int, str]],
) -> bool:
    """
    Allinea colonna ``#`` allo SSOT **senza** assegnare ``session[editor_key]`` su Streamlit.

    Su Streamlit 1.51 ``st.data_editor`` ha ``writes_allowed=False``: scrivere la key
    provoca ``StreamlitValueAssignmentNotAllowedError`` (mascherato dalla dashboard).
    Il marker ``▶N`` deve arrivare dal DataFrame passato a ``st.data_editor``.
    Se restano delta ``#`` nello stato widget → ``pop`` (remount), non assign.
    Su dict di test resta la mutazione in-place (compat unit test).
    """
    if not editor_key or session is None or not expected:
        return False
    want_by_gi = {gi: label for gi, _vn, label in expected}
    ed = session.get(editor_key)
    if ed is None:
        return False

    if not _session_is_plain_mapping(session):
        if _editor_state_needs_num_cleanup(ed, want_by_gi):
            session.pop(editor_key, None)
            return True
        return False

    try:
        import pandas as pd

        if isinstance(ed, pd.DataFrame):
            if COL_IDX not in ed.columns or COL_NUM not in ed.columns:
                return False
            ed = ed.copy()
            changed = False
            for i, row in ed.iterrows():
                try:
                    gi = int(row[COL_IDX])
                except (TypeError, ValueError):
                    continue
                if gi not in want_by_gi:
                    continue
                want = want_by_gi[gi]
                cur = row[COL_NUM]
                cur_s = "" if cur is None or _is_nan(cur) else str(cur).strip()
                if cur_s != want:
                    ed.at[i, COL_NUM] = want
                    changed = True
            if changed:
                session[editor_key] = ed
            return changed
    except Exception:
        pass
    if _payload_e_editing_state(ed):
        edited_rows = dict(ed.get("edited_rows") or {})
        changed = False
        for row_id, row_changes in list(edited_rows.items()):
            if not isinstance(row_changes, dict) or COL_NUM not in row_changes:
                continue
            new_changes = dict(row_changes)
            new_changes.pop(COL_NUM, None)
            if new_changes:
                edited_rows[row_id] = new_changes
            else:
                edited_rows.pop(row_id, None)
            changed = True
        if changed:
            new_ed = dict(ed)
            new_ed["edited_rows"] = edited_rows
            session[editor_key] = new_ed
        return changed
    return False


def focus_gi_da_selezione_righe(
    rows_selected: Any,
    order_gi: List[int],
) -> Optional[int]:
    """
    Da ``st.dataframe(..., selection_mode="single-row")``: indice riga UI → ``_idx``.

    ``rows_selected`` = lista/tupla di indici 0-based come in ``event.selection.rows``.
    """
    if not order_gi:
        return None
    try:
        if rows_selected is None:
            return None
        if hasattr(rows_selected, "__iter__") and not isinstance(
            rows_selected, (str, bytes)
        ):
            seq = list(rows_selected)
        else:
            seq = [rows_selected]
        if not seq:
            return None
        pos = int(seq[0])
    except (TypeError, ValueError, IndexError):
        return None
    if pos < 0 or pos >= len(order_gi):
        return None
    try:
        return int(order_gi[pos])
    except (TypeError, ValueError):
        return None


def chiave_rowsel_nonce_codici(analisi_id: Any) -> str:
    """Nonce remount per ``st.dataframe`` rowsel (mai scrivere la key widget)."""
    return f"griglia_codici_rowsel_nonce_{analisi_id}"


def chiave_rowsel_codici(analisi_id: Any, session: Any = None) -> str:
    """Key widget ``st.dataframe`` click-riga → focus (unica griglia visibile).

    Include nonce se ``session`` è passato: ``griglia_codici_rowsel_{id}_{nonce}``.
    Senza session: chiave legacy senza nonce (solo clear / grep).
    """
    if session is None:
        return f"griglia_codici_rowsel_{analisi_id}"
    try:
        nonce = int(session.get(chiave_rowsel_nonce_codici(analisi_id), 0) or 0)
    except (TypeError, ValueError):
        nonce = 0
    return f"griglia_codici_rowsel_{analisi_id}_{nonce}"


def invalida_rowsel_codici(session: Any, analisi_id: Any) -> None:
    """Remount selection: ``pop`` key corrente/legacy + bump nonce. Mai assign."""
    if session is None:
        return
    cur = chiave_rowsel_codici(analisi_id, session)
    session.pop(cur, None)
    # Legacy pre-nonce e eventuali residui.
    session.pop(f"griglia_codici_rowsel_{analisi_id}", None)
    nk = chiave_rowsel_nonce_codici(analisi_id)
    try:
        cur_n = int(session.get(nk, 0) or 0)
    except (TypeError, ValueError):
        cur_n = 0
    session[nk] = cur_n + 1


def _riga_ha_marker_sel(v: Any) -> bool:
    """True se Sel è marker ▶ o legacy checkbox True (idle · / '' non contano)."""
    if isinstance(v, str):
        s = v.strip()
        if s in (COL_SEL_IDLE, "", "·", "-", "—"):
            return False
        if s in (COL_SEL_MARKER, "▶", "►", ">"):
            return True
    return _casella_spuntata(v)


def righe_con_marker_focus(
    righe: List[Dict[str, Any]],
    global_idx: Optional[int],
) -> List[Dict[str, Any]]:
    """Imposta ``COL_SEL`` come marker ▶ sulla sola riga focus (``_idx``)."""
    out: List[Dict[str, Any]] = []
    for r in righe or []:
        if not isinstance(r, dict):
            continue
        row = dict(r)
        gi = _idx_riga_griglia(row)
        row[COL_SEL] = marker_sel_per_display(
            global_idx is not None and gi == global_idx
        )
        out.append(row)
    return out


def marca_eliminazione_solo_focus(
    righe: List[Dict[str, Any]],
    focus_gi: Optional[int],
) -> List[Dict[str, Any]]:
    """Spunta ``Elimina`` **solo** sulla riga focus; spegne tutte le altre."""
    out: List[Dict[str, Any]] = []
    for r in righe or []:
        if not isinstance(r, dict):
            continue
        row = dict(r)
        gi = _idx_riga_griglia(row)
        row[COL_ELIMINA] = bool(focus_gi is not None and gi == focus_gi)
        out.append(row)
    return out


def normalizza_eliminazioni_a_focus(
    righe: List[Dict[str, Any]],
    focus_gi: Optional[int],
) -> Tuple[List[Dict[str, Any]], List[int]]:
    """
    Decide quali ``_idx`` eliminare in modo sicuro (no mass-delete da fantasma).

    - Nessuna spunta → nessuno.
    - Focus spuntato (anche con multi fantasma) → **solo focus**.
    - Una sola spunta non-focus → quella (checkbox intenzionale).
    - Più spunte senza focus tra esse → **nessuna**.
    """
    marked: List[int] = []
    seen: set = set()
    for r in righe or []:
        if not isinstance(r, dict) or not _casella_spuntata(r.get(COL_ELIMINA)):
            continue
        gi = _idx_riga_griglia(r)
        if gi is None or gi in seen:
            continue
        seen.add(gi)
        marked.append(gi)

    base = [dict(r) for r in (righe or []) if isinstance(r, dict)]
    if not marked:
        return base, []

    if focus_gi is not None and focus_gi in marked:
        target = [int(focus_gi)]
    elif len(marked) == 1:
        target = [marked[0]]
    else:
        target = []

    target_set = set(target)
    out: List[Dict[str, Any]] = []
    for row in base:
        r = dict(row)
        gi = _idx_riga_griglia(r)
        r[COL_ELIMINA] = gi in target_set
        out.append(r)
    return out, target


def indici_selezionati_da_righe_griglia(
    righe: Optional[List[Dict[str, Any]]],
) -> List[int]:
    """Tutti gli ``_idx`` con marker ▶ / Sel attivo (ordine in ``righe``)."""
    out: List[int] = []
    seen: set = set()
    for r in righe or []:
        if not isinstance(r, dict):
            continue
        if not _riga_ha_marker_sel(r.get(COL_SEL)):
            continue
        gi = _idx_riga_griglia(r)
        if gi is None or gi < 0 or gi in seen:
            continue
        seen.add(gi)
        out.append(gi)
    return out


def _norm_set_gi(raw: Any) -> set:
    out: set = set()
    if raw is None:
        return out
    if isinstance(raw, (list, tuple, set, frozenset)):
        seq = raw
    else:
        seq = [raw]
    for x in seq:
        try:
            out.add(int(x))
        except (TypeError, ValueError):
            continue
    return out


def indice_selezionato_da_righe_griglia(
    righe: Optional[List[Dict[str, Any]]],
    *,
    prev_gi: Optional[int] = None,
    prev_set: Optional[Any] = None,
) -> Optional[int]:
    """
    ``_idx`` focus ▶ Sel (comportamento radio).

    Con una sola spunta → quella. Con più spunte (CheckboxColumn multi-check):
    1. preferisce indici **nuovi** rispetto a ``prev_set`` (click hip con omero già attivo);
    2. altrimenti tiene ``prev_gi`` se ancora spuntato (evita focus su Sel fantasma);
    3. altrimenti l'ultima in elenco (non la prima: bug hip → omero in cima).
    """
    selected = indici_selezionati_da_righe_griglia(righe)
    if not selected:
        return None
    if len(selected) == 1:
        return selected[0]

    prev_ids = _norm_set_gi(prev_set)
    if prev_gi is not None:
        try:
            prev_ids.add(int(prev_gi))
        except (TypeError, ValueError):
            pass

    added = [g for g in selected if g not in prev_ids]
    if added:
        return added[-1]

    if prev_gi is not None:
        try:
            prev_i = int(prev_gi)
        except (TypeError, ValueError):
            prev_i = None
        if prev_i is not None and prev_i in selected:
            return prev_i

    return selected[-1]


def applica_selezione_unica_su_righe(
    righe: List[Dict[str, Any]],
    global_idx: Optional[int],
) -> List[Dict[str, Any]]:
    """Una sola riga con marker ▶ (match su ``_idx``); le altre vuote."""
    return righe_con_marker_focus(righe, global_idx)


def sincronizza_sel_in_data_editor(
    session: Any,
    editor_key: str,
    global_idx: Optional[int],
) -> bool:
    """
    Allinea marker Sel interno / pulisce delta legacy.

    Su Streamlit: niente assign su ``session[editor_key]`` (data_editor read-only);
    se lo stato è sporco (bool multi / delta Sel) → ``pop`` remount.
    Su dict di test: mutazione in-place come prima.
    """
    if not editor_key or session is None:
        return False
    ed = session.get(editor_key)
    if ed is None:
        return False

    def _needs_sel_cleanup(payload: Any) -> bool:
        try:
            import pandas as pd

            if isinstance(payload, pd.DataFrame):
                if COL_SEL not in payload.columns:
                    return False
                if payload[COL_SEL].dtype == bool:
                    return True
                if COL_IDX not in payload.columns:
                    return False
                for _, row in payload.iterrows():
                    try:
                        gi = int(row[COL_IDX])
                    except (TypeError, ValueError):
                        continue
                    want = marker_sel_per_display(
                        global_idx is not None and gi == int(global_idx)
                    )
                    cur = marker_sel_per_display(_riga_ha_marker_sel(row[COL_SEL]))
                    if cur != want:
                        return True
                return False
        except Exception:
            pass
        if _payload_e_editing_state(payload):
            for row_changes in (payload.get("edited_rows") or {}).values():
                if isinstance(row_changes, dict) and COL_SEL in row_changes:
                    return True
        return False

    if not _session_is_plain_mapping(session):
        if _needs_sel_cleanup(ed):
            session.pop(editor_key, None)
            return True
        return False

    try:
        import pandas as pd

        if isinstance(ed, pd.DataFrame):
            if COL_IDX not in ed.columns or COL_SEL not in ed.columns:
                return False
            ed = ed.copy()
            try:
                idx_series = ed[COL_IDX].map(
                    lambda x: int(x) if x is not None and not _is_nan(x) else None
                )
            except Exception:
                return False
            if global_idx is None:
                want = pd.Series([marker_sel_per_display(False)] * len(ed), index=ed.index)
            else:
                target = int(global_idx)
                want = idx_series.map(
                    lambda g: marker_sel_per_display(g == target)
                )
            cur = ed[COL_SEL].map(
                lambda v: marker_sel_per_display(_riga_ha_marker_sel(v))
            )
            if bool((cur != want).any()) or ed[COL_SEL].dtype == bool:
                ed[COL_SEL] = want.astype(str)
                session[editor_key] = ed
                return True
            return False
    except Exception:
        pass
    if _payload_e_editing_state(ed):
        # EditingState: togli delta Sel (focus non passa dall'editor).
        edited_rows = dict(ed.get("edited_rows") or {})
        changed = False
        for row_id, row_changes in list(edited_rows.items()):
            if not isinstance(row_changes, dict) or COL_SEL not in row_changes:
                continue
            new_changes = dict(row_changes)
            new_changes.pop(COL_SEL, None)
            if new_changes:
                edited_rows[row_id] = new_changes
            else:
                edited_rows.pop(row_id, None)
            changed = True
        if changed:
            new_ed = dict(ed)
            new_ed["edited_rows"] = edited_rows
            session[editor_key] = new_ed
        return changed
    return False


def applica_selezione_unica_sessione(
    session: Any,
    analisi_id: Any,
    righe: List[Dict[str, Any]],
    global_idx: Optional[int],
    *,
    invalida_editor: bool = False,
) -> List[Dict[str, Any]]:
    """Focus SSOT su bozza + marker ▶; opzionale remount editor se legacy checkbox."""
    uniq = applica_selezione_unica_su_righe(righe, global_idx)
    if session is not None:
        bozza_k = f"griglia_bozza_{analisi_id}"
        ed_k = f"griglia_codici_editor_{analisi_id}"
        session[bozza_k] = uniq
        if invalida_editor:
            session.pop(ed_k, None)
        else:
            sincronizza_sel_in_data_editor(session, ed_k, global_idx)
        imposta_focus_gi_sessione(session, analisi_id, global_idx)
    return uniq


def prepara_selezione_unica_pre_data_editor(
    session: Any,
    analisi_id: Any,
    righe: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], bool]:
    """
    Allinea marker interno ▶ alla SSOT ``codici_focus_*`` **prima** di ``st.data_editor``.

    Il focus non si deduce più da Sel multi/checkbox: resta la sessione.
    ``invalida_editor`` solo se c'erano residui bool/multi legacy da ripulire.
    """
    selected = indici_selezionati_da_righe_griglia(righe)
    prev_gi = focus_gi_da_sessione(session, analisi_id)

    idx_presenti: set = set()
    for r in righe or []:
        gi = _idx_riga_griglia(r) if isinstance(r, dict) else None
        if gi is not None:
            idx_presenti.add(gi)

    if prev_gi is not None and prev_gi in idx_presenti:
        focus = prev_gi
    elif prev_gi is not None and idx_presenti:
        # Focus fuori range (post-elimina): primo _idx ancora presente.
        focus = sorted(idx_presenti)[0]
    else:
        focus = None

    had_multi = len(selected) > 1
    restore_or_mismatch = bool(
        had_multi
        or any(isinstance(r.get(COL_SEL), bool) for r in (righe or []) if isinstance(r, dict))
    )
    uniq = applica_selezione_unica_sessione(
        session,
        analisi_id,
        righe,
        focus,
        # Non remount per solo allineamento marker: evita reset focus/selectbox.
        invalida_editor=restore_or_mismatch,
    )
    return uniq, restore_or_mismatch

def _riga_ha_edit_contenuto_non_sel(pre: Dict[str, Any], post: Dict[str, Any]) -> bool:
    """True se codice/motivo/VAS/… sono cambiati (non solo ▶ Sel)."""
    for k in (
        COL_CODICE,
        COL_MOTIVAZIONE,
        COL_DESCRIZIONE,
        COL_VAS,
        COL_CONFERMA,
        COL_ELIMINA,
        COL_TIPO,
        COL_RUOLO,
    ):
        if k in (COL_CONFERMA, COL_ELIMINA):
            if bool(_casella_spuntata(pre.get(k))) != bool(_casella_spuntata(post.get(k))):
                return True
            continue
        if k == COL_VAS:
            try:
                pv, qv = pre.get(k), post.get(k)
                if pv is None and qv is None:
                    continue
                if pv is not None and qv is not None:
                    if int(round(float(pv))) == int(round(float(qv))):
                        continue
            except (TypeError, ValueError):
                pass
        if _s(pre.get(k)) != _s(post.get(k)):
            return True
    return False


def indice_selezionato_dopo_merge_editor(
    righe_pre: Optional[List[Dict[str, Any]]],
    righe_post: Optional[List[Dict[str, Any]]],
    *,
    prev_gi: Optional[int] = None,
    prev_set: Optional[Any] = None,
) -> Optional[int]:
    """
    Focus ▶ Sel dopo merge payload ``data_editor``.

    Se c'è multi-Sel **e** è cambiato un campo non-Sel (Motivazione/VAS/…), le Sel
    extra sono fantasma post-modifica → tieni ``prev_gi`` se ancora spuntato.
    Se cambia solo Sel (click), resta il comportamento radio (preferisci la nuova).
    """
    selected = indici_selezionati_da_righe_griglia(righe_post)
    if not selected:
        return None
    if len(selected) == 1:
        return selected[0]

    content_edit = False
    if righe_pre:
        by_pre: Dict[int, Dict[str, Any]] = {}
        for r in righe_pre:
            if not isinstance(r, dict):
                continue
            gi = _idx_riga_griglia(r)
            if gi is not None:
                by_pre[gi] = r
        for r in righe_post or []:
            if not isinstance(r, dict):
                continue
            gi = _idx_riga_griglia(r)
            if gi is None:
                continue
            pre = by_pre.get(gi)
            if pre is not None and _riga_ha_edit_contenuto_non_sel(pre, r):
                content_edit = True
                break

    if content_edit and prev_gi is not None:
        try:
            prev_i = int(prev_gi)
        except (TypeError, ValueError):
            prev_i = None
        if prev_i is not None and prev_i in selected:
            return prev_i

    return indice_selezionato_da_righe_griglia(
        righe_post, prev_gi=prev_gi, prev_set=prev_set
    )


def applica_focus_riga_ui(
    session: Any,
    analisi_id: Any,
    righe: List[Dict[str, Any]],
    global_idx: Optional[int],
    *,
    idx_options: Optional[List[int]] = None,
) -> List[Dict[str, Any]]:
    """
    Focus riga programmatico (SSOT ``codici_focus_*`` + select «Riga attiva»).

    Usato dopo elimina / init — non dalla griglia a ogni render.
    """
    uniq = applica_selezione_unica_sessione(
        session,
        analisi_id,
        righe,
        global_idx,
        invalida_editor=False,
    )
    if session is not None:
        sincronizza_widget_riga_attiva(session, analisi_id, global_idx)
        # Legacy keys (pulizia) — non devono più guidare il focus.
        session.pop(f"griglia_riga_selectbox_{analisi_id}", None)
        session.pop(f"griglia_riga_pos_{analisi_id}", None)
        if global_idx is not None and idx_options:
            gi = int(global_idx)
            if gi in idx_options:
                session[f"griglia_riga_pos_{analisi_id}"] = idx_options.index(gi)
    return uniq


def risolvi_focus_gi_dopo_edit_griglia(
    session: Any,
    analisi_id: Any,
    righe_pre_merge: Optional[List[Dict[str, Any]]],
    righe_edit_live: Optional[List[Dict[str, Any]]],
    idx_presenti: Optional[Any] = None,
) -> Optional[int]:
    """
    Dopo ``st.data_editor``: **non** cambiare focus da marker Sel.

    La griglia non seleziona righe; resta solo ``codici_focus_*`` se ancora presente.
    """
    del righe_pre_merge, righe_edit_live  # API compat; non usati come driver focus
    presenti: set = set()
    if idx_presenti is not None:
        for x in idx_presenti:
            try:
                presenti.add(int(x))
            except (TypeError, ValueError):
                continue

    prev_gi = focus_gi_da_sessione(session, analisi_id)
    if prev_gi is not None and (not presenti or prev_gi in presenti):
        return int(prev_gi)
    if prev_gi is not None and presenti:
        return clamp_focus_codici(prev_gi, max(presenti) + 1 if presenti else 0)
    return None


def sincronizza_pos_riga_da_selezione_griglia(
    session: Any,
    analisi_id: Any,
    righe: List[Dict[str, Any]],
    idx_options: List[int],
    *,
    righe_pre_merge: Optional[List[Dict[str, Any]]] = None,
) -> Optional[int]:
    """
    Allinea widget «Riga attiva» al focus SSOT (senza promuovere da Sel).

    ``righe`` / ``righe_pre_merge`` restano in firma per compat test; non guidano focus.
    """
    del righe, righe_pre_merge
    if session is None or not idx_options:
        return None
    opt_set = set(idx_options)
    gi = focus_gi_da_sessione(session, analisi_id)
    set_k = chiave_set_selezione_griglia(analisi_id)
    if gi is None or gi not in opt_set:
        session[set_k] = [gi] if gi is not None else []
        return None
    # Compat legacy pos (test); il widget vero è ``codici_riga_attiva_*``.
    pos_k = f"griglia_riga_pos_{analisi_id}"
    try:
        pos = idx_options.index(gi)
    except ValueError:
        return None
    session[pos_k] = pos
    sincronizza_widget_riga_attiva(session, analisi_id, gi)
    # Legacy mirror (test che leggono ancora la vecchia chiave)
    session[f"griglia_riga_selectbox_{analisi_id}"] = gi
    imposta_focus_gi_sessione(session, analisi_id, gi)
    return gi


def riga_bozza_da_voce_nuova(
    voce: Dict[str, Any],
    *,
    problemi_clinici: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """Riga griglia senza ``_idx`` per una voce appena aggiunta (bozza pre-salvataggio)."""
    c = dict(voce) if isinstance(voce, dict) else {}
    tmp = codici_a_righe_griglia([c], problemi_clinici)
    if not tmp:
        return {
            COL_IDX: None,
            COL_CODICE: codice_str(c),
            COL_DESCRIZIONE: _s(c.get("condizione")),
            COL_MOTIVAZIONE: _motivazione_griglia(c),
            COL_TIPO: _s(c.get("tipo")).lower() if _s(c.get("tipo")).lower() in ("attuale", "pregresso") else "attuale",
            COL_VAS: _vas_int(c),
            COL_CONFERMA: False,
            COL_ELIMINA: False,
            COL_SEL: COL_SEL_IDLE,
            COL_STATO: etichetta_stato(STATO_DA_VERIFICARE),
        }
    row = dict(tmp[0])
    row[COL_IDX] = None
    row[COL_SEL] = COL_SEL_IDLE
    row[COL_ELIMINA] = False
    row[COL_CONFERMA] = False
    return row


def stima_tipo_ambito_da_ricerca(termine: str, descrizione: str = "") -> str:
    """Suggerisce P2/pregresso per fratture/history tipiche (scafoide, trauma remoto)."""
    blob = f"{termine or ''} {descrizione or ''}".lower()
    if re.search(
        r"\b(history|pregress|remote|old\s+fracture|fracture\s+of|"
        r"frattur|trauma\s+cran|commozion|artroplast|protesi|"
        r"scaphoid|scafoide|ipertension|diabetes|diabete)\b",
        blob,
        flags=re.I,
    ):
        return "pregresso"
    return "attuale"


def meta_filtro_blocco(filtro: str) -> Optional[Dict[str, Any]]:
    if filtro == FILTRO_TUTTI:
        return {"key": FILTRO_TUTTI, "label": "Tutti i blocchi", "color": "#888888"}
    for meta in BLOCCHI_FILTRO_GRIGLIA:
        if meta["key"] == filtro:
            return meta
    return None


def codici_a_righe_griglia(
    codici: List[Dict[str, Any]],
    problemi_clinici: Optional[List[Any]] = None,
) -> List[Dict[str, Any]]:
    """Righe per ``st.data_editor`` (ordine blocco P1→P2→P3, poi triage). ``_idx`` = indice originale."""
    from core.codici_ui_blocchi import problemi_by_n

    pb = problemi_by_n(problemi_clinici or [])
    righe: List[Dict[str, Any]] = []
    for idx, c in enumerate(codici or []):
        if not isinstance(c, dict):
            continue
        blocco_ord, blocco_lbl, blocco_fk = _resolve_blocco_griglia(c, pb)
        # Strato P1/P2/P3 in cella Tipo. Non toccare marker asse «ICF».
        _tipo = _s(c.get("tipo")).lower()
        if _tipo == "icf":
            tipo_cell = None
        else:
            tipo_cell = strato_operatore_da_voce(c)
        try:
            from core.codici_anchor_evolutivi import etichetta_origine_codice

            origine = etichetta_origine_codice(c)
        except Exception:
            origine = ""
        if blocco_fk == FILTRO_P1:
            try:
                from core.strati_clinici import annota_socrates_su_voce_p1

                soc = annota_socrates_su_voce_p1(c).get("socrates_label") or ""
                if soc:
                    origine = f"{origine} · {soc}".strip(" ·") if origine else soc
            except Exception:
                pass
        try:
            from core.percorso_clinico_profilo import (
                RUOLO_SINTOMO_RISOLTO,
                etichetta_ruolo_percorso,
            )

            _ruolo_key = _s(c.get("ruolo_percorso"))
            if (
                not _ruolo_key
                and _s(c.get("stato_clinico_voce")).lower() == "risolto"
            ):
                _ruolo_key = RUOLO_SINTOMO_RISOLTO
            ruolo_lbl = etichetta_ruolo_percorso(_ruolo_key)
        except Exception:
            ruolo_lbl = str(c.get("ruolo_percorso") or "") or "—"
        if ruolo_lbl not in _RUOLO_LABEL_TO_KEY and ruolo_lbl != "—":
            ruolo_lbl = "🎯 Motivo centrale"
        if ruolo_lbl == "—":
            ruolo_lbl = "🎯 Motivo centrale"
        righe.append(
            {
                COL_IDX: idx,
                COL_BLOCCO: blocco_lbl,
                COL_ORIGINE: origine,
                COL_RUOLO: ruolo_lbl,
                COL_STATO: etichetta_stato(stato_triage(c)),
                COL_ASSE: asse_codice(c),
                COL_CODICE: codice_str(c),
                COL_MOTIVAZIONE: _motivazione_griglia(c),
                COL_DESCRIZIONE: _descrizione_griglia(c),
                COL_TIPO: tipo_cell,
                COL_VAS: _vas_int(c),
                COL_CONFERMA: is_confermato(c),
                COL_ELIMINA: False,
                COL_SEL: COL_SEL_IDLE,
                COL_BLOCCO_FILTRO: blocco_fk,
                "_blocco_ord": blocco_ord,
            }
        )
    righe.sort(
        key=lambda r: (
            r.get("_blocco_ord", _BLOCCO_P2_MORB),
            _ORDINE_TRIAGE.get(_stato_da_etichetta(r.get(COL_STATO)), 1),
            r.get(COL_IDX, 0),
        )
    )
    for r in righe:
        r.pop("_blocco_ord", None)
    return righe


def _stato_da_etichetta(et: Any) -> str:
    for k, v in _ETICHETTE.items():
        if v == et:
            return k
    return STATO_AUTO


def marca_confermato(c: Dict[str, Any]) -> None:
    c["confermato_umano"] = True
    c["stato_pipeline"] = "confermato_umano"


def _set_codice(base: Dict[str, Any], code: str) -> None:
    """Scrive il codice rispettando l'asse della voce (ICF/OSICS/ICD)."""
    code = _s(code)
    base["codice"] = code
    asse = asse_codice(base)
    if asse == "ICF":
        base["codice_icf"] = code
    elif asse == "OSICS":
        base["codice_osics"] = code
    else:
        base["codice_icd11"] = code


def conferma_tutti_automatici(
    codici: List[Dict[str, Any]],
    soap: Any = None,
    *,
    soap_storico: Any = None,
    codici_storico: Any = None,
) -> tuple[List[Dict[str, Any]], List[str]]:
    """Conferma le voci automatiche con codice valido; richiede evidenza S/O (o storico) se ``soap`` è fornito."""
    out: List[Dict[str, Any]] = []
    errori: List[str] = []
    for c in codici or []:
        if not isinstance(c, dict):
            out.append(c)
            continue
        c2 = dict(c)
        if stato_triage(c2) == STATO_AUTO:
            if soap is not None:
                try:
                    from core.codici_sync_soap_s_o import (
                        messaggio_regola_so_prima_codici,
                        voce_ha_evidenza_per_conferma,
                    )

                    if not voce_ha_evidenza_per_conferma(
                        soap,
                        c2,
                        soap_storico=soap_storico,
                        codici_storico=codici_storico,
                    ):
                        label = str(c2.get("condizione") or c2.get("codice") or "voce").strip()
                        errori.append(f"**{label}**: {messaggio_regola_so_prima_codici(soap, c2)}")
                        out.append(c2)
                        continue
                except Exception:
                    pass
            marca_confermato(c2)
        out.append(c2)
    return out, errori


def _applica_campi_riga_griglia(base: Dict[str, Any], r: Dict[str, Any]) -> Dict[str, Any]:
    """Applica i campi editabili in griglia a una copia della voce."""
    out = dict(base)
    code = _s(r.get(COL_CODICE))
    if code:
        _set_codice(out, code)
    mot = _s(r.get(COL_MOTIVAZIONE))
    if mot:
        out["motivazione"] = mot
    desc = _s(r.get(COL_DESCRIZIONE))
    if desc:
        out["condizione"] = desc
        out["termine_who_operatore"] = desc
    _marca_focus_dopo_edit_griglia(out, base, r)
    tipo = _s(r.get(COL_TIPO)).lower()
    if tipo in (
        "attuale",
        "pregresso",
        "valutazione_o",
        "p3",
        "p3_valutazione_o",
        "esame",
    ):
        out = imposta_blocco_operatore_su_nuova_riga(out, tipo=tipo)
    vas = r.get(COL_VAS)
    if vas is not None and not _is_nan(vas):
        try:
            out["vas_condizione"] = int(round(float(vas)))
        except (TypeError, ValueError):
            pass
    if _casella_spuntata(r.get(COL_CONFERMA)):
        marca_confermato(out)
    elif COL_CONFERMA in r and not _casella_spuntata(r.get(COL_CONFERMA)):
        if is_confermato(out):
            out["confermato_umano"] = False
            out["stato_pipeline"] = "da_verificare_operatore"
    ruolo_lbl = _s(r.get(COL_RUOLO))
    if ruolo_lbl in _RUOLO_LABEL_TO_KEY:
        out = imposta_ruolo_percorso_su_riga(out, _RUOLO_LABEL_TO_KEY[ruolo_lbl])
    elif ruolo_lbl in (
        "motivo_centrale",
        "novita_in_trattamento",
        "episodio_isolato",
        "baseline",
        "ex_motivo_archivio",
        "sintomo_risolto",
    ):
        out = imposta_ruolo_percorso_su_riga(out, ruolo_lbl)
    return out


def _riga_griglia_vuota(c: Dict[str, Any]) -> bool:
    return not _s(c.get("codice")) and not _s(c.get("condizione"))


def applica_modifiche_griglia(
    codici_orig: List[Dict[str, Any]],
    righe: List[Dict[str, Any]],
    *,
    parziale: bool = False,
    applica_elimina: bool = True,
) -> List[Dict[str, Any]]:
    """Ricostruisce la lista codici dalle righe editate (modifica/conferma/elimina/aggiunta).

    Conserva tutti i campi nascosti della voce originale (``_idx``), applica solo i
    campi esposti in griglia. Righe senza ``_idx`` valido = **nuove** voci operatore.

    Con ``parziale=True`` (filtro blocco attivo) le righe non presenti in ``righe`` restano
    invariate; le eliminazioni e le modifiche si applicano solo agli indici toccati.

    ``applica_elimina=False``: ignora ``COL_ELIMINA`` (bozza live / preview senza
    accorciare la lista e sfasare gli ``_idx``).
    """
    orig = [c for c in (codici_orig or []) if isinstance(c, dict)]
    if not parziale:
        out: List[Dict[str, Any]] = []
        for r in righe or []:
            if not isinstance(r, dict):
                continue
            if applica_elimina and _casella_spuntata(r.get(COL_ELIMINA)):
                continue
            idx = r.get(COL_IDX)
            if idx is not None and not _is_nan(idx):
                try:
                    i = int(idx)
                except (TypeError, ValueError):
                    i = -1
                base = dict(orig[i]) if 0 <= i < len(orig) else _nuova_voce()
            else:
                base = _nuova_voce()
            base = _applica_campi_riga_griglia(base, r)
            if _riga_griglia_vuota(base):
                continue
            out.append(base)
        return out

    eliminati: set[int] = set()
    aggiornati: Dict[int, Dict[str, Any]] = {}
    nuove: List[Dict[str, Any]] = []
    for r in righe or []:
        if not isinstance(r, dict):
            continue
        idx = r.get(COL_IDX)
        if applica_elimina and _casella_spuntata(r.get(COL_ELIMINA)):
            if idx is not None and not _is_nan(idx):
                try:
                    eliminati.add(int(idx))
                except (TypeError, ValueError):
                    pass
            continue
        if idx is not None and not _is_nan(idx):
            try:
                i = int(idx)
            except (TypeError, ValueError):
                i = -1
            base = dict(orig[i]) if 0 <= i < len(orig) else _nuova_voce()
            base = _applica_campi_riga_griglia(base, r)
            if _riga_griglia_vuota(base):
                if 0 <= i < len(orig):
                    eliminati.add(i)
                continue
            aggiornati[i] = base
        else:
            base = _applica_campi_riga_griglia(_nuova_voce(), r)
            if not _riga_griglia_vuota(base):
                nuove.append(base)

    out = []
    for i, c in enumerate(orig):
        if i in eliminati:
            continue
        out.append(aggiornati.get(i, dict(c)))
    out.extend(nuove)
    return out


def _nuova_voce() -> Dict[str, Any]:
    return {
        "sezione_ui": "codici_soap",
        "origine_codifica": "operatore_griglia",
        "fonte_codifica": "operatore",
        "tipo": "attuale",
        "stato_temporale": "nuovo",
        "origine_continuita": "nuovo_seduta",
        "confermato_umano": False,
        "stato_pipeline": "da_verificare_operatore",
        "stato_rilevazione": "👤 Operatore",
    }


def valida_codici_modificati_griglia(
    orig: List[Dict[str, Any]],
    nuovi: List[Dict[str, Any]],
    *,
    sportiva: bool = False,
    usa_who: bool = False,
    api_key: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Per codici editati in griglia: risolve descrizione ufficiale (locale → WHO).

    Se il codice non risolve, la riga resta con codice digitato e ``stato_pipeline``
    ``da_verificare_operatore`` (salvo già confermata dall'operatore).
    """
    orig_by_idx = {i: c for i, c in enumerate(orig) if isinstance(c, dict)}
    out: List[Dict[str, Any]] = []
    for i, c in enumerate(nuovi):
        if not isinstance(c, dict):
            continue
        row = dict(c)
        if asse_codice(row) == "ICF":
            out.append(row)
            continue
        code = codice_str(row)
        if not code or code.upper() in _CODICI_VUOTI:
            if not is_confermato(row):
                row["stato_pipeline"] = "da_verificare_operatore"
            out.append(row)
            continue
        prev = orig_by_idx.get(i) or {}
        code_changed = codice_str(prev).upper() != code.upper()
        needs_desc = not _s(row.get("descrizione_codice")) or code_changed
        if not needs_desc:
            out.append(row)
            continue
        resolved = None
        try:
            if sportiva:
                from core.codici_selezione_da_soap import risolvi_codice_osics

                resolved = risolvi_codice_osics(
                    _s(row.get("condizione")) or code,
                    tipo=_s(row.get("tipo")) or "attuale",
                    vas=row.get("vas_condizione"),
                )
            else:
                from core.codici_selezione_da_soap import risolvi_codice_icd

                resolved = risolvi_codice_icd(
                    _s(row.get("condizione")) or code,
                    tipo=_s(row.get("tipo")) or "attuale",
                    vas=row.get("vas_condizione"),
                    contesto=_s(row.get("condizione")),
                    usa_who=usa_who,
                    api_key=api_key,
                )
        except Exception:
            resolved = None
        if resolved and str(resolved.get("codice") or "").strip():
            rc = str(resolved.get("codice")).strip()
            _set_codice(row, rc)
            if resolved.get("descrizione_codice"):
                row["descrizione_codice"] = resolved["descrizione_codice"]
            fonte = str(resolved.get("fonte_codifica") or "")
            if fonte == "who_api":
                row["verificato_who"] = True
            elif fonte == "tabella_icd_locale":
                row["verificato_lookup_locale"] = True
        elif not is_confermato(row):
            row["stato_pipeline"] = "da_verificare_operatore"
        out.append(row)
    return out
