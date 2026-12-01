# -*- coding: utf-8 -*-
"""
Estrazione fattori modulanti S (aggravanti / allevianti) da Step 1.

Fonte primaria: array first-class ``estratto_strutturato.fattori_aggravanti`` /
``fattori_allevianti`` (schema prompt Step 1). Le euristiche IT sulle righe
sintomi/storia/evoluzione servono da rete di sicurezza per estratti legacy o
LLM che non hanno popolato gli array: sono ancorate al testo (nessuna
inferenza inventiva) e non duplicano voci già presenti negli array first-class.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

MAX_FATTORI = 6

FATTORI_ESTRATTO_KEYS = ("fattori_aggravanti", "fattori_allevianti")

# Verbi/espressioni di peggioramento in voce paziente.
_RX_PEGGIORAMENTO = re.compile(
    r"(?i)\b(?:"
    r"peggior\w+|aggrava\w*|aument\w+|accentu\w+|esacerbat\w+|riacutizz\w+|"
    r"si\s+acuisce|scatena\w*|riaccende|"
    r"fa\s+pi[uù]\s+male|pi[uù]\s+dolore"
    r")\b"
)

# Trigger meccanici/ambientali tipici dei fattori aggravanti.
_RX_TRIGGER_AGGRAVANTE = re.compile(
    r"(?i)\b(?:"
    r"caric\w+|scale|discesa|salita|peso|pesi|zaino|spesa|sforz\w+|"
    r"piegand\w+|flession\w+|chinand\w+|sollev\w+|"
    r"in\s+piedi|stazione\s+eretta|sedut\w+\s+a\s+lungo|"
    r"posizione\s+(?:sedut\w+|eretta|prolungat\w+)|posture\s+prolungat\w+|"
    r"camminat\w+|cammino|deambulazion\w+|"
    r"colpi\s+di\s+tosse|tosse|starnut\w+|"
    r"fredd\w+|umid\w+|"
    r"di\s+notte|notturn\w+|decubito|a\s+letto|"
    r"movimento|moviment\w+|rotazion\w+|estension\w+"
    r")\b"
)

# «Dolore … alle scale / sotto carico / notturno»: aggravante anche senza verbo.
_RX_DOLORE_CON_TRIGGER = re.compile(
    r"(?i)\bdolor\w+\b[^.\n]{0,60}?\b(?:"
    r"scale|discesa|salita|carico|sotto\s+sforzo|sforzo|"
    r"notturn\w+|di\s+notte|in\s+piedi|da\s+sedut\w+|"
    r"camminat\w+|piegand\w+|sollevand\w+"
    r")\b"
)

# Espressioni di sollievo in voce paziente.
_RX_SOLLIEVO = re.compile(
    r"(?i)\b(?:"
    r"miglior\w+|allevi\w+|attenu\w+|si\s+riduce|riduce\s+il\s+dolore|"
    r"beneficio|giovamento|sollievo|si\s+calma|regredisce|d[aà]\s+respiro"
    r")\b"
)

# Trigger tipici dei fattori allevianti (riposo, calore, movimento, farmaci…).
_RX_TRIGGER_ALLEVIANTE = re.compile(
    r"(?i)\b(?:"
    r"con\s+(?:il\s+|la\s+|l['']|lo\s+)?(?:riposo|movimento|calore|caldo|ghiaccio|"
    r"massagg\w+|stretching|eserciz\w+|farmac\w+|antinfiammator\w+|"
    r"antidolorific\w+|terapi\w+|borsa)|"
    r"(?:da|dal|dallo|dalla|dai|dagli|dalle|dopo|durante)\s+"
    r"(?:il\s+|la\s+|lo\s+|l['']|i\s+|gli\s+|le\s+)?"
    r"(?:moviment\w+|terap\w+|eserciz\w+|attivit\w+|trattament\w+|"
    r"riposo|massagg\w+|manipolazion\w+|mobilizzazion\w+|stretching|camminat\w+)|"
    r"a\s+riposo|stando\s+(?:ferm\w+|sdraiat\w+)|sdraiand\w+|da\s+sdraiat\w+|"
    r"cambiando\s+posizione|calore|borsa\s+dell['']acqua\s+calda"
    r")\b"
)

# «Nessun beneficio dal riposo» → non è un fattore alleviante.
_RX_NEGAZIONE_SOLLIEVO = re.compile(
    r"(?i)\b(?:non|nessun\w*|niente|senza|scars\w+|poco)\s+"
    r"(?:d[aà]\s+)?(?:beneficio|miglioramento|sollievo|giovamento|migliora)"
)

# Righe di confronto evolutivo/piano: non sono fattori modulanti stabili.
_RX_ESCLUSIONE_EVOLUTIVA = re.compile(
    r"(?i)\b(?:"
    r"seduta\s+precedente|rispetto\s+(?:a|alla|al)\s|dall['']ultima\s+sedut\w+|"
    r"prossim\w+\s+sedut\w+|piano\s+terapeutic\w+|obiettivo\s+di\s+stabilizzazion\w+"
    r")\b"
)


def _clean_lines(value: Any) -> List[str]:
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    out: List[str] = []
    for x in items:
        s = str(x or "").strip().lstrip("-•").strip()
        if s:
            out.append(s)
    return out


def _norm_key(text: str) -> str:
    return " ".join(str(text or "").lower().split())


_RX_TOKEN = re.compile(r"[a-zà-ù]{3,}", re.IGNORECASE)
_TOKEN_STOP = frozenset({"che", "con", "per", "del", "della", "delle", "dei", "gli", "una", "uno"})


def _tokens(text: str) -> set[str]:
    return {
        t.lower() for t in _RX_TOKEN.findall(str(text or "")) if t.lower() not in _TOKEN_STOP
    }


def _near_duplicate(line: str, corpus_tok: set[str]) -> bool:
    tok = _tokens(line)
    if not tok:
        return True
    return len(tok & corpus_tok) / len(tok) >= 0.8


def _dedupe(lines: List[str], max_items: int = MAX_FATTORI) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for ln in lines:
        k = _norm_key(ln)
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(ln)
        if len(out) >= max_items:
            break
    return out


def classifica_riga_fattore(line: str) -> Optional[str]:
    """
    Classifica una riga S come fattore modulante.

    Ritorna ``"alleviante"``, ``"aggravante"`` o ``None`` (nessun fattore).
    """
    s = str(line or "").strip()
    if not s or _RX_ESCLUSIONE_EVOLUTIVA.search(s):
        return None
    if _RX_NEGAZIONE_SOLLIEVO.search(s):
        # «Nessun beneficio dal riposo» documenta un tentativo fallito, non un
        # fattore alleviante; non è nemmeno un aggravante certo → skip.
        return None
    if _RX_SOLLIEVO.search(s) and _RX_TRIGGER_ALLEVIANTE.search(s):
        return "alleviante"
    if _RX_PEGGIORAMENTO.search(s) and _RX_TRIGGER_AGGRAVANTE.search(s):
        return "aggravante"
    if _RX_DOLORE_CON_TRIGGER.search(s):
        return "aggravante"
    return None


def fattori_euristici_da_righe(righe: List[str]) -> Tuple[List[str], List[str]]:
    """Rete di sicurezza: scandaglia righe S e separa aggravanti/allevianti."""
    aggravanti: List[str] = []
    allevianti: List[str] = []
    for raw in righe:
        line = str(raw or "").strip()
        if not line:
            continue
        dest = classifica_riga_fattore(line)
        if dest == "aggravante":
            aggravanti.append(line)
        elif dest == "alleviante":
            allevianti.append(line)
    return _dedupe(aggravanti), _dedupe(allevianti)


# Consigli/prescrizioni del terapista travestiti da fattori (leak di piano).
_RX_PIANO_LEAK_FATTORE = re.compile(
    r"(?i)^(?:si\s+consiglia|consigliat\w+|si\s+raccomanda|raccomandat\w+|"
    r"indicat\w+\s+(?:a|di)|prescritt\w+|evitare\b|applicare\b|eseguire\b|"
    r"continuare\b|proseguire\b|mantenere\b)"
)


def hygiene_fattori_estratto_inplace(structured: Dict[str, Any]) -> List[str]:
    """
    Pulisce gli array ``fattori_*`` dello Step 1: scarta consigli/prescrizioni
    del terapista (leak di piano), dedup e cap. Ritorna warnings pipeline.
    """
    warnings: List[str] = []
    if not isinstance(structured, dict):
        return warnings
    for key in FATTORI_ESTRATTO_KEYS:
        raw = structured.get(key)
        if not isinstance(raw, list):
            continue
        lines = _clean_lines(raw)
        kept = [ln for ln in lines if not _RX_PIANO_LEAK_FATTORE.match(ln)]
        kept = _dedupe(kept)
        if len(kept) != len(lines):
            warnings.append(
                f"{key}: hygiene fattori ({len(lines)}→{len(kept)} righe)."
            )
        structured[key] = kept
    return warnings


def estrai_fattori_modulanti(
    step1_parsed: Optional[Dict[str, Any]],
) -> Tuple[List[str], List[str]]:
    """
    Fattori aggravanti/allevianti per la sezione S.

    1. Array first-class ``estratto_strutturato.fattori_*`` (prompt Step 1).
    2. Integrazione euristica dalle righe sintomi/storia/evoluzione (solo voci
       non già coperte dagli array first-class).
    """
    if not isinstance(step1_parsed, dict):
        return [], []
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return [], []

    aggravanti = _clean_lines(estr.get("fattori_aggravanti"))
    allevianti = _clean_lines(estr.get("fattori_allevianti"))

    corpus: List[str] = []
    for key in (
        "sintomi_attuali",
        "sintomi_invariati_rispetto_baseline",
        "storia_recente_problema_attuale",
        "evoluzione_rispetto_seduta_precedente",
    ):
        corpus.extend(_clean_lines(estr.get(key)))
    heur_aggr, heur_allev = fattori_euristici_da_righe(corpus)

    def _merge(primari: List[str], extra: List[str]) -> List[str]:
        out = list(primari)
        corpus_tok: set[str] = set()
        for x in primari:
            corpus_tok |= _tokens(x)
        for ln in extra:
            if _near_duplicate(ln, corpus_tok):
                continue
            corpus_tok |= _tokens(ln)
            out.append(ln)
        return _dedupe(out)

    return _merge(aggravanti, heur_aggr), _merge(allevianti, heur_allev)
