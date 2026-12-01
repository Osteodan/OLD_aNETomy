# -*- coding: utf-8 -*-
"""
Inferenza **VAS condizione** da linguaggio qualitativo nel grezzo.

Sul path browser_grezzo Gemini è istruito a mettere ``vas_condizione`` solo se
c’è un numero esplicito → spesso resta null. Questo modulo riempie i gap
evidence-gated da lessico di intensità (fortissimo, fitte, sopportabile, …)
senza inventare fatti assenti dal transcript.

Scala 0–10 (allineata a VAS): più alto = più intenso.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.metriche_vas_scc import (
    calc_vas_medio_attuali,
    codice_conta_per_vas_medio,
)

# (pattern, VAS). Ordine: prima i più specifici/forti.
_LEX_INTENSITA: Tuple[Tuple[re.Pattern[str], float], ...] = (
    (
        re.compile(
            r"(?i)\b("
            r"insopportabil[ei]|atroce|lancinant[ei]|"
            r"fortissim[oaie]|massim[oa]\s+(?:intensit|dolor)|"
            r"intensit[aà]\s+(?:riferita\s+)?massima|"
            r"pressione\s+allucinante|allucinante|"
            r"spada(?:\s+per\s+dire)?"
            r")\b"
        ),
        9.0,
    ),
    (
        re.compile(
            r"(?i)\b("
            r"fitte|schiccher[ae]\s+fortissim|"
            r"dolor[ei]?\s+(?:fortissim|terribil|orribile)|"
            r"non\s+(?:riesco|reggo)\s+(?:pi[uù]\s+)?(?:il\s+)?dolor"
            r")\b"
        ),
        8.5,
    ),
    (
        re.compile(
            r"(?i)\b("
            r"fort[ei]\s+(?:dolor|male)|dolor[ei]?\s+fort[ei]|"
            r"dolor[ei]?\s+intens[oaie]|intens[oaie]\s+(?:dolor|male)|"
            r"sever[oaie]\s+(?:dolor|male)|dolor[ei]?\s+sever|"
            r"acut[oaie]\s+(?:dolor|fase)|"
            r"molto\s+doloros"
            r")\b"
        ),
        7.0,
    ),
    (
        re.compile(
            r"(?i)\b("
            r"dolor[ei]?\s+moderato|moderatamente\s+dolor|"
            r"abbastanza\s+(?:fort[ei]\s+dolor|dolor)|non\s+poco\s+dolor"
            r")\b"
        ),
        5.0,
    ),
    (
        re.compile(
            r"(?i)\b("
            r"sopportabil[ei]|fastidio(?:so)?|"
            r"dolor[ei]?\s+(?:lieve|legger[oaie])|"
            r"(?:lieve|legger[oaie])\s+(?:dolor|fastidio|male)|"
            r"un\s+po['\u2019]?\s+(?:di\s+)?(?:male|dolor|fastidio)"
            r")\b"
        ),
        3.5,
    ),
)

# Intensità già risolta nel grezzo → non usare per VAS attuale.
_RX_INTENSITA_RISOLTA = re.compile(
    r"(?i)\b(?:sono\s+)?passat[aei]|risolt[aei]|andat[oa]\s+via|"
    r"non\s+(?:c['\u2019]?è|ci\s+sono)\s+pi[uù]\b"
)

_RX_VAS_ESPLICITO = re.compile(
    r"(?i)\b(?:"
    r"(?:vas|nrs|eva|scala\s+(?:del\s+)?dolor[ei]?|intensit[aà])"
    r"\s*[=:]?\s*"
    r"|"
    r"dolor[ei]?\s+(?:a|al|alla|di|da)?\s*\w{0,24}\s*"
    r")"
    r"(\d{1,2})\s*(?:/\s*10|su\s+10)?"
    r"|"
    r"(\d{1,2})\s*/\s*10\b"
)

# Distretti tipici per ancorare intensità al codice (finestra locale).
_DISTRETTO_KEYS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("cervicale", ("cervic", "collo", "neck")),
    ("lombare", ("lombar", "schiena", "rachide")),
    ("spalla", ("spalla", "scapola", "omero")),
    ("ginocchio", ("ginocch", "knee")),
    ("atm", ("atm", "mandibol", "masticaz", "mascell")),
    ("piede", ("piede", "alluce", "caviglia")),
    ("anca", ("anca", "cox")),
    ("gomito", ("gomito",)),
    ("polso", ("polso", "mano", "scafoide")),
)


def _clamp_vas(val: float) -> float:
    return max(0.0, min(10.0, float(val)))


def _coerce_vas(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        v = float(raw)
        return _clamp_vas(v) if 0 <= v <= 10 else None
    s = str(raw).strip()
    if not s or s.upper() in ("N/D", "ND", "NONE", "NULL"):
        return None
    m = re.search(r"(\d{1,2})(?:\s*[/,.]\s*10)?", s)
    if not m:
        return None
    try:
        v = float(m.group(1))
    except (TypeError, ValueError):
        return None
    return _clamp_vas(v) if 0 <= v <= 10 else None


def estrai_vas_esplicito_da_testo(testo: str) -> Optional[float]:
    """Primo VAS/NRS numerico attestato (0–10)."""
    blob = str(testo or "")
    if not blob.strip():
        return None
    best: Optional[float] = None
    for m in _RX_VAS_ESPLICITO.finditer(blob):
        raw = m.group(1) or m.group(2)
        v = _coerce_vas(raw)
        if v is None:
            continue
        if best is None or v > best:
            best = v
    return best


def _hit_intensita_ancora_attiva(blob: str, start: int, end: int) -> bool:
    """False se subito dopo il marker l'intensità risulta risolta/passata."""
    after = blob[end : min(len(blob), end + 280)]
    return not bool(_RX_INTENSITA_RISOLTA.search(after))


