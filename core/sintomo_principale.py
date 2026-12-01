# -*- coding: utf-8 -*-
"""
Selezione del sintomo / problema principale dal discorso clinico.

==============================================================================
REGOLA GENERALE = canali di enunciazione (A–E) + HPI/SOCRATES
==============================================================================

0) Contratto HPI (SOCRATES) — prerequisito di precisione per la codifica

   Slot (minimo accettabile: **Sede + Carattere**; meglio + Onset e Severità):

   S  Site          sede anatomica ± lato
   O  Onset         come/quando è iniziato (evento, mese, trauma)
   C  Character     qualità clinica (dolore, rigidità, fascite… — sostantivi,
                    non aggettivi colloquiali tipo «è rigido»)
   R  Radiation     irradiazione / migrazione
   A  Associations  sintomi associati (candidati «emergenti», non primario)
   T  Timing        andamento temporale (notte, crisi, continuo…)
   E  Exacerbating/  cosa peggiora / migliora
      Relieving
   S  Severity      intensità (VAS/NRS / «forte»)

   Canale dice *dove* nasce nel discorso; SOCRATES dice *cosa deve contenere*
   per essere primario preciso e attribuibile (ICD-11 / ICF + vas_condizione).

1) Canale di enunciazione (il paziente raramente apre col motivo esplicito)

   A. Risposta a domanda del terapista
   B. Voce diretta
   C. Cronologia d'esordio
   D. Nota strutturata / referto
   E. Follow-up (non inventare nuovo motivo senza sede)

2) Blocco clinico sostanziale

   Minimo: sede e/o carattere clinico. Preferito: sede + carattere (+ lato).
   Boost: onset, timing, severity, quadro tipizzato (fascite, sciatica…).

3) Rumore da saltare

   Chiacchiere, vitali, solo esame/ROM, sole clausole di compenso.

4) Lateralità

   Lato del segmento primario > controlaterale di compenso.

5) Vietato

   Solo marker rari; inventare da aggettivi; promuovere il solo compenso.

6) Output

   linea, canale, lato, etichetta_corta, socrates, completezza_socrates, preciso
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# --- Compenso / secondarietà -------------------------------------------------

_RX_COMPENSO = re.compile(
    r"(?i)\b("
    r"compenso|compensator\w*|per\s+compens|"
    r"dall['\u2019]altra\s+parte|contro\-?lateral\w*|"
    r"poi\s+anche|anche\s+(?:il|la|a)\s+(?:lato\s+)?(?:destr|sinistr)|"
    r"successivamente\s+(?:anche\s+)?(?:il|la|al|alla)\s+(?:piede\s+)?(?:destr|sinistr)"
    r")\b"
)

_RX_PRIMARIO_ESPLICITO = re.compile(
    r"(?i)\b("
    r"problema\s+(?:principale|al|alla|a|con)|"
    r"motivo\s+(?:di\s+consulto|principale)|"
    r"principalmente|soprattutto|"
    r"lamenta\s+(?:un\s+)?problema|"
    r"sono\s+qui\s+perch[eé]|partiamo\s+(?:dal|dai)\s+(?:sintom|motiv)|"
    r"qual\s+[eè]\s+il\s+problema"
    r")\b"
)

_RX_DOMANDA_TERAPISTA = re.compile(
    r"(?i)\b("
    r"allora\b|ok\s*,?\s*allora|che\s+succede|cosa\s+succede|"
    r"come\s+va|come\s+sta|mi\s+racconti|mi\s+dica|"
    r"partiamo\s+(?:dal|dai)|qual\s+[eè]\s+il\s+problema|"
    r"problema\s+attuale"
    r")\b"
)

_RX_VOCE_DIRETTA = re.compile(
    r"(?i)\b("
    r"ho\s+(?:un\s+)?(?:dolor|problem|fastid)|"
    r"mi\s+fa\s+male|mi\s+fanno\s+male|"
    r"mi\s+sono\s+(?:bloccat|operat|fatto)|"
    r"il\s+problema\s+(?:con|al|alla|è)|"
    r"c['\u2019]?ho\s+(?:un\s+)?(?:dolor|problem)|"
    r"sento\s+(?:dolor|fastid|tir)"
    r")\b"
)

_RX_CRONOLOGIA = re.compile(
    r"(?i)\b("
    r"da\s+(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
    r"settembre|ottobre|novembre|dicembre|\d{4}|anni?\s|mesi?\s|settiman)|"
    r"dopo\s+(?:aver|il|la|un|una|circa)|"
    r"insort[oa]|successivamente|"
    r"camminat\w*|scarpe|tacco|\d+\s*-?\s*\d+\s*km|"
    r"operat[oa]|cadut|incident|massagg\w*|trauma"
    r")\b"
)

_RX_NOTA_STRUTTURATA = re.compile(
    r"(?i)^\s*("
    r"riferisce\b|la\s+pazient[ea]\s+(?:è|e['\u2019]?|riferisce|è\s+stata)|"
    r"il\s+paziente\s+(?:è|e['\u2019]?|riferisce)|"
    r"in\s+data\s+odierna|nell['\u2019]occasione|"
    r"complessivamente\s+sente"
    r")"
)

_RX_FOLLOWUP = re.compile(
    r"(?i)\b("
    r"meglio|peggio|migliorat|peggiorat|persiste|ridott[oa]|"
    r"come\s+(?:va|sta)|rispetto\s+alla\s+(?:volta|presa|visita)|"
    r"torna\s+(?:ad|per)\s+(?:un\s+)?control|"
    r"stabile|invariat"
    r")\b"
)

_RX_RUMORE = re.compile(
    r"(?i)\b("
    r"torino|ferrero|lavor[oa]|maggiorenne|zizzania|prenotaz|"
    r"peso\s*(?:corporeo)?|altezza|pressione|frequenza\s+cardi|"
    r"informazioni\s+ho\s+inserito"
    r")\b"
)

_RX_SOLO_ESAME = re.compile(
    r"(?i)\b("
    r"rotazione\s+interna|rom\b|mobilizzaz|manovra\s+di|"
    r"durante\s+la\s+(?:mobil|valutaz)"
    r")\b"
)

_RX_SEDE = re.compile(
    r"(?i)\b("
    r"pied[ei]|plantare|pianta\s+del\s+piede|tallone|fascit\w*|"
    r"vescicol\w*|vescic\w*|alluc\w*|metatars\w*|avampied\w*|"
    r"cavigli\w*|ginocch\w*|gonalgi\w*|anc[ae]\b|coccig\w*|"
    r"lombalg\w*|lombare\b|rachide|cervical\w*|collo\b|nuca\b|"
    r"dorsal\w*|toracic\w*|schien[ae]\b|spall[ae]\b|gomit\w*|polso\b|mano\b|"
    r"atm\b|mandibol\w*|cefale\w*|emicran\w*|testa\b|glute\w*|fianco\b|"
    r"sciatic\w*|piriform\w*|meralgia\w*|sacroiliac\w*"
    r")\b"
)

_RX_CARATTERE = re.compile(
    r"(?i)\b("
    r"dolor\w*|algie|fastid\w*|rigidit[aà]\b|limitaz\w*|gonfior\w*|edema|"
    r"formicol\w*|parestes\w*|tension\w*|tiragg\w*|blocc\w*|infiamm\w*|"
    r"fascit\w*|vescicol\w*|vescic\w*|sciatic\w*|piriform\w*|"
    r"problem\w*\s+(?:al|alla|a|con)|sintom\w*"
    r")\b"
)

_RX_SINTOMO = _RX_CARATTERE

_RX_IRRADIAZIONE = re.compile(
    r"(?i)\b("
    r"irradi\w*|si\s+(?:sposta|estende|propaga)|verso\s+il|fino\s+(?:alla?|al)|"
    r"scende\s+(?:fino|verso)|risale"
    r")\b"
)

_RX_ASSOCIATI = re.compile(
    r"(?i)\b("
    r"associat\w*|insieme\s+a|oltre\s+a|in\s+pi[uù]|"
    r"poi\s+(?:anche|mi)|anche\s+(?:dolore|fastidio|rigid|al|alla)|"
    r"con\s+conseguente|accompagnat"
    r")\b"
)

_RX_TIMING = re.compile(
    r"(?i)\b("
    r"notte|notturn|mattin|sera|continuo|crisi|episod|"
    r"ogni\s+giorno|a\s+riposo|sotto\s+carico|in\s+carico|"
    r"da\s+(?:aprile|gennaio|mesi|settiman|anni)"
    r")\b"
)

_RX_EXACERB_RELIEVE = re.compile(
    r"(?i)\b("
    r"peggior\w*|miglior\w*|accentu\w*|allevi\w*|"
    r"a\s+riposo|camminand|in\s+piedi|sedut|"
    r"con\s+il\s+movimento|sotto\s+carico|al\s+bisogno"
    r")\b"
)

_RX_SEVERITY = re.compile(
    r"(?i)\b("
    r"vas\b|nrs\b|\d\s*/\s*10|intens\w*|fort\w*|liev\w*|"
    r"moderato|sever\w*|molto\s+male"
    r")\b"
)

_RX_PIEDE = re.compile(
    r"(?i)\b("
    r"pied[ei]|plantare|pianta\s+del\s+piede|tallone|fascit\w*|"
    r"vescicol\w*|vescic\w*|alluc\w*|metatars\w*|avampied\w*"
    r")\b"
)

_RX_SX = re.compile(
    r"(?i)\b(sinistr[oa]|sx|left)\b|"
    r"(?:piede|arto|gamba|lato)\s+sinistr|"
    r"sinistr[oa]\s+(?:piede|arto|gamba)"
)
_RX_DX = re.compile(
    r"(?i)\b(destr[oa]|dx|right)\b|"
    r"(?:piede|arto|gamba|lato)\s+destr|"
    r"destr[oa]\s+(?:piede|arto|gamba)"
)

_SEDI_LABEL: Tuple[Tuple[re.Pattern, str], ...] = (
    (re.compile(r"(?i)\balluc"), "alluce"),
    (re.compile(r"(?i)\bplantare|pianta\s+del\s+piede|fascit"), "piede"),
    (re.compile(r"(?i)\bpied[ei]|tallone|avampied|metatars"), "piede"),
    (re.compile(r"(?i)\bginocch|gonalgi"), "ginocchio"),
    (re.compile(r"(?i)\banc[ae]\b"), "anca"),
    (re.compile(r"(?i)\blombalg|\blombare\b"), "lombare"),
    (re.compile(r"(?i)\bcervical|\bcollo\b"), "collo"),
    (re.compile(r"(?i)\bspall[ae]\b"), "spalla"),
    (re.compile(r"(?i)\bcavigli"), "caviglia"),
    (re.compile(r"(?i)\bcefale|emicran|mal\s+di\s+testa"), "testa"),
    (re.compile(r"(?i)\bcoccig"), "coccige"),
    (re.compile(r"(?i)\bschien[ae]\b"), "schiena"),
    (re.compile(r"(?i)\bglute|piriform"), "gluteo"),
    (re.compile(r"(?i)\bfianco\b"), "fianco"),
)

_CARATTERE_LABEL: Tuple[Tuple[re.Pattern, str], ...] = (
    (re.compile(r"(?i)\bfascit"), "fascite"),
    (re.compile(r"(?i)\bvescicol|vescic"), "vescica"),
    (re.compile(r"(?i)\brigidit[aà]"), "rigidità"),
    (re.compile(r"(?i)\blimitaz"), "limitazione"),
    (re.compile(r"(?i)\bformicol|parestes"), "formicolio"),
    (re.compile(r"(?i)\bgonfior|edema"), "gonfiore"),
    (re.compile(r"(?i)\btiragg"), "tiraggio"),
    (re.compile(r"(?i)\bdolor|algie|fastid"), "dolore"),
)

CANALE_A_TERAPISTA = "A_terapista"
CANALE_B_VOCE = "B_voce_diretta"
CANALE_C_CRONOLOGIA = "C_cronologia"
CANALE_D_NOTA = "D_nota"
CANALE_E_FOLLOWUP = "E_followup"
CANALE_IGNOTO = "ignoto"

SOCRATES_KEYS = (
    "site",
    "onset",
    "character",
    "radiation",
    "associations",
    "timing",
    "exacerbating_relieving",
    "severity",
)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _label_sede(text: str) -> str:
    t = _norm(text)
    for rx, lab in _SEDI_LABEL:
        if rx.search(t):
            return lab
    return ""


def _label_carattere(text: str) -> str:
    t = _norm(text)
    for rx, lab in _CARATTERE_LABEL:
        if rx.search(t):
            return lab
    return ""


def lato_da_testo(text: str) -> str:
    """
    Restituisce 'sinistro' | 'destro' | ''.
    Se compaiono entrambi, preferisce il lato del segmento primario.
    """
    t = _norm(text)
    if not t:
        return ""
    low = t.lower()
    has_sx = bool(_RX_SX.search(low))
    has_dx = bool(_RX_DX.search(low))
    if has_sx and not has_dx:
        return "sinistro"
    if has_dx and not has_sx:
        return "destro"
    if not (has_sx and has_dx):
        return ""

    parts = re.split(r"(?<=[.;)])\s+|\s+[–—\-]\s+|,\s*(?=poi\s+|anche\s+)", low)
    if len(parts) < 2:
        parts = re.split(r"\s+\(\s*|\s+\)\s*", low)
    primary_side = ""
    for part in parts:
        p = part.strip()
        if not p:
            continue
        if _RX_COMPENSO.search(p) and not _RX_PRIMARIO_ESPLICITO.search(p):
            continue
        sx = bool(_RX_SX.search(p))
        dx = bool(_RX_DX.search(p))
        if sx and not dx:
            return "sinistro"
        if dx and not sx:
            return "destro"
        if not primary_side:
            m_sx = _RX_SX.search(p)
            m_dx = _RX_DX.search(p)
            if m_sx and m_dx:
                primary_side = "sinistro" if m_sx.start() < m_dx.start() else "destro"
            elif m_sx:
                primary_side = "sinistro"
            elif m_dx:
                primary_side = "destro"
    if primary_side:
        return primary_side
    m_sx = _RX_SX.search(low)
    m_dx = _RX_DX.search(low)
    if m_sx and m_dx:
        return "sinistro" if m_sx.start() < m_dx.start() else "destro"
    return ""


def estrai_slot_socrates(text: str, *, lato_override: str = "") -> Dict[str, str]:
    """Estrae slot HPI/SOCRATES (valori brevi). Slot assenti → ''."""
    t = _norm(text)
    empty = {k: "" for k in SOCRATES_KEYS}
    if not t:
        return empty

    sede = _label_sede(t)
    lato = (lato_override or "").strip() or lato_da_testo(t)
    site = sede
    if sede and lato:
        fem = sede in ("spalla", "caviglia", "anca", "schiena", "testa")
        if lato == "sinistro":
            site = f"{sede} {'sinistra' if fem else 'sinistro'}"
        elif lato == "destro":
            site = f"{sede} {'destra' if fem else 'destro'}"

    onset = ""
    m_on = _RX_CRONOLOGIA.search(t)
    if m_on:
        onset = _norm(t[max(0, m_on.start() - 5) : m_on.end() + 40])[:80]

    character = _label_carattere(t)
    radiation = "sì" if _RX_IRRADIAZIONE.search(t) else ""
    associations = "sì" if _RX_ASSOCIATI.search(t) else ""
    timing = ""
    m_tm = _RX_TIMING.search(t)
    if m_tm:
        timing = m_tm.group(0).lower()
    ex_rel = ""
    m_ex = _RX_EXACERB_RELIEVE.search(t)
    if m_ex:
        ex_rel = m_ex.group(0).lower()
    severity = ""
    m_sv = _RX_SEVERITY.search(t)
    if m_sv:
        severity = m_sv.group(0).lower()

    return {
        "site": site,
        "onset": onset,
        "character": character,
        "radiation": radiation,
        "associations": associations,
        "timing": timing,
        "exacerbating_relieving": ex_rel,
        "severity": severity,
    }


def completezza_socrates(slots: Dict[str, str]) -> int:
    """Quanti slot SOCRATES sono valorizzati (0–8)."""
    if not isinstance(slots, dict):
        return 0
    return sum(1 for k in SOCRATES_KEYS if str(slots.get(k) or "").strip())


def e_sintomo_preciso_socrates(text: str, slots: Optional[Dict[str, str]] = None) -> bool:
    """True se sede + carattere clinico (minimo HPI per codifica)."""
    s = slots or estrai_slot_socrates(text)
    return bool(str(s.get("site") or "").strip() and str(s.get("character") or "").strip())


_RX_SEDE_CON_LATO = re.compile(
    r"(?i)\b(?:"
    r"(?P<sede1>pied[ei]|plantare|pianta(?:\s+del\s+piede)?|fascit\w*|vescic\w*|"
    r"tallone|alluc\w*|avampied\w*|ginocch\w*|gonalgi\w*|anc[ae]|cavigli\w*|"
    r"lombare|lombalg\w*|cervical\w*|spall[ae]|glute\w*|fianco)"
    r"\s+(?P<lato1>sinistr\w*|destr\w*|sx|dx)"
    r"|"
    r"(?P<lato2>sinistr\w*|destr\w*|sx|dx)\s+"
    r"(?P<sede2>pied[ei]|plantare|pianta|fascit\w*|vescic\w*|tallone|alluc\w*|"
    r"ginocch\w*|anc[ae]|cavigli\w*|lombare|cervical\w*|spall[ae]|glute\w*|fianco)"
    r")\b"
)


def lato_vicino_sede(text: str, *, max_chars: int = 8000) -> str:
    """
    Lateralità agganciata alla sede (es. «plantare sinistra»), non al primo
    destro/sinistro del grezzo (ernia, scarpe, ecc.).
    """
    raw = _norm(text)[:max_chars]
    if not raw:
        return ""
    votes_sx = 0
    votes_dx = 0
    for m in _RX_SEDE_CON_LATO.finditer(raw):
        lato_raw = m.group("lato1") or m.group("lato2") or ""
        # salta ernia / distretti non MSK del match se contesto ernia
        win = raw[max(0, m.start() - 30) : m.end() + 30]
        if re.search(r"(?i)\bernia\b", win):
            continue
        if lato_raw.lower().startswith("sinistr") or lato_raw.lower() == "sx":
            votes_sx += 1
        elif lato_raw.lower().startswith("destr") or lato_raw.lower() == "dx":
            votes_dx += 1
    if votes_sx > votes_dx:
        return "sinistro"
    if votes_dx > votes_sx:
        return "destro"
    # fallback: finestre strette (±35) attorno alle sedi
    for m in _RX_SEDE.finditer(raw):
        tight = raw[max(0, m.start() - 35) : m.end() + 35]
        if re.search(r"(?i)\bernia\b", tight):
            continue
        sx = bool(_RX_SX.search(tight))
        dx = bool(_RX_DX.search(tight))
        if sx and not dx:
            votes_sx += 1
        elif dx and not sx:
            votes_dx += 1
    if votes_sx > votes_dx:
        return "sinistro"
    if votes_dx > votes_sx:
        return "destro"
    return ""


def e_clausola_compenso(text: str) -> bool:
    return bool(_RX_COMPENSO.search(text or ""))


def e_blocco_clinico(text: str) -> bool:
    """Sede e/o carattere: minimo per candidarsi."""
    s = _norm(text)
    if len(s) < 8:
        return False
    return bool(_RX_SEDE.search(s) or _RX_CARATTERE.search(s))


def e_rumore_apertura(text: str) -> bool:
    """True se chiacchiere/vitals/esame senza lamento primario."""
    s = _norm(text)
    if not s:
        return True
    if e_blocco_clinico(s) and not (
        _RX_RUMORE.search(s) and not _RX_SEDE.search(s) and not _RX_CARATTERE.search(s)
    ):
        if _RX_SOLO_ESAME.search(s) and not _RX_CARATTERE.search(s):
            return True
        return False
    if _RX_RUMORE.search(s) and not e_blocco_clinico(s):
        return True
    if _RX_SOLO_ESAME.search(s) and not _RX_CARATTERE.search(s):
        return True
    return not e_blocco_clinico(s)


def classifica_canale_enunciazione(text: str) -> str:
    """Canale A–E o ignoto (priorità: D nota > A > B > C > E)."""
    s = _norm(text)
    if not s:
        return CANALE_IGNOTO
    if _RX_NOTA_STRUTTURATA.search(s):
        return CANALE_D_NOTA
    if _RX_DOMANDA_TERAPISTA.search(s) and e_blocco_clinico(s):
        return CANALE_A_TERAPISTA
    if _RX_VOCE_DIRETTA.search(s) or _RX_PRIMARIO_ESPLICITO.search(s):
        return CANALE_B_VOCE
    if _RX_CRONOLOGIA.search(s) and e_blocco_clinico(s):
        return CANALE_C_CRONOLOGIA
    if _RX_FOLLOWUP.search(s):
        return CANALE_E_FOLLOWUP
    if _RX_DOMANDA_TERAPISTA.search(s):
        return CANALE_A_TERAPISTA
    return CANALE_IGNOTO


def priorita_linea_sintomo(line: str) -> int:
    """Più basso = più primario. Canale + completezza SOCRATES."""
    s = _norm(line).lower()
    if not s:
        return 99
    if e_clausola_compenso(s) and not _RX_PRIMARIO_ESPLICITO.search(s):
        return 40
    if e_rumore_apertura(s):
        return 50
    if _RX_SOLO_ESAME.search(s) and not re.search(r"(?i)\b(dolor|fastid|algie|problem)", s):
        return 35

    score = 12
    canale = classifica_canale_enunciazione(s)
    slots = estrai_slot_socrates(s)
    n_soc = completezza_socrates(slots)

    if _RX_PRIMARIO_ESPLICITO.search(s) or re.search(r"(?i)motivo\s+di\s+consulto", s):
        score -= 8
    if canale == CANALE_B_VOCE:
        score -= 5
    elif canale == CANALE_A_TERAPISTA:
        score -= 4
    elif canale == CANALE_C_CRONOLOGIA:
        score -= 4
    elif canale == CANALE_D_NOTA:
        score -= 3
    elif canale == CANALE_E_FOLLOWUP:
        score += 4

    if slots.get("site"):
        score -= 3
    if slots.get("character"):
        score -= 3
    if e_sintomo_preciso_socrates(s, slots):
        score -= 2
    score -= min(4, max(0, n_soc - 2))

    if re.search(r"(?i)\bfascit|vescicola|vescica|plantare|pianta\s+del\s+piede", s):
        score -= 4
    if re.search(r"(?i)\bsciatic|piriform|lombalg|cervicalg|gonalgi|meralgia", s):
        score -= 3
    if _RX_PIEDE.search(s) and re.search(
        r"(?i)\b(da\s+aprile|camminat|scarpe|tacco|8\s*-?\s*10\s*km|problema\s+al\s+piede)",
        s,
    ):
        score -= 2

    return score


def scegli_linea_sintomo_principale(lines: List[str]) -> str:
    candidati = [_norm(x) for x in (lines or []) if _norm(x)]
    if not candidati:
        return ""
    ranked = sorted(candidati, key=lambda x: (priorita_linea_sintomo(x), candidati.index(x)))
    return ranked[0]


def _spezza_candidati_grezzo(transcript: str, *, max_chars: int = 2800) -> List[str]:
    raw = re.sub(r"\d{1,2}:\d{2}\s*", " ", str(transcript or ""))
    raw = re.sub(r"\s+", " ", raw).strip()
    if not raw:
        return []
    head = raw[:max_chars]
    parts = re.split(r"(?<=[\.\?\!;])\s+|\s+[–—]\s+", head)
    out: List[str] = []
    buf = ""
    for p in parts:
        t = _norm(p)
        if not t:
            continue
        if len(t) < 25 and buf:
            buf = _norm(buf + " " + t)
            if e_blocco_clinico(buf) or len(buf) > 80:
                out.append(buf)
                buf = ""
            continue
        if buf:
            out.append(buf)
            buf = ""
        if e_rumore_apertura(t) and not e_blocco_clinico(t):
            continue
        out.append(t)
    if buf:
        out.append(buf)
    return out


def seleziona_sintomo_principale_da_grezzo(transcript: str) -> Dict[str, Any]:
    """
    Canali A–E + SOCRATES sull'apertura del grezzo.

    Chiavi: linea, canale, lato, etichetta_corta, socrates,
    completezza_socrates, preciso.
    """
    raw = re.sub(r"\d{1,2}:\d{2}\s*", " ", str(transcript or ""))
    raw = re.sub(r"\s+", " ", raw).strip()
    visto_domanda = bool(_RX_DOMANDA_TERAPISTA.search(raw[:500]))

    candidati = _spezza_candidati_grezzo(transcript)
    clinici = [c for c in candidati if e_blocco_clinico(c)]
    non_compenso = [
        c
        for c in clinici
        if not (e_clausola_compenso(c) and not _RX_PRIMARIO_ESPLICITO.search(c))
    ]
    precisi = [c for c in (non_compenso or clinici) if e_sintomo_preciso_socrates(c)]
    pool = precisi or non_compenso or clinici
    linea = scegli_linea_sintomo_principale(pool) if pool else ""

    if visto_domanda and candidati:
        after = [
            c
            for c in candidati
            if e_blocco_clinico(c)
            and not (e_clausola_compenso(c) and not _RX_PRIMARIO_ESPLICITO.search(c))
        ]
        after_p = [c for c in after if e_sintomo_preciso_socrates(c)]
        choose = after_p or after
        if choose:
            linea = scegli_linea_sintomo_principale(choose)

    if visto_domanda and linea:
        canale = CANALE_A_TERAPISTA
    else:
        canale = classifica_canale_enunciazione(linea or raw[:400])

    apertura = raw[:2200]
    contesto = _norm((linea or "") + " " + apertura)
    lato = (lato_da_testo(linea) if linea else "") or ""
    # Preferisci sempre lateralità agganciata alla sede (plantare sinistra ≠ ernia dx)
    lato_sede = lato_vicino_sede(raw, max_chars=8000)
    if lato_sede:
        lato = lato_sede
    elif not lato:
        lato = lato_da_testo(apertura)
    slots = estrai_slot_socrates(contesto if linea else "", lato_override=lato)
    if linea and not slots.get("site"):
        slots = estrai_slot_socrates(apertura, lato_override=lato)
    if lato and slots.get("site") and not re.search(r"(?i)sinistr|destr", slots["site"]):
        slots = estrai_slot_socrates(
            (linea or "") + " " + slots.get("site", ""), lato_override=lato
        )
        if not slots.get("site"):
            slots = estrai_slot_socrates(contesto, lato_override=lato)

    etichetta = ""
    if linea:
        etichetta = etichetta_problema_corta(linea, lato_override=lato) or etichetta_problema_corta(
            apertura, lato_override=lato
        )
        if slots.get("character") and slots.get("site"):
            ch = slots["character"]
            st = slots["site"]
            etichetta = f"{ch} {st}" if ch not in st else st

    return {
        "linea": linea,
        "canale": canale,
        "lato": lato,
        "etichetta_corta": etichetta,
        "socrates": slots,
        "completezza_socrates": completezza_socrates(slots),
        "preciso": e_sintomo_preciso_socrates(linea or apertura, slots),
    }


def _fmt_problema(art: str, sede: str, lato: str = "", fem: bool = False) -> str:
    if art.endswith("'"):
        nucleo = f"problema {art}{sede}"
    else:
        nucleo = f"problema {art} {sede}"
    if lato == "sinistro":
        return f"{nucleo} {'sinistra' if fem else 'sinistro'}"
    if lato == "destro":
        return f"{nucleo} {'destra' if fem else 'destro'}"
    return nucleo


def etichetta_problema_corta(text: str, lato_override: str = "") -> str:
    t = _norm(text)
    if not t:
        return ""
    lato = (lato_override or "").strip() or lato_da_testo(t)
    if re.search(r"(?i)\balluce\b|\balluci\b", t):
        if re.search(r"(?i)\bdolor", t):
            base = "dolore all'alluce"
        else:
            base = "problema all'alluce"
        if lato == "sinistro":
            return f"{base} sinistro"
        if lato == "destro":
            return f"{base} destro"
        return base
    piede = etichetta_piede_principale(t, lato_override=lato)
    if piede:
        return piede
    sedi: Tuple[Tuple[re.Pattern, str, str, bool], ...] = (
        (re.compile(r"(?i)\bginocch|gonalgi"), "ginocchio", "al", False),
        (re.compile(r"(?i)\banc[ae]\b"), "anca", "all'", True),
        (re.compile(r"(?i)\blombalg|\blombare\b"), "lombare", "al", False),
        (re.compile(r"(?i)\bcervical|\bcollo\b"), "collo", "al", False),
        (re.compile(r"(?i)\bspall[ae]\b"), "spalla", "alla", True),
        (re.compile(r"(?i)\bcavigli"), "caviglia", "alla", True),
        (re.compile(r"(?i)\bcefale|emicran|mal\s+di\s+testa"), "testa", "alla", True),
        (re.compile(r"(?i)\bcoccig"), "coccige", "al", False),
        (re.compile(r"(?i)\bschien[ae]\b"), "schiena", "alla", True),
    )
    for rx, lab, a, f in sedi:
        if rx.search(t):
            return _fmt_problema(a, lab, lato, f)
    return ""


def etichetta_piede_principale(text: str, lato_override: str = "") -> str:
    t = text or ""
    if re.search(r"(?i)\balluce\b|\balluci\b", t) and not re.search(
        r"(?i)\b(pied[ei]|plantare|fascit|vescic)", t
    ):
        return ""
    if not _RX_PIEDE.search(t):
        return ""
    lato = (lato_override or "").strip() or lato_da_testo(t)
    if lato == "sinistro":
        return "problema al piede sinistro"
    if lato == "destro":
        return "problema al piede destro"
    return "problema al piede"


_RX_PRIMARIO_DISCORSO = _RX_PRIMARIO_ESPLICITO
