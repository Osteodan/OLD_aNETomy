# -*- coding: utf-8 -*-
"""
Modello longitudinale Step 1: primo colloquio = cartella; follow-up = delta su baseline.

Usato da prompt, post-process e compilazione SOAP per allineare array e sezioni.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

ESTRATTO_ARRAY_KEYS = (
    "sintomi_attuali",
    "sintomi_invariati_rispetto_baseline",
    "evoluzione_rispetto_seduta_precedente",
    "storia_recente_problema_attuale",
    "anamnesi_patologica_remota",
    "farmaci_comorbidita_fattori_rischio",
    "esami_referti_citati",
    "reperti_obiettivi_terapista",
    "piano_esplicito",
    "fattori_aggravanti",
    "fattori_allevianti",
)


def modalita_step1_da_contesto(*, evolutiva: bool) -> str:
    return "evolutiva" if evolutiva else "primo"


def ha_analisi_precedente(
    *,
    db: Any = None,
    analisi_model: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
) -> bool:
    """True se esiste almeno un colloquio analizzato prima del corrente (LTR-1 gate)."""
    if not paziente_id:
        return False
    pid = str(paziente_id).strip()
    if not pid:
        return False
    if db is None and analisi_model is not None:
        db = getattr(analisi_model, "db", None)
    try:
        from reingegnerizzazione_v2.ui.analysis_params import (
            conta_colloqui_analizzati_precedenti,
        )

        if db and conta_colloqui_analizzati_precedenti(db, pid, colloquio_id) > 0:
            return True
    except Exception:
        pass
    if analisi_model and colloquio_id is not None:
        try:
            fn = getattr(analisi_model, "get_ultima_analisi_precedente", None)
            if callable(fn) and fn(pid, colloquio_id):
                return True
        except Exception:
            pass
    return False


def risolvi_modalita_step1_ltr1(
    *,
    db: Any = None,
    analisi_model: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
    contesto_label: str = "",
) -> str:
    """
    Regola unica Step 1: evolutiva se esiste analisi precedente nel DB.

    Eccezione: label esplicita primo/intelligente → ``primo`` (reset volontario).
    """
    label = (contesto_label or "").strip().lower()
    if label in ("intelligente", "first", "first_visit", "primo"):
        return "primo"
    if ha_analisi_precedente(
        db=db,
        analisi_model=analisi_model,
        paziente_id=paziente_id,
        colloquio_id=colloquio_id,
    ):
        return "evolutiva"
    if label in ("evolutiva", "follow_up", "follow-up"):
        return "evolutiva"
    return "primo"


def carica_baseline_step1_precedente(
    *,
    db: Any = None,
    analisi_model: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
) -> Optional[Dict[str, Any]]:
    """Baseline Step 1 / SOAP precedente per triage LTR-1."""
    if not ha_analisi_precedente(
        db=db,
        analisi_model=analisi_model,
        paziente_id=paziente_id,
        colloquio_id=colloquio_id,
    ):
        return None
    if not paziente_id or colloquio_id is None:
        return None
    if db is None and analisi_model is not None:
        db = getattr(analisi_model, "db", None)
    if not db:
        return None
    try:
        from core.step1_evolutivo import load_previous_baseline

        prev, _src = load_previous_baseline(
            db,
            str(paziente_id),
            colloquio_id,
            analisi_model=analisi_model,
        )
        return prev if isinstance(prev, dict) else None
    except Exception:
        return None


def applica_ltr1_step1_postprocess_inplace(
    parsed: Optional[Dict[str, Any]],
    *,
    narrativa: str,
    testo_base: str,
    prev_step1: Optional[Dict[str, Any]] = None,
    forza_primo: bool = False,
) -> tuple[str, List[str]]:
    """
    Post-process Step 1 con regola LTR-1: triage longitudinale obbligatorio al follow-up.
    """
    warnings: List[str] = []
    if not isinstance(parsed, dict):
        return (narrativa or "").strip(), warnings

    from core.step1_pipeline import finalize_step1_output_inplace

    finalize_step1_output_inplace(
        parsed,
        grezzo_len=len(testo_base or ""),
        source_narrativa=narrativa,
    )
    narrativa = str(parsed.get("narrativa_clinica_estratta") or narrativa or "").strip()

    if forza_primo or not prev_step1:
        parsed["_step1_modalita"] = "primo"
        parsed["_step1_baseline_present"] = False
        return narrativa, warnings

    try:
        from core.step1_evolutivo import apply_step1_evolutivo_postprocess_inplace

        evo_w = apply_step1_evolutivo_postprocess_inplace(parsed, prev_step1)
        if evo_w:
            warnings.extend(evo_w)
        finalize_step1_output_inplace(
            parsed,
            grezzo_len=len(testo_base or ""),
            source_narrativa=narrativa,
        )
        narrativa = str(parsed.get("narrativa_clinica_estratta") or narrativa or "").strip()
        pipe = parsed.setdefault("_step1_pipeline", {})
        if isinstance(pipe, dict):
            pipe["evolutivo_warnings"] = evo_w
            pipe["ltr1_applied"] = True
    except Exception as exc:
        warnings.append(f"ltr1_step1_postprocess: {exc}")

    return narrativa, warnings


def is_seduta_evolutiva(step1_parsed: Optional[Dict[str, Any]]) -> bool:
    if isinstance(step1_parsed, dict):
        if step1_parsed.get("_step1_modalita") == "evolutiva":
            return True
        if step1_parsed.get("_step1_baseline_present"):
            return True
        tipo = str(step1_parsed.get("_tipo_seduta_percorso") or "").strip().lower()
        if tipo and tipo not in ("inquadramento", "primo", "prima_visita"):
            return True
        prof = str(step1_parsed.get("_profilo_percorso_operatore") or "").strip().lower()
        if prof and prof not in ("inquadramento", "primo", "prima_visita", ""):
            return True
        estr = step1_parsed.get("estratto_strutturato")
        if isinstance(estr, dict) and estr.get("evoluzione_rispetto_seduta_precedente"):
            return True
        inv = estr.get("sintomi_invariati_rispetto_baseline") if isinstance(estr, dict) else None
        if isinstance(inv, list) and inv:
            return True
    return False


def _norm_key(s: str) -> str:
    from core.step1_evolutivo import _norm_key as nk

    return nk(s)


def _near_duplicate_line(a: str, b: str) -> bool:
    ka, kb = _norm_key(a), _norm_key(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    if len(ka) > 14 and (ka in kb or kb in ka):
        return True
    return False


_RX_MOTIVO_PRIMARIO = re.compile(
    r"(?i)\b("
    r"dolor[ei]?\s+(?:cervical[e]?|al\s+collo)|"
    r"cervical[e]?|"
    r"collo|"
    r"immobilit[aà]\s+cervical|"
    r"limitazione.*movimento.*testa|"
    r"movimento.*testa.*limitat|"
    r"peggiorat.*notte|"
    r"notturn|"
    r"dolor[ei]?\s+notturn"
    r")\b"
)

# Salienza GENERALE del motivo di consultazione (region-agnostica): il vero motivo
# è il disturbo che porta il paziente in questa seduta, segnalato da acuzie/recenza
# e intensità, NON da un distretto fisso. Questi segnali precedono il bias regionale.
_RX_MOTIVO_ACUTO = re.compile(
    r"(?i)("
    r"\bacut[ao]\b|"
    r"\binsort[ao]\b|insorgenza|\besordi\w*|\bcompars[ao]\b|"
    r"\bda\s+\d+\s+(?:giorn|settiman|mes)\w*|"
    r"\bquesta\s+(?:settimana|mattina)\b|\bieri\b|\bstanotte\b|"
    r"\bimprovvis\w+|\bda\s+poc\w+"
    r")"
)
_RX_MOTIVO_INTENSO = re.compile(
    r"(?i)("
    r"\bfortissim\w+|\bintens\w+|\bsever\w+|\binvalidant\w+|\bacutissim\w+|"
    r"\b([5-9]|10)\s*[-/]\s*(?:[0-9]|10)?\s*/?\s*10\b|"
    r"\b([5-9]|10)\s*/\s*10\b|"
    r"\bimpossibilit\w+|\bnon\s+riesc\w+\s+(?:a|piu|più)\b"
    r")"
)


def _motivo_e_acuto_o_recente(line: str) -> bool:
    """True se la riga descrive un disturbo a insorgenza acuta/recente (motivo di consulto)."""
    return bool(_RX_MOTIVO_ACUTO.search(line or ""))


def _motivo_line_priority(line: str) -> int:
    s = (line or "").strip().lower()
    if not s:
        return 99
    # Compenso / lato secondario: sempre dopo il primario
    try:
        from core.sintomo_principale import e_clausola_compenso, priorita_linea_sintomo

        if e_clausola_compenso(s) and "motivo" not in s:
            return 20
        # Solo quadri d'apertura molto salienti (es. plantare) → rango motivo primario.
        # Non azzerare ogni riga con sede+sintomo (romperebbe acuto vs cronico).
        if priorita_linea_sintomo(s) <= 2 and re.search(
            r"(?i)\b(piede|plantare|fascit|vescic|pianta\s+del\s+piede)\b", s
        ):
            return 0
    except Exception:
        pass
    try:
        from core.soap_regole_evolutive import soap_regole_evolutive_abilitate

        _salienza = soap_regole_evolutive_abilitate()
    except Exception:
        _salienza = False
    if _salienza:
        acuto = bool(_RX_MOTIVO_ACUTO.search(s))
        intenso = bool(_RX_MOTIVO_INTENSO.search(s))
        if acuto and intenso:
            return -3
        if acuto:
            return -2
        if intenso:
            return -1
    if _RX_MOTIVO_PRIMARIO.search(s):
        return 0
    if re.search(r"(?i)\b(masticaz|atm|mandibol|trigemin)", s):
        return 2
    if re.search(r"(?i)\b(lombare|dorsale|schiena)", s):
        return 3
    # Piede non è più demotato rispetto a ginocchio/anca quando è il quadro d'apertura
    if re.search(r"(?i)\b(piede|plantare|fascit|vescicola|tallone|alluce)\b", s):
        return 1
    if re.search(r"(?i)\b(ginocchio|anca|valgismo)\b", s):
        return 4
    return 5


def _dedupe_motivo_lines(lines: List[str], *, max_items: int = 14) -> List[str]:
    from core.step1_storia_filter import dedupe_lines

    raw = dedupe_lines(lines, max_items=40)
    kept: List[str] = []
    for line in raw:
        if any(_near_duplicate_line(line, k) for k in kept):
            continue
        kept.append(line)
    return kept[:max_items]


_RX_PIANO_LEAK_IN_ITER = re.compile(
    r"(?i)\b("
    r"rivalutazion[ei]\s+(?:in\s+)?\d+|"
    r"follow[- ]?up\s+tra|"
    r"prossimo\s+passo\s*:|"
    r"nordic\s+walking|"
    r"esercizi\s+domiciliari\s+specifici|"
    r"mantenere\s+la\s+terapia\s+farmacologica"
    r")\b"
)


def _iter_problema_attuale_lines(
    estr: Dict[str, Any], *, evolutiva: bool
) -> List[str]:
    """Primo colloquio: iter del motivo va nei sintomi riferiti, non in storia clinica."""
    if evolutiva:
        return []
    out: List[str] = []
    for raw in estr.get("storia_recente_problema_attuale") or []:
        s = str(raw or "").strip()
        if not s or _RX_PIANO_LEAK_IN_ITER.search(s):
            continue
        try:
            from core.step1_subjective_smistamento import classifica_riga_subiettiva

            if classifica_riga_subiettiva(s) != "iter":
                continue
        except Exception:
            pass
        if re.match(r"(?i)^motivo\s+di\s+consulto\s+primario\s*:", s):
            s = re.sub(r"(?i)^motivo\s+di\s+consulto\s+primario\s*:\s*", "", s).strip()
        if s:
            out.append(s)
    return out


def _motivo_da_storia_recente_prima_visita(
    estr: Dict[str, Any],
    *,
    evolutiva: bool,
) -> List[str]:
    """
    Promuove in S il racconto di insorgenza/decorso del motivo quando Step 1 lo ha messo
    solo in ``storia_recente_problema_attuale`` (es. «da 1.5 anni limitazione…»).
    L'iter terapeutico puro (visite, consulenze, piano) resta in Altri Sintomi.
    """
    if evolutiva or not isinstance(estr, dict):
        return []
    out: List[str] = []
    for raw in estr.get("storia_recente_problema_attuale") or []:
        s = str(raw or "").strip()
        if not s or _RX_PIANO_LEAK_IN_ITER.search(s):
            continue
        if re.search(r"(?i)^la\s+condizione\s+di\b", s):
            continue
        # Path-of-care e FANS/HPI farmaci senza recupero → in S (canone lead+domini)
        if re.search(r"(?i)\bpercorso\s+di\s+cure\b", s):
            out.append(s)
            continue
        if re.search(r"(?i)(?:antinfiammator|\bfans\b)", s) and re.search(
            r"(?i)(?:senza\s+recupero|scarso\s+beneficio|movimento.{0,50}ridu|"
            r"non\s+(?:ha\s+)?recuper|poco\s+beneficio|senza\s+miglior)",
            s,
        ):
            out.append(s)
            continue
        # Iter puro (consulenze/visite senza decorso sintomo) → non in S
        if re.search(
            r"(?i)\b(consulenz\w*|visite?\s+specialist|senza\s+beneficio\s+duratur|"
            r"ortopedic\w*|fisioterap\w*|osteopat\w*)\b",
            s,
        ) and not re.search(
            r"(?i)\b(dolor\w*|rigid\w*|limitat\w*|peggior|miglior|insorg|anni|mesi)\b",
            s,
        ):
            continue
        if not (
            _motivo_e_acuto_o_recente(s)
            or re.search(
                r"(?i)\b("
                r"insorgenza|episodio\s+acuto|blocco\s+lombare\s+acuto|massagg|"
                r"da\s+[\d.,]+\s*anni|da\s+mesi|da\s+circa\s+(?:un\s+)?(?:anno|mesi)|"
                r"anno\s+e\s+mezzo|peggioramento\s+progressiv|"
                r"limitazione\s+(?:del\s+)?moviment|"
                r"riduzione\s+(?:dei\s+)?moviment\w*\s+del\s+capo"
                r")\b",
                s,
            )
        ):
            continue
        try:
            from core.step1_subjective_smistamento import classifica_riga_subiettiva

            if classifica_riga_subiettiva(s, evolutiva=False) not in ("sintomo", "iter"):
                continue
        except Exception:
            pass
        if re.match(r"(?i)^motivo\s+di\s+consulto\s+primario\s*:", s):
            s = re.sub(r"(?i)^motivo\s+di\s+consulto\s+primario\s*:\s*", "", s).strip()
        if s:
            out.append(s)
    return out


def format_motivo_descrizione(lines: List[str]) -> str:
    """Testo continuo e scorrevole per «Motivo del consulto / sintomi riferiti» in SOAP."""
    try:
        from core.sintomi_riferiti_narrativa import compila_sintomi_riferiti_narrativa

        out = compila_sintomi_riferiti_narrativa(lines or [])
        if out.strip():
            return out
    except Exception:
        pass
    try:
        from core.clinical_narrative_flow import compose_motivo_lines_to_prose

        return compose_motivo_lines_to_prose(lines or [])
    except Exception:
        parts: List[str] = []
        for raw in lines or []:
            s = re.sub(r"\s+", " ", str(raw or "").strip()).strip(" ,;.")
            if s:
                parts.append(s if s.endswith((".", "!", "?")) else s + ".")
        return " ".join(parts).strip()


_RX_INV_STORICO = re.compile(
    r"(?i)\b("
    r"insort[oa]\s+(?:il|dopo|a\s+seguito)|"
    r"\b\d{1,2}\s+(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
    r"settembre|ottobre|novembre|dicembre)\b|"
    r"anni\s+fa|dopo\s+(?:un\s+)?massaggio|motivo\s+di\s+consulto\s+primario"
    r")\b"
)


def _riga_path_o_hpi_farmaci_in_s(line: str) -> bool:
    """Path-of-care o FANS/antinfiammatori senza recupero: ammessi in descrizione_sintomi."""
    s = str(line or "")
    if re.search(r"(?i)\bpercorso\s+di\s+cure\b", s):
        return True
    if re.search(r"(?i)(?:antinfiammator|\bfans\b)", s) and re.search(
        r"(?i)(?:senza\s+recupero|scarso\s+beneficio|movimento.{0,50}ridu|"
        r"non\s+(?:ha\s+)?recuper|poco\s+beneficio|senza\s+miglior)",
        s,
    ):
        return True
    return False


def _invariati_per_stato_corrente(lines: List[str]) -> List[str]:
    """Filoni invariati espressi come stato attuale, non racconto di insorgenza."""
    out: List[str] = []
    for raw in lines or []:
        s = str(raw or "").strip()
        if not s or _RX_INV_STORICO.search(s):
            continue
        if any(_near_duplicate_line(s, x) for x in out):
            continue
        out.append(s)
    return out


def motivo_sintomi_da_estratto(
    estr: Optional[Dict[str, Any]],
    *,
    evolutiva: bool = False,
    max_items: int = 14,
    tipo_seduta_percorso: Optional[str] = None,
) -> List[str]:
    """Cartella motivo SOAP: sintomi attuali + (primo) iter problema attuale.

    Con ``tipo_seduta_percorso`` (S-PERCORSO) la composizione segue il tipo di seduta:
    manutenzione → solo novità di oggi; nuova valutazione → nuovo motivo in testa;
    follow-up → invariati + cambiati (default evolutiva).
    """
    if not isinstance(estr, dict):
        return []
    inv = [str(x).strip() for x in (estr.get("sintomi_invariati_rispetto_baseline") or []) if str(x).strip()]
    att = [str(x).strip() for x in (estr.get("sintomi_attuali") or []) if str(x).strip()]
    try:
        from core.sintomi_riferiti_narrativa import _unisci_fragmenti_righe

        att = _unisci_fragmenti_righe(att)
    except Exception:
        pass
    inv_keys = {_norm_key(x) for x in inv}
    att_clean: List[str] = []
    try:
        from core.step1_subjective_smistamento import classifica_riga_subiettiva as _cls
    except Exception:
        _cls = None
    referto_s = bool(estr.get("_referto_operatore_sintomi"))
    try:
        from core.motivo_consulto_estrazione import (
            motivo_consulto_primario_da_estratto,
            riga_e_voce_paziente_motivo,
        )

        motivo_primario = motivo_consulto_primario_da_estratto(estr)
    except Exception:
        motivo_primario = []
        riga_e_voce_paziente_motivo = lambda x: True  # type: ignore

    for line in att:
        if any(_near_duplicate_line(line, i) for i in inv):
            continue
        k = _norm_key(line)
        if k in inv_keys:
            continue
        if not referto_s and not riga_e_voce_paziente_motivo(line):
            continue
        if _cls and not referto_s and _cls(line, evolutiva=evolutiva) != "sintomo":
            if not _riga_path_o_hpi_farmaci_in_s(line):
                continue
        att_clean.append(line)
    motivo_storia = _motivo_da_storia_recente_prima_visita(estr, evolutiva=evolutiva)
    cap = max_items + (
        6 if not evolutiva and (motivo_storia or motivo_primario) else 0
    )
    tipo_percorso = tipo_seduta_percorso

    def _evoluzione_sintomi_oggi() -> List[str]:
        out_evo: List[str] = []
        for raw in estr.get("evoluzione_rispetto_seduta_precedente") or []:
            s = str(raw).strip()
            if not s:
                continue
            if _cls and _cls(s, evolutiva=evolutiva) not in ("sintomo", "iter"):
                continue
            if any(_near_duplicate_line(s, a) for a in att_clean):
                continue
            out_evo.append(s)
        return out_evo

    try:
        from core.seduta_percorso_clinico import TipoSedutaPercorso
    except Exception:
        TipoSedutaPercorso = None  # type: ignore

    if evolutiva:
        # S-EVOL-S-NARR: stato clinico odierno = delta + nuovi/cambiati + filoni ancora riferiti.
        evo_oggi = _evoluzione_sintomi_oggi()
        inv_clean: List[str] = []
        for line in _invariati_per_stato_corrente(inv):
            if _cls and not referto_s and _cls(line, evolutiva=evolutiva) != "sintomo":
                continue
            inv_clean.append(line)
        merged: List[str] = []
        for bucket in (list(motivo_primario), inv_clean, evo_oggi, att_clean):
            for line in bucket:
                if not any(_near_duplicate_line(line, x) for x in merged):
                    merged.append(line)
        if (
            TipoSedutaPercorso
            and tipo_percorso == TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA.value
        ):
            try:
                from core.seduta_percorso_clinico import invariati_esplicitamente_citati_oggi

                cited_inv = invariati_esplicitamente_citati_oggi(
                    inv_clean,
                    estr,
                )
            except Exception:
                cited_inv = []
            merged = []
            for bucket in (evo_oggi, att_clean, cited_inv):
                for line in bucket:
                    if not any(_near_duplicate_line(line, x) for x in merged):
                        merged.append(line)
            merged = merged[:cap]
        elif (
            TipoSedutaPercorso
            and tipo_percorso == TipoSedutaPercorso.NUOVA_VALUTAZIONE.value
        ):
            merged = list(att_clean[:cap]) + [
                e
                for e in evo_oggi
                if not any(_near_duplicate_line(e, a) for a in merged)
            ]
    else:
        seeds: List[str] = (
            list(motivo_primario)
            + list(motivo_storia)
            + list(inv)
            + list(att_clean)
        )
        merged = []
        for line in seeds if seeds else att:
            if not any(_near_duplicate_line(line, x) for x in merged):
                merged.append(line)
        if not merged:
            merged = list(att)
    try:
        if TipoSedutaPercorso is None:
            from core.seduta_percorso_clinico import TipoSedutaPercorso

        _skip_sort = tipo_percorso in (
            TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA.value,
            TipoSedutaPercorso.NUOVA_VALUTAZIONE.value,
        )
    except Exception:
        _skip_sort = False
    if not _skip_sort:
        # Conserva ordine estratto/colloquio: niente ranking anatomico (ATM→lombare→anca)
        # che riscrive le priorità del grezzo.
        pass
    return _dedupe_motivo_lines(merged, max_items=cap)


def altri_sintomi_da_estratto(
    estr: Optional[Dict[str, Any]],
    *,
    evolutiva: bool = False,
    max_items: int = 16,
    linee_motivo: Optional[List[str]] = None,
) -> List[str]:
    """
    Iter terapeutici / voci non già in «Sintomi riferiti» → sezione «Altri Sintomi».

    I sintomi odierni stanno tutti in ``descrizione_sintomi`` (ordine colloquio);
    qui resta soprattutto l'iter clinico non duplicato.
    """
    if not isinstance(estr, dict):
        return []
    motivo_ref = list(linee_motivo or [])
    if not motivo_ref:
        try:
            motivo_ref = motivo_sintomi_da_estratto(estr, evolutiva=evolutiva, max_items=24)
        except Exception:
            motivo_ref = []

    try:
        from core.step1_subjective_smistamento import classifica_riga_subiettiva as _cls
    except Exception:
        _cls = None

    out: List[str] = []

    def _e_motivo_capo(line: str) -> bool:
        try:
            from core.motivo_consulto_estrazione import e_riga_motivo_consulto_capo

            return bool(e_riga_motivo_consulto_capo(line))
        except Exception:
            return False

    def _push(line: str) -> None:
        s = str(line or "").strip()
        if not s or len(s) < 8:
            return
        try:
            from core.motivo_consulto_estrazione import (
                riga_senza_valore_clinico,
                riscrivi_voce_sintomo_clinica,
            )

            if riga_senza_valore_clinico(s):
                return
            s2 = riscrivi_voce_sintomo_clinica(s)
            if not s2 or riga_senza_valore_clinico(s2):
                return
            s = s2
        except Exception:
            pass
        if _e_motivo_capo(s):
            return
        if any(_near_duplicate_line(s, x) for x in motivo_ref):
            return
        if any(_near_duplicate_line(s, x) for x in out):
            return
        out.append(s)

    for line in _iter_problema_attuale_lines(estr, evolutiva=evolutiva):
        _push(line)

    for raw in estr.get("storia_recente_problema_attuale") or []:
        s = str(raw or "").strip()
        if not s:
            continue
        if _cls and _cls(s, evolutiva=evolutiva) == "sintomo":
            continue
        _push(s)

    if evolutiva:
        for raw in estr.get("sintomi_invariati_rispetto_baseline") or []:
            s = str(raw or "").strip()
            if not s:
                continue
            if _RX_INV_STORICO.search(s):
                continue
            _push(s)

    return out[:max_items]


_RX_STORIA_ITER_JUNK = re.compile(
    r"(?i)^("
    r"proseguire\.?$|"
    r"benefici\s+percepiti\.?$|"
    r"cautela\s+per\b|"
    r"ma\s+peso\b|"
    r"^peso\b"
    r")$",
)
_RX_PIANO_NON_AZIONE = re.compile(
    r"(?i)\b("
    r"sospett\w*\s+osteocondrite|osgood|morbo\s+di\s+osgood|"
    r"diagnosi\s+da\s+confermare|natura\s+e\s+severit[aà]\s+delle\s+tendinopat"
    r")\b",
)


def _filter_piano_cmr_duplicati(piano_lines: List[str]) -> List[str]:
    from core.step1_estratto_reorganize import _is_piano_solo_cmr

    return [ln for ln in piano_lines if not _is_piano_solo_cmr(ln)]


def hygiene_estratto_pre_compile(estr: Dict[str, Any], *, evolutiva: bool = False) -> None:
    """Pulisce array Step 1 prima della compilazione SOAP (dedup, frammenti, piano)."""
    if not isinstance(estr, dict):
        return
    from core.step1_storia_filter import dedupe_lines, filter_evolution_lines

    ensure_estratto_keys(estr)

    referto_s = bool(estr.get("_referto_operatore_sintomi"))
    if not referto_s:
        try:
            from core.step1_subjective_smistamento import hygiene_estratto_smistamento_inplace

            hygiene_estratto_smistamento_inplace(estr, evolutiva=evolutiva)
        except Exception:
            pass

        try:
            from core.step1_estratto_reorganize import reorganize_estratto_strutturato_inplace

            reorganize_estratto_strutturato_inplace(estr)
        except Exception:
            pass

    inv = estr.get("sintomi_invariati_rispetto_baseline") or []
    att = estr.get("sintomi_attuali") or []
    estr["sintomi_invariati_rispetto_baseline"] = dedupe_lines(
        inv, max_items=16 if evolutiva else 12
    )
    inv_keys = {_norm_key(x) for x in estr["sintomi_invariati_rispetto_baseline"]}
    att_out: List[str] = []
    for line in att:
        s = str(line).strip()
        if not s or _norm_key(s) in inv_keys:
            continue
        if any(_near_duplicate_line(s, i) for i in estr["sintomi_invariati_rispetto_baseline"]):
            continue
        att_out.append(s)
    estr["sintomi_attuali"] = dedupe_lines(att_out, max_items=14 if evolutiva else 18)

    evo = filter_evolution_lines(
        estr.get("evoluzione_rispetto_seduta_precedente") or [],
        max_items=12 if evolutiva else 8,
    )
    estr["evoluzione_rispetto_seduta_precedente"] = evo

    storia: List[str] = []
    for line in estr.get("storia_recente_problema_attuale") or []:
        s = str(line).strip()
        try:
            from core.step1_subjective_smistamento import is_motivo_consulto_line

            if is_motivo_consulto_line(s) or re.search(
                r"(?i)\bmotivo\s+di\s+consulto\s+primario\b", s
            ):
                continue
        except Exception:
            pass
        if len(s) < 12 or _RX_STORIA_ITER_JUNK.match(s):
            continue
        if re.search(r"(?i)\b(migliorament|beneficio|seduta\s+precedent)\b", s):
            continue
        storia.append(s)
    estr["storia_recente_problema_attuale"] = dedupe_lines(
        storia, max_items=12 if evolutiva else 8
    )

    piano: List[str] = []
    for line in estr.get("piano_esplicito") or []:
        s = str(line).strip()
        if len(s) < 10 or _RX_PIANO_NON_AZIONE.search(s):
            continue
        if re.match(r"(?i)^(il\s+nuoto|gradualit[aà]\s+e\s+attenzione)$", s):
            continue
        piano.append(s)
    piano = _filter_piano_cmr_duplicati(piano)
    estr["piano_esplicito"] = dedupe_lines(piano, max_items=12)

    try:
        from core.step1_estratto_reorganize import apply_sintomi_reperti_piano_hygiene

        if not referto_s:
            apply_sintomi_reperti_piano_hygiene(estr)
    except Exception:
        pass


def ensure_estratto_keys(estr: Dict[str, Any]) -> None:
    """Garantisce presenza di tutte le chiavi array (liste vuote se assenti)."""
    for k in ESTRATTO_ARRAY_KEYS:
        if k not in estr or not isinstance(estr.get(k), list):
            estr[k] = list(estr.get(k) or []) if isinstance(estr.get(k), list) else []
