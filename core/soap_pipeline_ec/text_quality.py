# -*- coding: utf-8
"""Qualità testo EC: frasi complete, motivo primario, filtri sintattici."""

from __future__ import annotations

import re
from typing import Any, Dict, List

# Frase truncata: termina con preposizione/articolo + punto, o "con." / "di."
_RX_FINISCE_PREP = re.compile(
    r"(?i)\s+(?:con|di|del|della|dei|delle|al|alla|ai|alle|dal|dalla|"
    r"in|su|per|da|a|che|e)\s*[.!?]\s*$"
)
_RX_FINISCE_TRATTINO = re.compile(r"(?:\.\.\.|…)\s*$")
_RX_SOLO_RUMORE = re.compile(r"(?i)^[\s\-–—.:;,\(\)]+$")
_RX_SECONDARIO = re.compile(
    r"(?i)\b(inoltre|anche|secondari\w*|accessori\w*|altresì)\b"
)
_RX_DURATA_TEMPO = re.compile(
    r"(?i)\b("
    r"da\s+(?:circa\s+)?(?:un\s+)?(?:anno|mesi|settimane|giorni)"
    r"|notturn\w*|mattutin\w*|al\s+risveglio"
    r"|circa\s+un\s+anno"
    r")\b"
)
_RX_INTENSITA = re.compile(
    r"(?i)\b(cronic\w*|sever\w*|intens\w*|marcat\w*|limitazione|rigidit\w*)\b"
)
_RX_MOTIVO_ESPLICITO = re.compile(
    r"(?i)\b(motivo\s+(?:di\s+)?consulto|viene\s+per|porta\s+per|"
    r"problema\s+principale|chief\s+complaint)\b"
)
_RX_NEGAZIONE_SINTOMO = re.compile(
    r"(?i)\b("
    r"non\s+(?:presenta(?:no)?|ha(?:nno)?|c(?:'\s*|e\s+)?(?:è|e)\s+|"
    r"riferisce|segnala|lamenta|dolore|fastidio|problemi?|limitazioni?)"
    r"|nessun[oa]?\s+(?:problema|dolore|fastidio|sintomo|limitazione)"
    r"|assente|risolt[oa]|negativ[oa]|esclus[oa]|senza\s+(?:problemi|dolore|fastidio)"
    r"|controllat[ea].{0,40}non\s+present"
    r")\b"
)
_RX_PAROLA_SPEZZATA_FIN = re.compile(
    r"(?i)(?:\s+(?:indicando|condizione|che\s+lo|riferisce)\s+)?\w{1,3}\s*$"
)


_RX_SEVERITY_SHORT = re.compile(
    r"(?i)^(?:vas|nrs|eva)\s*\d+(?:/\d+)?$|^(?:dolore|intensità)\s*\d+"
)


def frase_incompleta(testo: str) -> bool:
    """True se la frase è syntactic stub (es. «… capo/collo con.»)."""
    t = str(testo or "").strip()
    if not t:
        return True
    if _RX_SOLO_RUMORE.match(t):
        return True
    if _RX_SEVERITY_SHORT.match(t):
        return False
    if len(t) < 12:
        return True
    if _RX_FINISCE_PREP.search(t):
        return True
    if _RX_FINISCE_TRATTINO.search(t):
        return True
    # «… con» senza complemento (no parola dopo l'ultima prep)
    if re.search(r"(?i)\s+con\s*[.!?]\s*$", t):
        return True
    # Troppo corta dopo rimozione lead
    core = re.sub(r"(?i)^come\s+motivo\s+di\s+consulto\s+riferisce\s+", "", t).strip()
    if len(core) < 18 and _RX_FINISCE_PREP.search(core + "."):
        return True
    return False


def filtra_frasi_complete(frasi: List[str]) -> List[str]:
    out: List[str] = []
    for f in frasi:
        t = str(f or "").strip()
        if not t or frase_incompleta(t):
            continue
        out.append(t)
    return out


