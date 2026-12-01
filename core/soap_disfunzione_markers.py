# -*- coding: utf-8 -*-
"""
Marcatori semantici per l'estrazione nodi dalla Sezione O (disfunzione somatica).

Regole:
- Si considerano solo contesti in cui compaiono indicatori di disfunzione somatica
  (rigidità, tensione, dolore, limitazione/perdita di mobilità, asimmetrie e
  deviazioni locali, ecc. e sinonimi).
- Non si attribuiscono nodi a sole segnalazioni strutturali/misurative neutre
  (es. gamba corta / differenza di lunghezza senza marcatori di disfunzione).

Uso: finestra locale attorno alla citazione anatomica (match).
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

# --- Marcatori POSITIVI (disfunzione / segnale clinico rilevante) ---
# Estesi con varianti e sinonimi comuni in italiano clinico.
_DYSFUNCTION_PARTS = [
    # Rigidità / limitazione ROM
    r"rigidit[àa]", r"rigido", r"rigida", r"rigidi", r"rigide", r"irrigid", r"irrigidit",
    r"limitazion", r"limitato", r"limitata", r"limitati", r"limitate",
    r"ridott[ao]?\s+mobilit", r"mobilit[àa]\s+ridott", r"perdita\s+di\s+mobilit",
    r"ipomobilit", r"ipomobile", r"blocc", r"blocco", r"restrizion", r"restrittiv",
    r"rom\s+ridott", r"escursion", r"amplitudine\s+ridott",
    # Tensione / contrattura / ipertono
    r"tensione", r"tensiv", r"iperton", r"contrattur", r"contratturato",
    r"spasm", r"accorciament",
    # Dolore / dolore alla palpazione / iperalgesia
    r"dolor", r"dolorabilit", r"dolente", r"algic", r"algia", r"algie",
    r"palpazion", r"palpabil", r"iperalges", r"allodini", r"evocabil",
    # Asimmetrie / deviazioni LOCALI (accettate come marcatori)
    r"asimmetr", r"dismetr", r"deviazion", r"deviat", r"scolios", r"antalgic",
    r"postura\s+antalgic", r"compensazion",
    r"cifos", r"lordos", r"iperlordos", r"ipercifos", r"ipercifosi", r"iperlordosi",
    # Segni funzionali
    r"instabilit", r"lussazion", r"sublussazion", r"scrosci", r"scrocchi",
    r"scatt", r"scricchiol",
    # Edema / infiammazione locale (spesso rilevante)
    r"edema", r"tumefazion", r"infiamm", r"arross", r"calore\s+locale",
    # Gravità palpatoria / TART in elenchi O (es. «L1 (severa)», «… (moderata)») — senza queste,
    # il fuzzy sulla master scarta righe solo con lieve/moderata/severa tra parentesi.
    r"\blieve\b",
    r"\bmoderat[oa]\b",
    r"\bsever[oa]\b",
]

# Frasi che indicano valutazione strutturale/misurativa senza disfunzione implicita:
# se il match anatomico cade principalmente qui, non estrarre nodo.
_NEUTRAL_BLOCK = [
    r"gamba\s+cort",  # gamba corta, gambe corte
    r"gamba\s+pi[ùu]\s+cort",
    r"gambe\s+di\s+lunghezza\s+divers",
    r"differenza\s+di\s+lunghezza",
    r"discrepanza\s+di\s+lunghezza",
    r"disparit[àa]\s+di\s+lunghezza",
    r"discrepancy",  # referti misti
    r"ineguaglianz",
    r"artificial\s+limb",  # raro
    # Solo accertamento / non clinico-funzionale
    r"\bda\s+confermare\s+con\s+misurazion",
    r"\bda\s+verificare\s+con\s+misurazion",
    r"solo\s+misurazion",
    r"misurazion\s+antropometr",
]

# Asimmetria "globale" / posturale generica senza ancoraggio locale (opzionale: riduce falsi positivi)
_GLOBAL_POSTURE = [
    r"asimmetr\w*\s+postural\w*\s+gener",
    r"postura\s+globale",
    r"postur\w*\s+generale",
    r"bilanciament\w*\s+globale",
]

_DYSFUNCTION_RE = re.compile(
    "|".join(f"(?:{p})" for p in _DYSFUNCTION_PARTS),
    re.IGNORECASE,
)
_NEUTRAL_RE = re.compile("|".join(f"(?:{p})" for p in _NEUTRAL_BLOCK), re.IGNORECASE)
_GLOBAL_RE = re.compile("|".join(f"(?:{p})" for p in _GLOBAL_POSTURE), re.IGNORECASE)


def _normalize_for_match(s: str) -> str:
    if not s:
        return ""
    t = s.lower().replace("'", "'").replace("’", "'")
    return t


def finestra_contesto(testo: str, start: int, end: int, prima: int = 160, dopo: int = 160) -> str:
    """Estrae finestra di caratteri attorno allo span [start, end)."""
    if not testo:
        return ""
    a = max(0, int(start) - prima)
    b = min(len(testo), int(end) + dopo)
    return testo[a:b]


def contesto_indica_disfunzione_somatica(
    testo: str,
    match_start: int,
    match_end: int,
    *,
    prima: int = 160,
    dopo: int = 160,
) -> Tuple[bool, str]:
    """
    True se nella finestra attorno al match compaiono marcatori di disfunzione
    e non prevale un blocco neutro (es. solo gamba corta).

    Ritorna anche una motivazione breve per log/UI.
    """
    if not testo or match_start < 0 or match_end <= match_start:
        return False, "span non valido"

    window = finestra_contesto(testo, match_start, match_end, prima=prima, dopo=dopo)
    wn = _normalize_for_match(window)

    # Blocco: frase solo/m prevalentemente su gamba corta / lunghezze
    span_slice = testo[match_start:match_end]
    if _NEUTRAL_RE.search(wn):
        # Se nella stessa finestra c'è anche un marcatore di disfunzione, prevale il clinico
        if _DYSFUNCTION_RE.search(wn):
            return True, "marcatore disfunzione + contesto misurativo (prevale disfunzione)"
        return False, "contesto misurativo/strutturale (es. gamba corta) senza segni di disfunzione"

    # Asimmetria posturale globale senza altri segni: più conservativo
    if _GLOBAL_RE.search(wn) and not _DYSFUNCTION_RE.search(wn):
        return False, "descrittore posturale globale senza marcatori locali di disfunzione"

    if _DYSFUNCTION_RE.search(wn):
        return True, "marcatore di disfunzione somatica nel contesto"

    return False, "nessun marcatore di disfunzione (dolore/tensione/rigidità/limitazione/asimmetria locale/...)"


def testo_sezione_ha_almeno_un_marcatore(testo: str) -> bool:
    """Utile per gate globale: Sezione O interamente senza alcun marcatore → nessuna estrazione."""
    if not (testo or "").strip():
        return False
    return bool(_DYSFUNCTION_RE.search(_normalize_for_match(testo)))


def posizione_match_in_testo(testo: str, needle: str, case_insensitive: bool = True) -> Optional[Tuple[int, int]]:
    """Prima occorrenza di needle in testo; ritorna (start, end) o None."""
    if not testo or not needle:
        return None
    if case_insensitive:
        t = testo.lower()
        n = needle.lower()
    else:
        t, n = testo, needle
    i = t.find(n)
    if i < 0:
        return None
    return i, i + len(needle)

