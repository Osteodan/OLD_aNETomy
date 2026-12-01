# -*- coding: utf-8 -*-
"""
Estrazione euristica (nodo, TART 1–3) da trascrizioni vocali libere / ASR rumorose.

Complementare a soap_valori_scanditi (righe tabellari). Copre:
- Base anatomica + righe corte: Destra/Sinistra/Mediale/Laterale/Bilaterale + 1–3
- Vertebre C/D/L con valore attaccato o spaziato (es. D102, D 10 2, «di 10 2», «Di. 4»)
- Coppie verbali «due a destra, uno a sinistra» su qualsiasi base anatomica rilevata nel contesto
"""
from __future__ import annotations

import re
from typing import Callable, Dict, List, Optional, Tuple

_FILLER_SOLO = re.compile(
    r"^(sicuramente|poi|anche|qui|nelle|guardiamo|diciamo|abbiamo|eccolo|"
    r"di|disse|poi\?|ancora|comunque|allora|sì|no|ok|eh|mh|tipo|nelle)\s*\.?\s*$",
    re.IGNORECASE,
)

# Righe corte: laterale destra/sinistra + varianti; bilaterale; mediale/laterale (comparto)
_LATERALE_O_COMPARTO = re.compile(
    r"^\s*(?P<lat>destro|destra|sinistro|sinistra|dx|sn|d\.|s\.|"
    r"bilaterale|entrambi|ambo|"
    r"mediale|laterale|mediano|mediana)\s*(?P<v>[123])\s*$",
    re.IGNORECASE,
)

_PAROLE_NUM = {"uno": 1, "due": 2, "tre": 3}

# Due coppie numeri verbal + destra/sinistra (stesso blocco)
_VERBALE_DOPPIA = re.compile(
    r"(?P<w1>uno|due|tre)\s+a\s+(?P<l1>destra|destro|sinistra|sinistro)"
    r".*?"
    r"(?P<w2>uno|due|tre)\s+a\s+(?P<l2>destra|destro|sinistra|sinistro)",
    re.IGNORECASE | re.DOTALL,
)

# C7 + 3 senza spazio (ordine: D12/D11/D10 prima di D1–D9 a due cifre)
_VERT_MERGED = re.compile(
    r"(?P<v>C[1-8]|D(?:12|11|10|[1-9])|L[1-5])(?P<t>[123])\b",
    re.IGNORECASE,
)

# D spaziato, Di ASR, «di 10 2» in contesto dorsale
_D_SPACIATO = re.compile(
    r"\bD\s*(\d{1,2})\s+([123])\b",
    re.IGNORECASE,
)
_DI_ASR = re.compile(
    r"\bDi\s*\.?\s*(\d{1,2})\s+([123])\b",
    re.IGNORECASE,
)
# «guardiamo di 10 2», «livello di 4 2» — "di" minuscolo dopo parola chiave
# «livello di 4 2», «segmento di 10 2»
_DI_LIVELLO_DI = re.compile(
    r"\b(?:livello|segmento)\s+di\s+(\d{1,2})\s+([123])\b",
    re.IGNORECASE,
)
# «guardiamo di 10 2», «vediamo di 4 1»
_DI_VERBO = re.compile(
    r"\b(?:guardiamo|vediamo)\s+di\s+(\d{1,2})\s+([123])\b",
    re.IGNORECASE,
)

# Riga quasi solo: «Di 4» o «D. 4» con valore (ASR)
_RIGA_SOLO_DI_D = re.compile(
    r"^\s*(?:D|D\.|Di|di)\s*\.?\s*(\d{1,2})\s+([123])\s*$",
    re.IGNORECASE,
)

