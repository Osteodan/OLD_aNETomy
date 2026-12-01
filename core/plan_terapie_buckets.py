# -*- coding: utf-8 -*-
"""
Canone P — tre bucket terapie + autocura.

1. ``terapie_prescritte`` — indicazioni dirette del terapista *di questa seduta*
   (catalogo / ciclo da avviare o continuare su sua indicazione).
2. ``terapie_in_corso`` — percorso già in atto da *altri* professionisti
   (fisio, ortopedico, …) attestato nel grezzo.
3. ``esercizi_autocura`` — istruzioni domiciliari (esercizi, device serali, …).

``interventi_in_seduta`` resta separato (cosa fatta oggi dal parlante).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set

CHIAVE_TERAPIE_IN_CORSO = "terapie_in_corso"

ETICHETTA_TERAPIE_IN_CORSO = (
    "Terapie in corso (prescritte da altri / percorso già avviato)"
)
ETICHETTA_TERAPIE_PRESCRITTE = "Terapie prescritte (questa seduta)"
ETICHETTA_AUTOCURA = "Autocura domiciliaria"


def _norm_key(s: str) -> str:
    t = re.sub(r"[^\w\sàèéìòù']", " ", str(s or "").lower())
    return re.sub(r"\s+", " ", t).strip()[:160]


def _dedupe(voci: List[str]) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for v in voci:
        t = re.sub(r"\s+", " ", str(v or "")).strip(" ;,.")
        if not t:
            continue
        k = _norm_key(t)
        if not k or k in seen:
            continue
        seen.add(k)
        if not t[0].isupper():
            t = t[0].upper() + t[1:]
        if not t.endswith((".", "!", "?")):
            t += "."
        out.append(t)
    return out


# Segnali: percorso già avviato da altri (corpus-general)
_RE_IN_CORSO = re.compile(
    r"(?i)\b("
    r"sto\s+(?:facendo|andando)|vado\s+(?:dal|dalla|in)\s+fisio|"
    r"col\s+fisioterapista|dal\s+fisioterapista|"
    r"mi\s+ha\s+(?:dato|prescritto|fatto|iniziato)|"
    r"ricominciat\w*\s+a\s+fare\s+(?:solo\s+)?fisioterap|"
    r"fisioterap\w*.{0,40}(?:a\s+casa|tutti\s+i\s+giorni|mattina)|"
    r"(?:mese|settiman)\w*\s+(?:e\s+mezzo\s+)?fa\s+la\s+fisioterap|"
    r"percorso\s+di\s+(?:cure|fisioterap)|"
    r"ortopedic\w*\s+(?:mi\s+ha|ha\s+detto)|"
    r"fisiatra\s+(?:mi\s+ha|ha\s+diagnostic)"
    r")\b"
)

_RE_FISIO_NOME = re.compile(
    r"(?i)\b(?:fisioterap\w*|riabilitaz\w*|massoterap\w*|tens\b|tecar|"
    r"onde\s+d['\u2019]?\s*urto)\b"
)

# Autocura device / istruzione serale (non mattonella «prescrizione seduta»)
_RE_AUTOCURA_DEVICE = re.compile(
    r"(?i)\b("
    r"tens\b.{0,40}(?:sera|serale|a\s+casa|domiciliar)|"
    r"(?:sera|serale|a\s+casa).{0,40}\btens\b|"
    r"utilizzo\s+di\s+(?:macchina\s+)?tens|"
    r"macchina\s+tens|"
    r"ghiaccio|ice\s+pack|autocura"
    r")\b"
)

# Cue di prescrizione *di questa seduta* (parlante)
_RE_PRESCRIZIONE_SEDUTA = re.compile(
    r"(?i)\b("
    r"prescriv\w*|ti\s+(?:do|dar[oò]|prescriv)|"
    r"faremo\s+(?:un\s+)?ciclo|ciclo\s+di\s+\d+|"
    r"verranno\s+applicat|ti\s+mando\s+(?:a\s+fare|dal)|"
    r"programmiamo\s+\d+\s+sedute"
    r")\b"
)


def estrai_terapie_in_corso_da_grezzo(grezzo: str) -> List[str]:
    """Voci evidence-gated: percorso già in atto da altri."""
    g = re.sub(r"\s+", " ", str(grezzo or "")).strip()
    if len(g) < 80:
        return []
    out: List[str] = []
    if _RE_IN_CORSO.search(g) and _RE_FISIO_NOME.search(g):
        # Distingui fisio vs massaggio piede già descritto
        if re.search(r"(?i)fisioterap", g):
            out.append(
                "Fisioterapia in corso (altro professionista / percorso già avviato)."
            )
        if re.search(
            r"(?i)massagg\w*.{0,50}(?:pied|alluce|tendine)|"
            r"(?:pied|alluce|tendine).{0,50}massagg",
            g,
        ):
            out.append(
                "Massaggio / trattamento piede–tendine già in corso nel percorso di cure."
            )
        if re.search(r"(?i)\btens\b", g) and re.search(
            r"(?i)(?:sera|serale|a\s+casa|domiciliar|utilizzo)", g
        ):
            # TENS serale = autocura, non «in corso professionale»
            pass
        elif re.search(r"(?i)\btens\b", g) and _RE_IN_CORSO.search(g):
            out.append("TENS già in uso nel percorso di cure.")
    return _dedupe(out)


def _looks_like_autocura_device(nome: str) -> bool:
    return bool(_RE_AUTOCURA_DEVICE.search(nome or ""))


def _is_catalog_or_alias(nome: str) -> bool:
    try:
        from core.prescrizione_fisioterapica import is_voce_catalogo_prescrizione

        return bool(is_voce_catalogo_prescrizione(nome))
    except Exception:
        return False


def distribuisci_terapie_buckets(
    plan: Dict[str, Any],
    *,
    grezzo: str = "",
) -> Dict[str, Any]:
    """
    Riorganizza in-place: prescritte (seduta) | in corso (altri) | autocura.

    Non tocca ``interventi_in_seduta``.
    """
    if not isinstance(plan, dict):
        return {}
    g = str(grezzo or plan.get("_trascrizione_riferimento") or "").strip()

    try:
        from core.prescrizione_fisioterapica import (
            _looks_like_autocura_advice,
            normalizza_voci_prescrizione,
            numero_sedute_globale_da_voci,
            serializza_voci_prescrizione,
        )
        from core.plan_trattamento import CHIAVE_ESERCIZI, _lista_stringhe, _norm_plan_key
    except Exception:
        return plan

    voci = normalizza_voci_prescrizione(
        plan.get("terapie_prescritte"), plan.get("numero_sedute")
    )
    esercizi = _lista_stringhe(plan.get(CHIAVE_ESERCIZI) or plan.get("esercizi_autocura"))
    in_corso = _lista_stringhe(plan.get(CHIAVE_TERAPIE_IN_CORSO))
    in_corso.extend(estrai_terapie_in_corso_da_grezzo(g))

    prescritte: List[Dict[str, Any]] = []
    spill_auto: List[str] = []
    spill_corso: List[str] = []
    grezzo_in_corso = bool(g and _RE_IN_CORSO.search(g))
    grezzo_prescrive = bool(g and _RE_PRESCRIZIONE_SEDUTA.search(g))
    has_tens_auto = any(
        _looks_like_autocura_device(str(v.get("nome") or ""))
        or re.search(
            r"(?i)utilizzo\s+di\s+(?:macchina\s+)?tens", str(v.get("nome") or "")
        )
        for v in voci
    ) or bool(
        g
        and re.search(r"(?i)\btens\b", g)
        and re.search(r"(?i)(?:sera|serale|a\s+casa|domiciliar|utilizzo)", g)
    )

    for v in voci:
        nome = str(v.get("nome") or "").strip()
        if not nome:
            continue
        if _looks_like_autocura_device(nome) or _looks_like_autocura_advice(nome):
            spill_auto.append(nome)
            continue
        if (
            _is_catalog_or_alias(nome)
            and grezzo_in_corso
            and not grezzo_prescrive
            and re.search(r"(?i)massoterap|tens|fisioterap|tecar", nome)
        ):
            if re.search(r"(?i)tens", nome):
                if has_tens_auto:
                    spill_auto.append(
                        "Utilizzo di TENS a domicilio (sera) come autocura."
                    )
                else:
                    spill_corso.append("TENS già in uso nel percorso di cure.")
                continue
            if re.search(r"(?i)massoterap", nome):
                continue
            spill_corso.append(f"{nome} già in corso nel percorso di cure.")
            continue
        prescritte.append(v)

    if has_tens_auto:
        spill_auto.append("Utilizzo di TENS a domicilio (sera) come autocura.")

    seen_e = {_norm_plan_key(x) for x in esercizi}
    tens_già = any("tens" in _norm_key(x) for x in esercizi)
    for s in spill_auto:
        k2 = _norm_plan_key(s)
        if not k2 or k2 in seen_e:
            continue
        if "tens" in _norm_key(s) and tens_già:
            continue
        esercizi.append(s)
        seen_e.add(k2)
        if "tens" in _norm_key(s):
            tens_già = True

    in_corso = _dedupe(in_corso + spill_corso)
    if tens_già or has_tens_auto:
        in_corso = [x for x in in_corso if "tens" not in _norm_key(x)]

    # Evita doppioni: voce in_corso non ripetuta in autocura se stessa key corta
    corso_keys = {_norm_plan_key(x) for x in in_corso}
    esercizi_out: List[str] = []
    for e in esercizi:
        ke = _norm_plan_key(e)
        if ke in corso_keys:
            continue
        # «Continuare fisioterapia…» → sposta in in_corso se non c'è già fisio
        if re.search(r"(?i)continuare\s+esercizi\s*/\s*fisioterapia", e):
            if not any("fisioterap" in _norm_key(x) for x in in_corso):
                in_corso.append(
                    "Fisioterapia / esercizi domiciliari già in corso (altro percorso)."
                )
                in_corso = _dedupe(in_corso)
            continue
        esercizi_out.append(e)

    # Dedup prescritte vs in_corso (stesso nome catalogo)
    corso_blob = " ".join(_norm_key(x) for x in in_corso)
    prescritte_f: List[Dict[str, Any]] = []
    for v in prescritte:
        n = str(v.get("nome") or "")
        nk = _norm_key(n)
        if nk and nk[:20] in corso_blob:
            continue
        prescritte_f.append(v)

    plan["terapie_prescritte"] = serializza_voci_prescrizione(prescritte_f)
    plan[CHIAVE_TERAPIE_IN_CORSO] = _dedupe(in_corso)
    plan[CHIAVE_ESERCIZI] = esercizi_out
    plan["esercizi_autocura"] = list(esercizi_out)
    glob = numero_sedute_globale_da_voci(plan["terapie_prescritte"])
    if glob is not None:
        plan["numero_sedute"] = glob
    elif not plan["terapie_prescritte"]:
        plan.pop("numero_sedute", None)
    plan["_plan_terapie_buckets"] = True
    return plan


def arricchisci_terapie_in_corso_da_grezzo(
    plan: Dict[str, Any],
    *,
    grezzo: str = "",
) -> Dict[str, Any]:
    """Solo merge terapie_in_corso dal grezzo (senza toccare prescritte)."""
    if not isinstance(plan, dict):
        return {}
    g = str(grezzo or "").strip()
    nuovi = estrai_terapie_in_corso_da_grezzo(g)
    if not nuovi:
        return plan
    cur = plan.get(CHIAVE_TERAPIE_IN_CORSO)
    base = cur if isinstance(cur, list) else ([cur] if isinstance(cur, str) and cur.strip() else [])
    plan[CHIAVE_TERAPIE_IN_CORSO] = _dedupe([str(x) for x in base] + nuovi)
    return plan