def reperto_negato(testo: str) -> bool:
    """True se il testo esprime esclusione/assenza sintomatica (non chief complaint)."""
    t = str(testo or "").strip()
    if not t:
        return False
    return bool(_RX_NEGAZIONE_SINTOMO.search(t))


def tronca_all_ultimo_punto_valido(testo: str) -> str:
    """
    Tronca al last periodo valido; elimina code con parola spezzata
    (es. «…indicando u», «…condizione ch…»).
    """
    raw = str(testo or "").strip()
    if not raw:
        return ""
    raw = re.sub(r"(?:\.\.\.|…)+", "", raw).strip()
    parts = re.split(r"(?<=[.!?])\s+|\n+", raw)
    kept: List[str] = []
    for p in parts:
        chunk = p.strip(" ;,")
        if not chunk:
            continue
        if frase_incompleta(chunk) or _RX_PAROLA_SPEZZATA_FIN.search(chunk):
            continue
        if len(chunk) >= 6 and not chunk.endswith((".", "!", "?")):
            chunk += "."
        kept.append(chunk)
    if kept:
        return " ".join(kept).strip()
    # Nessun punto: rimuovi coda spezzata e ripeti
    trimmed = re.sub(
        r"(?i)\s+(?:indicando|condizione|che\s+lo|riferisce)\s+\w{1,4}\s*$",
        "",
        raw,
    ).strip()
    trimmed = re.sub(r"\s+\w{1,2}\s*$", "", trimmed).strip()
    if trimmed and not frase_incompleta(trimmed):
        if not trimmed.endswith((".", "!", "?")):
            trimmed += "."
        return trimmed
    # fallback: prima porzione fino all'ultimo punto prima della coda spezzata
    m = re.search(r"^(.+[.!?])\s+\w{1,3}\s*$", raw, re.S)
    if m:
        cand = m.group(1).strip()
        if not frase_incompleta(cand):
            return cand
    return ""


def pulisci_testo_clinico(testo: str) -> str:
    """Applica filtro frasi incomplete a prosa multi-frase."""
    raw = str(testo or "").strip()
    if not raw:
        return ""
    parts = re.split(r"(?<=[.!?])\s+|\n+", raw)
    kept = filtra_frasi_complete([p.strip() for p in parts if p.strip()])
    out = " ".join(kept).strip()
    if not out:
        out = tronca_all_ultimo_punto_valido(raw)
    return out


def _blob_sintomo(sym: Dict[str, Any]) -> str:
    bits: List[str] = []
    for k in ("dominio", "terminologia_clinica", "voce_paziente"):
        v = str(sym.get(k) or "").strip()
        if v:
            bits.append(v)
    for h in sym.get("hpi") or []:
        t = str(h or "").strip()
        if t:
            bits.append(t)
    soc = sym.get("socrates") if isinstance(sym.get("socrates"), dict) else {}
    for k in ("site", "onset", "timing", "character", "exacerbating_relieving"):
        v = str(soc.get(k) or "").strip()
        if v:
            bits.append(v)
    return " ".join(bits)


def punteggio_dominio_motivo(sym: Dict[str, Any]) -> int:
    """
    Score per motivo primario: preferisce durata attestata, intensità, esplicito motivo;
    penalizza marcatori secondari («inoltre»).
    """
    if not isinstance(sym, dict):
        return -999
    blob = _blob_sintomo(sym)
    if not blob.strip():
        return -999
    if reperto_negato(blob):
        return -200
    score = 0
    if _RX_SECONDARIO.search(blob):
        score -= 40
    if _RX_DURATA_TEMPO.search(blob):
        score += 35
    if _RX_INTENSITA.search(blob):
        score += 20
    if _RX_MOTIVO_ESPLICITO.search(blob):
        score += 50
    soc = sym.get("socrates") if isinstance(sym.get("socrates"), dict) else {}
    if str(soc.get("onset") or "").strip():
        score += 25
    if str(soc.get("timing") or "").strip():
        score += 15
    term = str(sym.get("terminologia_clinica") or "").strip()
    if term and not _RX_SECONDARIO.search(term):
        score += 10
    # Distretto: cervicale/lombare tipicamente motivo; ATM/voce spesso concomitanti
    dom = str(sym.get("dominio") or "").lower()
    if re.search(r"(?i)cervic|collo", dom) or re.search(
        r"(?i)\b(?:incident|fortissim|cervicalgia|whiplash)\b", blob
    ):
        score += 45
    elif re.search(r"(?i)lomb|schiena", dom):
        score += 30
    elif re.search(r"(?i)mastic|mandib|voce|lingua|brux|bite", dom):
        score -= 20
    if re.search(r"(?i)\bfortissim|intensit[aà]\s+descritta\s+come\s+massima\b", blob):
        score += 15
    return score