# Normalizza nomi base per output (allineamento a master)
_BASE_ALIASES: List[Tuple[str, str]] = [
    (r"\baponeurosi\s+plantare\b", "Aponeurosi plantare"),
    (r"\bplantare\b", "Aponeurosi plantare"),
    (r"\bsoleo\b", "Muscolo soleo"),
    (r"\bfascia\s+lata\b", "Fascia lata"),
    (r"\bfascia\s+iliaca\b", "Fascia iliaca"),
    (r"\bfascia\s+crurale\b", "Fascia crurale"),
    (r"\bfascia\s+cervicale\s+superficiale\b", "Fascia cervicale superficiale"),
    (r"\bcapsula\s+articolare\s+del\s+ginocchio\b", "Capsula articolare del ginocchio"),
    (r"\bclavicola\b", "Clavicola"),
]


def _normalizza_base_anatomica(frag: str) -> str:
    """Estrae un nome base riconosciuto dal frammento; altrimenti strip."""
    f = (frag or "").strip()
    if len(f) < 4:
        return f
    low = f.lower()
    for pat, nome in _BASE_ALIASES:
        if re.search(pat, low, re.IGNORECASE):
            return nome
    return f.strip()


def _segmenti(testo: str) -> List[str]:
    if not (testo or "").strip():
        return []
    pezzi = re.split(r"(?<=[.!?])\s+|\s*\n\s*", testo)
    return [p.strip() for p in pezzi if (p or "").strip()]


def _lat_comparto_to_suffix(lat: str) -> str:
    x = lat.lower().strip().rstrip(".")
    if x in ("destro", "destra", "d.", "dx"):
        return "DX"
    if x in ("sinistro", "sinistra", "s.", "sn"):
        return "SN"
    if x in ("bilaterale", "entrambi", "ambo"):
        return "BILATERALE"
    if x in ("mediale", "mediano", "mediana"):
        return "MEDIALE"
    if x in ("laterale",):
        return "LATERALE"
    return "DX"


def _base_valida(s: str) -> bool:
    s = (s or "").strip()
    if len(s) < 8:
        return False
    if _FILLER_SOLO.match(s):
        return False
    if _LATERALE_O_COMPARTO.match(s):
        return False
    return True


def _solo_vertebra_corta(s: str) -> bool:
    s = s.strip()
    return bool(re.match(r"^(C[1-8]|D(?:[1-9]|1[0-2])|L[1-5])\??\s*$", s, re.I))


def _trova_base_anatomica_prima_di(testo: str, pos: int, max_chars: int = 400) -> str:
    """Testo prima di pos: ultima frase con alias anatomico."""
    start = max(0, pos - max_chars)
    chunk = testo[start:pos]
    for fr in reversed(re.split(r"(?<=[.!?])\s+|\n+", chunk)):
        fr = fr.strip()
        if len(fr) < 3:
            continue
        nb = _normalizza_base_anatomica(fr)
        if nb != fr.strip() or any(
            k in fr.lower()
            for k in (
                "capsula",
                "fascia",
                "aponeurosi",
                "ginocchio",
                "plantare",
                "soleo",
                "clavicola",
                "rotazione",
                "fibbie",
                "lombare",
                "cervical",
            )
        ):
            return nb
    return ""


def _estrai_D_avanzato(testo: str, put: Callable[[str, int], None]) -> None:
    """Regole extra per dorsali: D 10 2, Di 10 2, livello di 4 2, riga «Di 4 2»."""
    for rx in (_D_SPACIATO, _DI_ASR):
        for m in rx.finditer(testo):
            lvl = int(m.group(1))
            if 1 <= lvl <= 12:
                put(f"D{lvl}", int(m.group(2)))

    for rx in (_DI_LIVELLO_DI, _DI_VERBO):
        for m in rx.finditer(testo):
            lvl = int(m.group(1))
            if 1 <= lvl <= 12:
                put(f"D{lvl}", int(m.group(2)))

    for raw in testo.splitlines():
        s = raw.strip().rstrip(".!?")
        m = _RIGA_SOLO_DI_D.match(s)
        if m:
            lvl = int(m.group(1))
            if 1 <= lvl <= 12:
                put(f"D{lvl}", int(m.group(2)))


