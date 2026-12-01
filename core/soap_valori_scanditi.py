# -*- coding: utf-8 -*-
"""
Estrazione di coppie (nodo anatomico, valore 0–3) da testo dettato / incolonnato
es.: «Aponeurosi plantare DX\\t1», «D12\\t3», «L3    2» (valore in coda riga).

Usato quando il terapista incolla una **griglia di valutazione** (nome nodo master +
coefficiente Tc/TART su una riga).
"""
from __future__ import annotations

import re
from typing import List, Tuple

def _split_riga_nodo_valore(line: str) -> Tuple[str, int] | None:
    """
    Riconosce coppia (nome, 0–3) a fine riga:
    - «Nome 1» / «Nome\\t2» (spazio o tab prima della cifra)
    - «Nome: 1» / «Nome:2» (due punti, comune in elenchi «Valutazione osteopatica»)
    """
    line = (line or "").strip()
    if not line or len(line) < 3:
        return None
    # Formato «Struttura: 2» (esclude righe con [non specificato] o testo dopo il numero)
    m = re.match(r"^(?P<nome>[^:]+):\s*([0-3])\s*$", line)
    if m:
        nome = m.group("nome").strip()
        if len(nome) >= 1:
            return nome, int(m.group(2))
    # Formato classico: ultimo spazio/tab prima della cifra TART (incluso 0 = assente)
    m = re.match(r"^(?P<nome>.+)[\t ]+([0-3])\s*$", line)
    if not m:
        return None
    nome = m.group("nome").strip().rstrip(":")
    if len(nome) < 1:
        return None
    return nome, int(m.group(2))


_VSEG_PLURI = re.compile(r"^(C[1-8]|D(?:12|11|10|[1-9])|L[1-5])$", re.I)


def _canon_token_vertebra(p: str) -> str:
    p = (p or "").strip()
    m = re.match(r"^([CDL])(\d+)$", p, re.I)
    if not m:
        return p
    return m.group(1).upper() + m.group(2)


def _espandi_coppie_vertebre_multiple(coppie: List[Tuple[str, int]]) -> List[Tuple[str, int]]:
    """
    «D10, D11: 2» → due coppie (D10,2), (D11,2). Solo se tutti i segmenti comma-separated sono vertebre.
    """
    out: List[Tuple[str, int]] = []
    for nome, val in coppie:
        parti = [p.strip() for p in nome.split(",") if p.strip()]
        if len(parti) >= 2 and all(_VSEG_PLURI.match(p) for p in parti):
            for p in parti:
                out.append((_canon_token_vertebra(p), val))
        else:
            out.append((nome, val))
    return out


def estrai_coppie_nodo_valore_da_testo(testo: str) -> List[Tuple[str, int]]:
    """
    Per ogni riga non vuota, se termina con 0–3 separato da spazio/tab dal nome,
    restituisce (nome_nodo, valore). Righe non conformi ignorate.
    In caso di nome duplicato, prevale l'ultima occorrenza.
    """
    if not (testo or "").strip():
        return []
    seen: dict[str, int] = {}
    order: List[str] = []
    for raw in testo.splitlines():
        pair = _split_riga_nodo_valore(raw)
        if not pair:
            continue
        nome, val = pair
        if nome not in seen:
            order.append(nome)
        seen[nome] = val
    merged = [(n, seen[n]) for n in order]
    expanded = _espandi_coppie_vertebre_multiple(merged)
    seen_f: dict[str, int] = {}
    order_f: List[str] = []
    for nome, val in expanded:
        if nome not in seen_f:
            order_f.append(nome)
        seen_f[nome] = val
    return [(n, seen_f[n]) for n in order_f]


def riga_ha_tab_prima_del_valore(line: str) -> bool:
    """True se la riga contiene tab prima della cifra finale 0–3."""
    line = (line or "").strip()
    if "\t" not in line:
        return False
    return bool(re.search(r"\t+\s*[0-3]\s*$", line))


def riga_ha_multispazio_prima_del_valore(line: str) -> bool:
    """True se ci sono 2+ spazi prima del grado (incolla da foglio / colonna allineata)."""
    line = (line or "").strip()
    return bool(re.search(r"  +[0-3]\s*$", line))


def _nome_semigriglia_valutazione(nome: str) -> bool:
    """
    Evita falsi positivi su una sola riga tipo «va meglio oggi 2»: richiede pattern da griglia.
    """
    n = (nome or "").strip()
    if len(n) < 2:
        return False
    if _VSEG_PLURI.match(n):
        return True
    low = n.lower()
    if " dx" in low or low.endswith(" dx") or " sn" in low or low.endswith(" sn"):
        return True
    hints = (
        "fascia",
        "aponeurosi",
        "capsula",
        "articolare",
        "pube",
        "clavicola",
        "sfeno",
        "glute",
        "gleno",
        "endotorac",
        "iliac",
        "lamina",
        "toracolom",
        "cervical",
        "plantar",
        "sfenoide",
    )
    if any(h in low for h in hints):
        return True
    return len(n) >= 12


def testo_ha_gradi_tart_espliciti(testo: str) -> bool:
    """True se almeno una riga ha nome + grado 0–3 (formato scandito / due punti)."""
    if not (testo or "").strip():
        return False
    for raw in testo.splitlines():
        if _split_riga_nodo_valore(raw.strip()):
            return True
    return False


def usare_estrazione_valori_scanditi(testo: str, coppie: List[Tuple[str, int]]) -> bool:
    """
    Priorità all'elenco scandito se:
    - almeno 2 righe valide (tipico incolla griglia), oppure
    - 1 riga valida con tab / colonna larga / etichetta chiaramente anatomica da valutazione.
    """
    if len(coppie) >= 2:
        return True
    if len(coppie) == 1:
        for raw in testo.splitlines():
            raw = raw.strip()
            if not raw:
                continue
            pair = _split_riga_nodo_valore(raw)
            if not pair:
                continue
            nome, _ = pair
            if riga_ha_tab_prima_del_valore(raw):
                return True
            if riga_ha_multispazio_prima_del_valore(raw):
                return True
            if _nome_semigriglia_valutazione(nome):
                return True
    return False
