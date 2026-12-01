# -*- coding: utf-8 -*-
"""
Sintomi emergenti in seduta — stesso contratto HPI/SOCRATES del primario.

Ruolo:
  - distinti dal sintomo principale (altra sede / altro carattere / altro lato)
  - precisi (sede + carattere), non vaghi
  - candidati a codice ``tipo: attuale`` → VAS medio → SCC
  - il controlaterale di compenso è emergente, anche se nella stessa frase del primario

Non includere: solo reperti O d'esame, terapie già fatte, chiacchiere.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

from core.sintomo_principale import (
    _RX_PRIMARIO_ESPLICITO,
    _RX_SOLO_ESAME,
    _label_carattere,
    _label_sede,
    _norm,
    _spezza_candidati_grezzo,
    e_blocco_clinico,
    e_clausola_compenso,
    e_rumore_apertura,
    e_sintomo_preciso_socrates,
    estrai_slot_socrates,
    completezza_socrates,
    etichetta_problema_corta,
    lato_da_testo,
    priorita_linea_sintomo,
    seleziona_sintomo_principale_da_grezzo,
)

_RX_EMERGENZA_CUE = re.compile(
    r"(?i)\b("
    r"poi\s+(?:anche|mi|è)|anche\s+(?:il|la|al|alla|a)|"
    r"oltre\s+a|in\s+pi[uù]|emerg\w*|compare\w*|"
    r"adesso\s+sento|da\s+quando|nel\s+frattempo|"
    r"compenso|dall['\u2019]altra\s+parte|"
    r"quando\s+(?:fai|facciamo|muovi)|durante\s+(?:il\s+)?(?:test|moviment)"
    r")\b"
)

# Compenso innestato nella stessa frase del primario
_RX_COMPENSO_LATO = re.compile(
    r"(?i)(?:\(\s*)?(?:poi\s+anche|anche)\s+"
    r"(?:il\s+|la\s+|al\s+|alla\s+|a\s+)?"
    r"(?:piede\s+|lato\s+)?"
    r"(?P<lato>destr\w*|sinistr\w*|dx|sx)"
    r"[^.\n)]{0,60}?compenso"
)


def _sede_chiave(text: str, slots: Optional[Dict[str, str]] = None) -> str:
    s = slots or estrai_slot_socrates(text)
    site = str(s.get("site") or "").lower()
    if site:
        return re.sub(r"\s+(sinistr\w*|destr\w*)$", "", site).strip()
    return _label_sede(text).lower()


def _lato_norm(raw: str) -> str:
    t = (raw or "").lower()
    if t.startswith("sinistr") or t == "sx":
        return "sinistro"
    if t.startswith("destr") or t == "dx":
        return "destro"
    return ""


def _frammenti_compenso_da_testo(text: str, *, sede_fallback: str = "") -> List[str]:
    """Estrae clausole di compenso anche se fuse nella frase del primario."""
    t = _norm(text)
    if not t or not e_clausola_compenso(t):
        return []
    out: List[str] = []
    sede = sede_fallback or _label_sede(t) or "piede"
    for m in _RX_COMPENSO_LATO.finditer(t):
        lato = _lato_norm(m.group("lato") or "")
        if not lato:
            continue
        char = _label_carattere(t) or "dolore"
        out.append(f"{char} {sede} {lato} per compenso")
    if not out and e_clausola_compenso(t):
        lato = ""
        # «poi anche destro» senza match pieno
        m2 = re.search(
            r"(?i)(?:poi\s+anche|anche)\s+(?:il\s+|la\s+)?(?:piede\s+|lato\s+)?"
            r"(destr\w*|sinistr\w*|dx|sx)",
            t,
        )
        if m2:
            lato = _lato_norm(m2.group(1))
        if lato:
            char = _label_carattere(t) or "dolore"
            out.append(f"{char} {sede} {lato} per compenso")
    # dedupe
    seen: Set[str] = set()
    uniq: List[str] = []
    for x in out:
        k = _norm(x).lower()
        if k in seen:
            continue
        seen.add(k)
        uniq.append(x)
    return uniq


def _espandi_candidati(lines: List[str]) -> List[str]:
    """Aggiunge frammenti compensо spezzati dalle frasi lunghe."""
    out: List[str] = []
    seen: Set[str] = set()
    for line in lines or []:
        t = _norm(line)
        if not t:
            continue
        k = t.lower()
        if k not in seen:
            seen.add(k)
            out.append(t)
        for frag in _frammenti_compenso_da_testo(t):
            fk = frag.lower()
            if fk not in seen:
                seen.add(fk)
                out.append(frag)
    return out


def _stesso_quadro(a: str, b: str) -> bool:
    """True se stessa sede+lato e stesso carattere (duplicato del primario)."""
    sa = estrai_slot_socrates(a)
    sb = estrai_slot_socrates(b)
    sede_a, sede_b = _sede_chiave(a, sa), _sede_chiave(b, sb)
    if not sede_a or not sede_b or sede_a != sede_b:
        return False
    la, lb = lato_da_testo(a), lato_da_testo(b)
    if la and lb and la != lb:
        return False  # stesso distretto, lato opposto → emergente/compenso
    if e_clausola_compenso(a) and not e_clausola_compenso(b):
        return False
    if e_clausola_compenso(b) and not e_clausola_compenso(a):
        return False
    ca = (sa.get("character") or "").lower()
    cb = (sb.get("character") or "").lower()
    if ca and cb and ca == cb:
        return True
    return not ca or not cb or ca == cb


def _item_da_linea(c: str, *, ruolo_force: str = "") -> Optional[Dict[str, Any]]:
    if not c or e_rumore_apertura(c):
        return None
    if _RX_SOLO_ESAME.search(c) and not e_sintomo_preciso_socrates(c):
        return None
    preciso = e_sintomo_preciso_socrates(c)
    cue = bool(_RX_EMERGENZA_CUE.search(c) or e_clausola_compenso(c))
    if not preciso and not (cue and e_blocco_clinico(c)):
        return None
    if not preciso and not _label_sede(c):
        return None

    lato = lato_da_testo(c)
    slots = estrai_slot_socrates(c, lato_override=lato)
    # Forza lato da etichetta «piede destro per compenso»
    if not lato and re.search(r"(?i)\bdestr", c):
        lato = "destro"
        slots = estrai_slot_socrates(c, lato_override=lato)
    elif not lato and re.search(r"(?i)\bsinistr", c):
        lato = "sinistro"
        slots = estrai_slot_socrates(c, lato_override=lato)

    etichetta = ""
    if slots.get("character") and slots.get("site"):
        etichetta = f"{slots['character']} {slots['site']}"
    else:
        etichetta = etichetta_problema_corta(c, lato_override=lato)
    if not etichetta and not preciso:
        return None

    ruolo = ruolo_force or ("compenso" if e_clausola_compenso(c) else "emergente")
    return {
        "linea": c,
        "etichetta_corta": etichetta,
        "lato": lato,
        "socrates": slots,
        "completezza_socrates": completezza_socrates(slots),
        "preciso": preciso or bool(slots.get("site") and slots.get("character")),
        "ruolo": ruolo,
    }


def seleziona_sintomi_emergenti_da_grezzo(
    transcript: str,
    *,
    primario: Optional[Dict[str, Any]] = None,
    max_items: int = 6,
) -> List[Dict[str, Any]]:
    """
    Estrae sintomi emergenti precisi (SOCRATES sede+carattere), escluso il primario.

    Ogni item: linea, etichetta_corta, lato, socrates, completezza_socrates,
    preciso, ruolo ('emergente'|'compenso').
    """
    prim = primario if isinstance(primario, dict) else seleziona_sintomo_principale_da_grezzo(
        transcript
    )
    linea_p = str(prim.get("linea") or "")
    etich_p = _norm(str(prim.get("etichetta_corta") or "")).lower()
    sede_p = _sede_chiave(
        linea_p
        or etich_p
        or str((prim.get("socrates") or {}).get("site") or "")
    )
    lato_p = str(prim.get("lato") or "") or lato_da_testo(linea_p)

    raw = _norm(re.sub(r"\d{1,2}:\d{2}\s*", " ", str(transcript or "")))
    base = _spezza_candidati_grezzo(transcript, max_chars=5000)
    # Compenso dalla frase primaria / grezzo intero
    extra = _frammenti_compenso_da_testo(linea_p, sede_fallback=sede_p)
    extra += _frammenti_compenso_da_testo(raw[:2500], sede_fallback=sede_p)
    candidati = _espandi_candidati(base + extra)

    out: List[Dict[str, Any]] = []
    seen_fp: Set[str] = set()

    ranked = sorted(
        [c for c in candidati if e_blocco_clinico(c) or e_clausola_compenso(c)],
        key=lambda x: (
            0 if e_clausola_compenso(x) else 1,
            priorita_linea_sintomo(x),
            candidati.index(x) if x in candidati else 99,
        ),
    )

    for c in ranked:
        if linea_p and _stesso_quadro(c, linea_p) and not e_clausola_compenso(c):
            continue
        if linea_p and _norm(c).lower() == _norm(linea_p).lower():
            continue
        item = _item_da_linea(
            c, ruolo_force="compenso" if e_clausola_compenso(c) else ""
        )
        if not item:
            continue
        # Evita clone del primario (stessa etichetta / stesso lato senza compenso)
        lab = _norm(str(item.get("etichetta_corta") or "")).lower()
        if etich_p and lab == etich_p:
            continue
        if (
            item["ruolo"] != "compenso"
            and sede_p
            and _sede_chiave(c, item.get("socrates")) == sede_p
            and (not item.get("lato") or item.get("lato") == lato_p)
        ):
            continue
        if _RX_PRIMARIO_ESPLICITO.search(c) and item["ruolo"] != "compenso":
            sede = _sede_chiave(c, item.get("socrates"))
            if sede and sede == sede_p and (not item.get("lato") or item.get("lato") == lato_p):
                continue

        if item["ruolo"] == "compenso" and lato_p and item.get("lato") == lato_p:
            continue

        sede = _sede_chiave(c, item.get("socrates"))
        fp = _norm(
            f"{sede}|{(item.get('socrates') or {}).get('character')}|{item.get('lato')}|{item.get('ruolo')}"
        ).lower()
        if fp in seen_fp:
            continue
        seen_fp.add(fp)
        out.append(item)
        if len(out) >= max_items:
            break

    return out


def profilo_sintomi_seduta(transcript: str) -> Dict[str, Any]:
    """Primario + emergenti in un colpo solo (contratto unificato)."""
    primario = seleziona_sintomo_principale_da_grezzo(transcript)
    emergenti = seleziona_sintomi_emergenti_da_grezzo(transcript, primario=primario)
    return {
        "primario": primario,
        "emergenti": emergenti,
        "etichette_monitoraggio": [
            x
            for x in [primario.get("etichetta_corta")]
            + [e.get("etichetta_corta") for e in emergenti]
            if x
        ],
    }


def etichette_emergenti_per_estratto(transcript: str) -> List[str]:
    """Solo etichette corte emergenti (per inject in sintomi_attuali)."""
    return [
        str(e.get("etichetta_corta") or "").strip()
        for e in seleziona_sintomi_emergenti_da_grezzo(transcript)
        if str(e.get("etichetta_corta") or "").strip()
    ]