def estrai_coppie_da_trascrizione_libera(testo: str) -> List[Tuple[str, int]]:
    if not (testo or "").strip():
        return []

    acc: Dict[str, int] = {}
    order: List[str] = []

    def put(nome: str, val: int) -> None:
        nome = (nome or "").strip()
        if len(nome) < 1:
            return
        if nome not in acc:
            order.append(nome)
        acc[nome] = int(val)

    segs = _segmenti(testo)
    base: Optional[str] = None

    for raw in segs:
        s = (raw or "").strip().rstrip(".!?").strip()
        if not s:
            continue
        mlat = _LATERALE_O_COMPARTO.match(s)
        if mlat and base and _base_valida(base):
            suff = _lat_comparto_to_suffix(mlat.group("lat"))
            val = int(mlat.group("v"))
            b = _normalizza_base_anatomica(base)
            if suff == "BILATERALE":
                put(f"{b.strip()} DX", val)
                put(f"{b.strip()} SN", val)
            elif suff == "MEDIALE":
                put(f"{b.strip()} Mediale DX", val)
                put(f"{b.strip()} Mediale SN", val)
            elif suff == "LATERALE":
                put(f"{b.strip()} Laterale DX", val)
                put(f"{b.strip()} Laterale SN", val)
            else:
                put(f"{b.strip()} {suff}", val)
            continue
        if mlat and not base:
            continue
        if not mlat and _base_valida(s) and not _solo_vertebra_corta(s):
            low = s.lower()
            if any(
                k in low
                for k in (
                    "capsula",
                    "fascia",
                    "aponeurosi",
                    "ginocchio",
                    "plantare",
                    "soleo",
                    "clavicola",
                    "rotazione",
                    "fibbie",
                    "lombare",
                    "cervical",
                )
            ) or re.search(r"\b(?:C[1-8]|D(?:[1-9]|1[0-2])|L[1-5])\b", s, re.I):
                base = s
            elif len(s) > 40:
                base = s

    # Coppia verbale doppia: base = testo prima del match
    for mv in _VERBALE_DOPPIA.finditer(testo):
        pos = mv.start()
        base_v = _trova_base_anatomica_prima_di(testo, pos)
        if not base_v:
            base_v = "Aponeurosi plantare" if "plantare" in testo.lower() else ""
        if not base_v:
            continue
        base_v = _normalizza_base_anatomica(base_v)
        w1, l1 = mv.group("w1").lower(), mv.group("l1").lower()
        w2, l2 = mv.group("w2").lower(), mv.group("l2").lower()
        v1 = _PAROLE_NUM.get(w1, 0)
        v2 = _PAROLE_NUM.get(w2, 0)
        if not (v1 and v2):
            continue
        if "destr" in l1:
            put(f"{base_v} DX", v1)
        else:
            put(f"{base_v} SN", v1)
        if "destr" in l2:
            put(f"{base_v} DX", v2)
        else:
            put(f"{base_v} SN", v2)

    for m in _VERT_MERGED.finditer(testo):
        raw_v = m.group("v").upper()
        val = int(m.group("t"))
        put(raw_v, val)

    _estrai_D_avanzato(testo, put)

    tlow = testo.lower()
    if not any("ginocchio" in k.lower() for k in acc) and "ginocchio" in tlow and "capsula" in tlow:
        matches = list(_LATERALE_O_COMPARTO.finditer(testo))
        if len(matches) >= 2:
            for mm in matches:
                suff = _lat_comparto_to_suffix(mm.group("lat"))
                val = int(mm.group("v"))
                if suff in ("BILATERALE", "MEDIALE", "LATERALE"):
                    continue
                put(f"Capsula articolare del ginocchio {suff}", val)

    return [(n, acc[n]) for n in order]


def usare_trascrizione_libera(coppie: List[Tuple[str, int]]) -> bool:
    return len(coppie) >= 1


def unisci_coppie_senza_duplicati(
    a: List[Tuple[str, int]], b: List[Tuple[str, int]]
) -> List[Tuple[str, int]]:
    acc: Dict[str, int] = {}
    order: List[str] = []
    for nome, val in a + b:
        if nome not in acc:
            order.append(nome)
        acc[nome] = val
    return [(n, acc[n]) for n in order]