def _scores_intensita(blob: str) -> List[float]:
    scores: List[float] = []
    for rx, score in _LEX_INTENSITA:
        for m in rx.finditer(blob):
            if _hit_intensita_ancora_attiva(blob, m.start(), m.end()):
                scores.append(score)
    return scores


def stima_vas_qualitativa_da_testo(testo: str) -> Optional[float]:
    """
    Max intensità lessicale ancora attiva nel blob.
    Ritorna None se nessun marker qualitativo.
    """
    blob = str(testo or "")
    if not blob.strip():
        return None
    scores = _scores_intensita(blob)
    return max(scores) if scores else None


def stima_vas_da_grezzo(testo: str) -> Tuple[Optional[float], str]:
    """
    (valore, fonte): esplicito | qualitativo | (None, '').
    Preferisce numero esplicito.
    """
    v = estrai_vas_esplicito_da_testo(testo)
    if v is not None:
        return v, "esplicito"
    v = stima_vas_qualitativa_da_testo(testo)
    if v is not None:
        return v, "qualitativo"
    return None, ""


def _blob_codice(codice: Dict[str, Any]) -> str:
    parts = [
        str(codice.get("descrizione") or ""),
        str(codice.get("condizione") or ""),
        str(codice.get("codice") or codice.get("codice_icd11") or ""),
        str(codice.get("distretto") or ""),
        str(codice.get("sede") or ""),
    ]
    return " ".join(p for p in parts if p).lower()


def _chiavi_distretto_per_codice(codice: Dict[str, Any]) -> List[str]:
    blob = _blob_codice(codice)
    keys: List[str] = []
    for label, syns in _DISTRETTO_KEYS:
        if any(s in blob for s in syns) or label in blob:
            keys.extend(syns)
            keys.append(label)
    return keys


def _finestre_distretto(testo: str, keys: Sequence[str], *, radius: int = 90) -> str:
    blob = str(testo or "")
    if not blob or not keys:
        return ""
    chunks: List[str] = []
    low = blob.lower()
    for key in keys:
        start = 0
        k = key.lower()
        while True:
            i = low.find(k, start)
            if i < 0:
                break
            chunks.append(blob[max(0, i - radius) : min(len(blob), i + len(k) + radius)])
            start = i + len(k)
    return "\n".join(chunks)