def seleziona_motivo_lead(normalized: Dict[str, Any]) -> str:
    """Lead motivo dal dominio con score più alto (non il primo del JSON)."""
    sintomi = [
        s for s in (normalized.get("sintomi_attuali") or []) if isinstance(s, dict)
    ]
    if not sintomi:
        return ""
    candidati = [s for s in sintomi if punteggio_dominio_motivo(s) > -100]
    pool = candidati if candidati else sintomi
    ranked = sorted(
        pool,
        key=lambda s: punteggio_dominio_motivo(s),
        reverse=True,
    )
    best = ranked[0]
    if punteggio_dominio_motivo(best) < 0:
        best = pool[0]
    term = str(best.get("terminologia_clinica") or "").strip()
    voce = str(best.get("voce_paziente") or "").strip()
    pick = term or voce
    if pick and _RX_SECONDARIO.search(pick):
        # Prova il primo frammento senza «inoltre»
        pick = re.sub(r"(?i)^\s*inoltre\s+", "", pick).strip()
        pick = re.sub(r"(?i)\briferisce\s+inoltre\s+", "", pick).strip()
    if not pick:
        dom = str(best.get("dominio") or "").strip()
        # Evita «disturbo a livello di cervicale sinistra» (opaco)
        dom_short = re.sub(
            r"(?i)\s+(sinistra|destra|bilaterale)$", "", dom
        ).strip()
        pick = f"dolore/disturbo a livello {dom_short.lower()}" if dom_short else ""
    pick = pulisci_testo_clinico(pick)
    if frase_incompleta(pick):
        # fallback: prima frase completa dal SOCRATES/onset
        soc = best.get("socrates") if isinstance(best.get("socrates"), dict) else {}
        onset = str(soc.get("onset") or "").strip()
        site = str(soc.get("site") or best.get("dominio") or "").strip()
        if site and onset:
            pick = f"{site}: {onset}"
        elif site:
            pick = site
    return pick


def lead_secondario_invalido(lead: str) -> bool:
    """True se il lead non può essere motivo primario (spalla «inoltre», stub, negazione)."""
    t = str(lead or "").strip().lower()
    if not t:
        return True
    if reperto_negato(lead):
        return True
    if _RX_SECONDARIO.search(t):
        return True
    if frase_incompleta(lead):
        return True
    if re.search(r"(?i)^riferisce\s+inoltre", t):
        return True
    # Mash ASR: frammenti corti con «;» / discourse markers
    if t.count(";") >= 2:
        return True
    if re.search(r"(?i)\b(?:cio[eè]|per\s+dire|ho\s+fatto|ho\s+ripreso)\b", t):
        return True
    if re.match(r"(?i)^dopo\s+incidente\s*;", t):
        return True
    if re.search(
        r"(?i)\b(?:quindi\s+sto|veramente\s+io|bloccatissim|pugilat|"
        r"eseguito\s+l|ha\s+quindi|capsulit\w*.{0,40}pied)\b",
        t,
    ):
        return True
    if re.match(
        r"(?i)^(dolore|fastidio)(/fastidio)?\s+(?:dorso-?lombare|cervicale)\s+riferit",
        t,
    ):
        return True
    return False
