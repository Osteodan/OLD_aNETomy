# -*- coding: utf-8 -*-
"""
Sintomi riferiti da colloquio-referto operatore (S-REFERTO-01).

Quando il testo del colloquio è un referto integrato (preambolo clinico + report RM/passo)
e Step 1 manca o è povero, il **motivo di questa seduta** va estratto dal preambolo
(prima di «REPORT CLINICO», «QUADRO CLINICO», elenco livelli L1/L5…), non dal corpo referti.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

NOTA_RESOCONTO_TERAPISTA = (
    "Questa analisi riguarda un **resoconto del terapista** "
    "(aggiornamento clinico / referto integrato), non un colloquio diretto con il paziente. "
    "La sezione S può risultare vuota o ridotta; andamento e reperti confluiscono tipicamente in A e O."
)

_RX_INIZIO_CORPO_REFERTI = re.compile(
    r"(?is)"
    r"(?:^|\n)\s*"
    r"(?:"
    r"questo\s+il\s+report\s+clinico|"
    r"report\s+clinico[\-\s]*funzionale|"
    r"\d+\.\s*quadro\s+clinico|"
    r"dall['\u2019]?analisi\s+delle\s+immagini\s+radiolog"
    r")"
)

_RX_ESAMI_PREAMBOLO = re.compile(
    r"(?i)\b(?:eseguit[oa]|effettuat[oa]|sottopost[oa])\w*\s+(?:nel\s+frattempo\s+)?"
    r"(?:un\s+|una\s+|l['\u2019]?)?(?:esame\s+del\s+passo|rm\b|rmn|risonanza|tac\b)"
)

_RX_SINTOMO = re.compile(
    r"(?i)\b("
    r"meralgia|parestes\w*|formicol\w*|brucior\w*|dolore|indolenz\w*|"
    r"ripresent\w*|recidiv\w*|meralgia\s+parestetica|sofferenza\s+radicol|"
    r"zoppia|lombalg\w*|sciatalg\w*"
    r")"
)

_RX_JUNK_S = re.compile(
    r"(?i)\b("
    r"protrusione\s+discale|ernia\s+discale|emangioma|livello\s+l\d|"
    r"percentile|cadenz|velocit[aà]\s+del\s+cammino|cov\b|variabilit[aà]\s+generale|"
    r"report\s+clinico|trial:\s*walking|interpretazione:"
    r")\b"
)


def sembra_colloquio_referto_integrato(testo: str) -> bool:
    t = str(testo or "")
    if len(t) < 200:
        return False
    if _RX_INIZIO_CORPO_REFERTI.search(t):
        return True
    if re.search(r"(?i)\blivello\s+l\d", t) and re.search(r"(?i)\bernia\s+discale", t):
        return True
    return False


def is_sorgente_resoconto_terapista(
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    testo_colloquio: Optional[str] = None,
) -> bool:
    """
    True se la sorgente dell'analisi è un resoconto/referto del terapista
    (non un colloquio diretto paziente).
    """
    try:
        from core.resoconto_clinico import is_sorgente_resoconto_clinico

        if is_sorgente_resoconto_clinico(
            step1_parsed=step1_parsed,
            testo_colloquio=testo_colloquio,
        ):
            return True
    except Exception:
        pass
    if isinstance(step1_parsed, dict):
        if step1_parsed.get("_bootstrap_referto_operatore"):
            return True
        estr = step1_parsed.get("estratto_strutturato")
        if isinstance(estr, dict) and estr.get("_referto_operatore_sintomi"):
            return True
    if testo_colloquio and sembra_colloquio_referto_integrato(testo_colloquio):
        return True
    return False


def messaggio_nota_resoconto_terapista(
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    testo_colloquio: Optional[str] = None,
) -> str:
    """Testo UI per la nota automatica su analisi da resoconto/referto terapista."""
    try:
        from core.resoconto_clinico import (
            is_sorgente_resoconto_clinico,
            messaggio_nota_resoconto_clinico,
            resolve_profilo_resoconto_from_step1,
        )

        if is_sorgente_resoconto_clinico(
            step1_parsed=step1_parsed,
            testo_colloquio=testo_colloquio,
        ):
            profilo = resolve_profilo_resoconto_from_step1(
                step1_parsed, testo_colloquio or ""
            )
            return messaggio_nota_resoconto_clinico(profilo)
    except Exception:
        pass
    return NOTA_RESOCONTO_TERAPISTA


def split_preambolo_e_referti(testo: str) -> Tuple[str, str]:
    """Separa narrativa clinica iniziale da blocchi referto/RM/passo."""
    raw = str(testo or "").replace("\r\n", "\n").strip()
    if not raw:
        return "", ""
    m = _RX_INIZIO_CORPO_REFERTI.search(raw)
    if m:
        return raw[: m.start()].strip(), raw[m.start() :].strip()
    return raw, ""


def _frasi_utili(preambolo: str) -> List[str]:
    out: List[str] = []
    for chunk in re.split(r"(?<=[.!?])\s+|\n+", preambolo or ""):
        s = re.sub(r"\s+", " ", chunk.strip())
        if len(s) < 20:
            continue
        if _RX_JUNK_S.search(s):
            continue
        if not _RX_SINTOMO.search(s) and not _RX_ESAMI_PREAMBOLO.search(s):
            continue
        out.append(s if s.endswith((".", "!", "?")) else s + ".")
    return out


def estrai_sintomi_attuali_da_referto_operatore(testo: str) -> List[str]:
    """
    Motivo/sintomi seduta corrente dal preambolo operatore (S-REFERTO-01).
    """
    if not sembra_colloquio_referto_integrato(testo):
        pre, _ = split_preambolo_e_referti(testo)
        if not pre:
            return []
        return _frasi_utili(pre)[:6]

    pre, _ = split_preambolo_e_referti(testo)
    if not pre:
        return []

    sintomi: List[str] = []
    esami: List[str] = []
    for fr in _frasi_utili(pre):
        if _RX_ESAMI_PREAMBOLO.search(fr) and not _RX_SINTOMO.search(fr):
            esami.append(fr)
        else:
            sintomi.append(fr)

    if not sintomi and pre:
        for fr in _frasi_utili(pre):
            if fr not in esami:
                sintomi.append(fr)
                break

    return sintomi[:6]


def estrai_esami_da_preambolo_referto(testo: str) -> List[str]:
    pre, _ = split_preambolo_e_referti(testo)
    return [f for f in _frasi_utili(pre) if _RX_ESAMI_PREAMBOLO.search(f)][:4]


def arricchisci_motivo_da_referto_operatore(
    narrativa: str,
    motivo_attuale: str,
    *,
    motivo_precedente: str = "",
    step1_parsed: Optional[dict] = None,
) -> str:
    """Integra S referto; se follow-up stesso filo → prosa evolutiva integrata."""
    att = str(motivo_attuale or "").strip()
    lines = estrai_sintomi_attuali_da_referto_operatore(narrativa)
    if not lines and not att:
        return att

    try:
        from core.step1_longitudinale import is_seduta_evolutiva
        from core.sintomi_riferiti_evolutiva import compone_s_evolutiva_integrata

        if isinstance(step1_parsed, dict) and is_seduta_evolutiva(step1_parsed):
            prev = str(
                motivo_precedente
                or step1_parsed.get("_motivo_seduta_precedente_archivio")
                or ""
            ).strip()
            try:
                from core.sintomi_riferiti_evolutiva import _compila_s_evolutiva_coerente

                coerente = _compila_s_evolutiva_coerente(
                    step1_parsed,
                    step1_parsed.get("estratto_strutturato")
                    if isinstance(step1_parsed.get("estratto_strutturato"), dict)
                    else None,
                )
                if coerente.strip():
                    return coerente
            except Exception:
                pass
            pool = list(lines)
            if att and not _RX_JUNK_S.search(att):
                pool = lines + ([att] if att not in lines else [])
            tipo = str(step1_parsed.get("_tipo_seduta_percorso") or "").strip() or None
            integrated = compone_s_evolutiva_integrata(
                pool,
                motivo_precedente=prev,
                estr=(step1_parsed.get("estratto_strutturato") if isinstance(step1_parsed, dict) else None),
                tipo_seduta=tipo,
            )
            if integrated.strip():
                return integrated
    except Exception:
        pass

    if not lines:
        return att
    merged = " ".join(lines)
    if att and _RX_JUNK_S.search(att):
        return merged
    if att and _RX_SINTOMO.search(att):
        low = att.lower()
        missing = [
            x
            for x in lines
            if re.sub(r"\s+", " ", x.lower())[:50] not in low
        ]
        if not missing:
            return att
        if (
            len(att) >= 45
            and _RX_SINTOMO.search(att)
            and re.search(r"(?i)\b(ripresent|recidiv|peggior|miglior|risolt)\w*", att)
        ):
            return att
        return f"{att} {' '.join(missing)}".strip()
    return merged or att


def bootstrap_estratto_da_referto_operatore(
    testo: str,
    step1_parsed: dict | None = None,
) -> dict:
    """
    Step 1 minimo quando manca JSON: sintomi_attuali + esami citati dal preambolo.
    """
    work = dict(step1_parsed) if isinstance(step1_parsed, dict) else {}
    estr = work.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = {}
        work["estratto_strutturato"] = estr

    att = [str(x).strip() for x in (estr.get("sintomi_attuali") or []) if str(x).strip()]
    if not att:
        att = estrai_sintomi_attuali_da_referto_operatore(testo)
        if att:
            estr["sintomi_attuali"] = att
            estr["_referto_operatore_sintomi"] = True
    elif estrai_sintomi_attuali_da_referto_operatore(testo):
        estr["_referto_operatore_sintomi"] = True

    esami = [str(x).strip() for x in (estr.get("esami_referti_citati") or []) if str(x).strip()]
    if not esami:
        pre_es = estrai_esami_da_preambolo_referto(testo)
        if pre_es:
            estr["esami_referti_citati"] = pre_es

    if att and not work.get("_step1_modalita"):
        work["_step1_modalita"] = "evolutiva"
    if not work.get("_tipo_seduta_percorso"):
        work["_tipo_seduta_percorso"] = "follow_up_stesso_motivo"
    work["_bootstrap_referto_operatore"] = True
    work["_testo_colloquio_per_tipo"] = testo
    return work
