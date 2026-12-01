# -*- coding: utf-8 -*-
"""Rilevamento sintomi **risolti o negati** — esclusione dalla codifica attuale.

Esempi da non codificare come problema/codice ``attuale``:
  - «Sensazione al coccige, **ora assente**»
  - «mal di collo **migliorato**, non più presente»
  - «**non** riferisce più lombalgia»

Usato a monte in ``concetti_nosologici_da_soap`` / ``concetti_da_testo`` e in
``apply_assessment_da_codici`` per evitare ICD/ICF attivi su sintomi chiusi.
"""
from __future__ import annotations

import re
from typing import List

# Marcatori espliciti di risoluzione / assenza attuale (IT + EN clinic).
_RX_RISOLTO_ESPLICITO = re.compile(
    r"(?i)\b("
    r"ora\s+assente|ora\s+assenti|adesso\s+assente|attualmente\s+assente|"
    r"non\s+c['']?[eè]\s+pi[uù]|non\s+[eè]\s+pi[uù]\s+presente|"
    r"non\s+pi[uù]\s+present\w*|non\s+riferisce\s+pi[uù]|"
    r"non\s+ha\s+pi[uù]|non\s+presenta\s+pi[uù]|"
    r"migliorat\w*|attenuat\w*|risolt\w*|guarit\w*|"
    r"scomparso|scomparsa|passato|passata|in\s+remissione|"
    r"del\s+tutto|pienamente\s+recuperat\w*|"
    r"successiv\w*\s+(?:risolt\w*|assente|negativ\w*)|"
    r"precedentemente\s+presente,\s*ora\s+assente|"
    r"now\s+absent|no\s+longer\s+present|resolved|remission"
    r")\b"
)

# Clausola che è *solo* un marcatore di risoluzione (coda dopo virgola).
_RX_SOLO_RISOLUZIONE = re.compile(
    r"(?i)^(?:ma\s+|però\s+|tuttavia\s+)?"
    r"(?:ora|adesso|attualmente)\s+"
    r"(?:assente|assenti|risolt\w*|scompar\w*|passat\w*|guarit\w*|negativ\w*|non\s+pi[uù].*)$"
)

# Negazione prossima al sintomo: «non … dolore/lombalgia/…»
_RX_NEGAZIONE_VICINA = re.compile(
    r"(?i)\b(?:non|mai|senza|negat\w*|esclus\w*)\b[^.;]{0,35}?"
    r"(?:dolore|lombalgia|cervicalgia|cefalea|mal\s+di\s+testa|sintom\w*|disturb\w*|"
    r"parestes\w*|intorpid\w*|formicol\w*|coccig\w*|gonalgia|dorsalgia)"
)

_RX_PAREN_RISOLTO = re.compile(
    r"\([^)]*(?:assente|risolt\w*|migliorat\w*|non\s+pi[uù]\s+present\w*|scompar\w*)[^)]*\)",
    re.I,
)


def descrive_sintomo_risolto_o_negato(testo: str) -> bool:
    """True se il testo/clausola descrive un sintomo risolto, assente o negato."""
    t = re.sub(r"\s+", " ", str(testo or "").strip())
    if not t or len(t) < 4:
        return False
    if _RX_PAREN_RISOLTO.search(t):
        return True
    if _RX_RISOLTO_ESPLICITO.search(t):
        return True
    if _RX_NEGAZIONE_VICINA.search(t):
        return True
    try:
        from core.codici_distribuzione_regole import codice_descrive_sintomo_risolto

        if codice_descrive_sintomo_risolto({"condizione": t, "descrizione": t}):
            return True
    except Exception:
        pass
    return False


def _solo_marcatore_risoluzione(segmento: str) -> bool:
    return bool(_RX_SOLO_RISOLUZIONE.match(str(segmento or "").strip()))


def clausole_attive_per_codifica(testo: str) -> List[str]:
    """Segmenti del testo da cui estrarre concetti **attuali** (esclude risolti/negati).

    Gestisce il pattern «sintomo, ora assente»: la coppia viene scartata per intero.
    """
    t = re.sub(r"\s+", " ", str(testo or "").strip())
    if not t:
        return []
    # Prima spezzatura per frasi lunghe.
    pezzi: List[str] = []
    for chunk in re.split(r"(?<=[.;])\s+|[;\n]+", t):
        chunk = chunk.strip().lstrip("-•·").strip()
        if chunk:
            pezzi.append(chunk)
    if not pezzi:
        pezzi = [t]

    out: List[str] = []
    for pezzo in pezzi:
        parti = [p.strip() for p in re.split(r"\s*,\s*", pezzo) if p.strip()]
        if not parti:
            continue
        i = 0
        while i < len(parti):
            # «foo, ora assente» → scarta foo + marcatore
            if i + 1 < len(parti) and _solo_marcatore_risoluzione(parti[i + 1]):
                i += 2
                continue
            seg = parti[i]
            if len(seg) >= 4 and not descrive_sintomo_risolto_o_negato(seg):
                out.append(seg)
            i += 1
    return list(dict.fromkeys(out))


def termine_attivo_per_codifica(termine: str, contesto: str = "") -> bool:
    """False se termine/contesto indica un sintomo non più attuale."""
    blob = f"{termine} {contesto}".strip()
    if descrive_sintomo_risolto_o_negato(blob):
        return False
    # Se il termine compare solo in clausole attive filtrate, ok.
    for cl in clausole_attive_per_codifica(blob):
        if termine.lower() in cl.lower():
            return True
    return not descrive_sintomo_risolto_o_negato(termine)