def stima_vas_per_codice(codice: Dict[str, Any], testo: str) -> Tuple[Optional[float], str]:
    """
    Preferisce intensità nella finestra del distretto del codice;
    altrimenti None (il caller può usare il globale).
    """
    if not isinstance(codice, dict):
        return None, ""
    keys = _chiavi_distretto_per_codice(codice)
    if keys:
        window = _finestre_distretto(testo, keys)
        if window.strip():
            return stima_vas_da_grezzo(window)
    return None, ""


def _has_vas(codice: Dict[str, Any]) -> bool:
    v = _coerce_vas(codice.get("vas_condizione"))
    if v is None:
        v = _coerce_vas(codice.get("vas"))
    return v is not None and v > 0


def _codice_accetta_vas_globale(codice: Dict[str, Any]) -> bool:
    """
    Global intensity solo su voci sintomo/dolore/distretto tipico.
    Evita di copiare «fortissimo» remoto su insonnia o codici non dolorosi.
    """
    blob = _blob_codice(codice)
    if any(
        k in blob
        for k in (
            "dolor",
            "pain",
            "alg",
            "fastidio",
            "cervic",
            "lombar",
            "spalla",
            "ginocch",
            "atm",
            "mandibol",
            "masticaz",
            "piede",
            "anca",
            "schiena",
            "collo",
            "rigid",
            "limitaz",
        )
    ):
        return True
    code = str(codice.get("codice") or codice.get("codice_icd11") or "").lower()
    if code.startswith("b280") or code.startswith("m54"):
        return True
    return False


def arricchisci_vas_condizione_da_grezzo(
    codici: List[Dict[str, Any]],
    testo_colloquio: str,
    *,
    solo_attuali: bool = True,
    solo_se_manca: bool = True,
) -> int:
    """
    Riempie ``vas_condizione`` sui codici attuali senza VAS, da grezzo.
    Ritorna quanti codici aggiornati.
    """
    if not isinstance(codici, list):
        return 0
    blob = str(testo_colloquio or "")
    if not blob.strip():
        return 0

    global_vas, global_fonte = stima_vas_da_grezzo(blob)
    n = 0
    for c in codici:
        if not isinstance(c, dict):
            continue
        if solo_attuali and not codice_conta_per_vas_medio(c):
            continue
        if solo_se_manca and _has_vas(c):
            continue
        local_vas, local_fonte = stima_vas_per_codice(c, blob)
        if local_vas is not None:
            vas, fonte = local_vas, local_fonte
        elif global_vas is not None and _codice_accetta_vas_globale(c):
            vas, fonte = global_vas, global_fonte
        else:
            continue
        c["vas_condizione"] = round(float(vas), 1)
        if fonte:
            c["_vas_fonte"] = fonte
        n += 1
    return n


def aggiorna_vas_in_soap(
    soap: Dict[str, Any],
    *,
    testo_colloquio: str = "",
    codici: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Post-process: riempie VAS qualitativo su ICD attuali e sync ``vas_medio``.
    Aggiorna sia ``soap['classificazione_icd']`` sia la lista ``codici`` se passata.
    """
    if not isinstance(soap, dict):
        return soap or {}
    blob = str(testo_colloquio or "")
    lists: List[List[Dict[str, Any]]] = []
    soap_cod = soap.get("classificazione_icd")
    if isinstance(soap_cod, list):
        lists.append(soap_cod)
    if isinstance(codici, list) and codici is not soap_cod:
        lists.append(codici)
    if not lists:
        return soap

    for lst in lists:
        arricchisci_vas_condizione_da_grezzo(lst, blob)

    # Preferisci lista codici esterna se presente (persist path)
    src = codici if isinstance(codici, list) else soap_cod
    if isinstance(src, list):
        from core.metriche_vas_scc import arricchisci_assessment_metriche

        arricchisci_assessment_metriche(soap, src, ricalcola_scc=False)
        # Se soap ICD non era la stessa lista, copia VAS medi
        if isinstance(soap_cod, list) and soap_cod is not src:
            vm = calc_vas_medio_attuali(src)
            ass = soap.get("assessment")
            if not isinstance(ass, dict):
                ass = {}
                soap["assessment"] = ass
            if vm is not None:
                ass["vas_medio"] = vm
            else:
                ass.pop("vas_medio", None)
    return soap
