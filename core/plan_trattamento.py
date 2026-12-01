# -*- coding: utf-8 -*-
"""
Piano (P) per tipi di pianificazione terapeutica — senza livelli L1/L2/L3 sugli esami.
Compatibilità con campi legacy (`raccomandazioni_immediate`, `esami_consigliati`, …).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from core.soap_prosa_referto import pulisci_voce_piano

CHIAVE_INTERVENTI = "interventi_in_seduta"
CHIAVE_ESERCIZI = "esercizi_autocura"
CHIAVE_ESAMI = "esami_da_prescrivere"
CHIAVE_MONITORAGGIO = "monitoraggio_followup"
CHIAVE_TERAPIE_IN_CORSO = "terapie_in_corso"

ETICHETTE_PDF: Dict[str, str] = {
    CHIAVE_INTERVENTI: "Interventi in seduta (documentati / storico)",
    CHIAVE_ESERCIZI: "Autocura domiciliaria",
    CHIAVE_ESAMI: "Esami da prescrivere o richiedere",
    CHIAVE_MONITORAGGIO: "Monitoraggio e follow-up",
    CHIAVE_TERAPIE_IN_CORSO: (
        "Terapie in corso (prescritte da altri / percorso già avviato)"
    ),
}

# Esami già eseguiti / solo in follow-up anamnestico — non ripetere in «da prescrivere»
_RE_ESAME_GIA_FATTO = re.compile(
    r"(?i)\b("
    r"gi[aà]\s+(?:eseguit|effettuat|fatto|in\s+corso\s+di\s+monitoraggio)|"
    r"senza\s+necessit[aà]\s+di\s+intervento|"
    r"gi[aà]\s+not[ao]|"
    r"in\s+monitoraggio\s+(?:per|del)|"
    r"coronarograf\w*\s+.{0,40}(?:senza|non\s+necess)|"
    r"PSA\s+elevato\s+in\s+monitoraggio"
    r")\b"
)


def _lista_stringhe(raw: Any) -> List[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if isinstance(raw, str) and raw.strip():
        text = raw.strip()
        if re.search(r"\s·\s", text):
            parts = [p.strip() for p in re.split(r"\s·\s", text) if p.strip()]
            if len(parts) > 1:
                return parts
        lines: List[str] = []
        for ln in text.splitlines():
            ln = ln.strip()
            if not ln:
                continue
            if re.search(r"\s·\s", ln):
                lines.extend(p.strip() for p in re.split(r"\s·\s", ln) if p.strip())
            else:
                lines.append(ln)
        return lines
    return []


def _espandi_monitoraggio_legacy(plan: Dict[str, Any]) -> List[str]:
    """Lista UI; legacy ``monitoraggio`` solo se la lista è vuota (evita doppioni al save)."""
    voci = _lista_stringhe(plan.get(CHIAVE_MONITORAGGIO))
    if voci:
        return voci
    legacy = plan.get("monitoraggio")
    # Accetta anche lista (Smart report edit storico scriveva list su monitoraggio).
    if isinstance(legacy, (str, list)):
        legacy_voci = _lista_stringhe(legacy)
        if legacy_voci:
            return legacy_voci
    return []


_RX_FOLLOWUP_PREFIX_CHAIN = re.compile(
    r"(?i)^(?:"
    r"(?:al\s+follow-up\s*:\s*)?"
    r"(?:confermare\s+(?:al\s+follow-up\s*:\s*)?)"
    r"|confermare\s+al\s+follow-up\s*:\s*"
    r"|monitorare\s*:\s*"
    r"|rivalutare\s*:\s*"
    r")+"
)


def _pulisci_riga_monitoraggio_canonica(testo: str) -> str:
    t = pulisci_voce_piano(testo)
    if not t:
        return ""
    t = re.sub(r"(?i)\bl\s+", "l'", t)
    t = re.sub(r"(?i)l'evoluzione", "l'evoluzione", t)
    while _RX_FOLLOWUP_PREFIX_CHAIN.match(t):
        t = _RX_FOLLOWUP_PREFIX_CHAIN.sub("", t, count=1).strip()
        t = re.sub(r"^—\s*", "", t).strip()
    t = _pulisci_riga_monitoraggio(t)
    t = re.sub(r"^—\s*", "", t).strip()
    if re.match(r"(?i)^monitorare\b", t):
        body = re.sub(r"(?i)^monitorare\s+", "", t).strip()
        return f"Monitorare: {body.rstrip('.')}." if body else ""
    if re.match(r"(?i)^rivalutare\b", t):
        body = re.sub(r"(?i)^rivalutare\s+", "", t).strip()
        return f"Valutare: {body.rstrip('.')}." if body else ""
    if re.match(r"(?i)^valutare\b", t):
        return t if t.endswith(".") else t + "."
    return t if t.endswith(".") else (t + "." if t else "")


def _scomponi_riga_monitoraggio(riga: str) -> List[str]:
    t = str(riga or "").strip()
    if not t:
        return []
    if ";" in t and re.search(r"(?i)follow-up|monitorare|rivalutare|valutare|confermare", t):
        parts = [p.strip() for p in re.split(r"\s*;\s*", t) if p.strip()]
        if len(parts) >= 2:
            out: List[str] = []
            for p in parts:
                out.extend(_scomponi_riga_monitoraggio(p))
            return out
    cleaned = _pulisci_riga_monitoraggio_canonica(t)
    return [cleaned] if cleaned else []


def _pulisci_voci_monitoraggio(voci: List[str]) -> List[str]:
    expanded: List[str] = []
    for v in voci:
        expanded.extend(_scomponi_riga_monitoraggio(v))
    cleaned = _dedupe_monitoraggio_voci(expanded)
    try:
        from core.plan_da_grezzo import _voce_plan_e_stub

        cleaned = [x for x in cleaned if not _voce_plan_e_stub(x)]
    except Exception:
        pass
    return cleaned


def _unione_unica(*liste: List[str]) -> List[str]:
    out: List[str] = []
    seen: set[str] = set()
    for lst in liste:
        for item in lst:
            t = pulisci_voce_piano(item)
            if not t:
                continue
            key = _norm_plan_key(t)
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(t)
    return out


def _filtra_esami_da_prescrivere(voci: List[str]) -> List[str]:
    out: List[str] = []
    for v in voci:
        t = pulisci_voce_piano(v)
        if not t:
            continue
        if _RE_ESAME_GIA_FATTO.search(t):
            continue
        if re.search(r"(?i)campo\s+biomedico|varkoxia|\[indirizzo\]", t):
            continue
        out.append(t)
    return out


# Appuntamenti conversazionali / date festive senza intervallo clinico esplicito.
_RE_FOLLOWUP_CONFERMA = re.compile(r"(?i)^\s*al\s+follow-up\s*:\s*confermare")

_RE_MONITORAGGIO_TEMPORALE_VAGO = re.compile(
    r"(?i)\b("
    r"pasqua|dopo\s+pasqua|"
    r"ci\s+rivediamo|"
    r"rivediamo\s+dopo|"
    r"prossima\s+settimana(?!\s+\d)|"
    r"dopo\s+le\s+feste|"
    r"viene\s+rivist[oa]\s+dopo|"
    r"appuntamento\s+dopo\b"
    r")\b"
)


def _monitoraggio_ha_intervallo_esplicito(testo: str) -> bool:
    t = (testo or "").strip()
    if not t:
        return False
    return bool(
        re.search(
            r"(?i)\b\d+\s*(?:giorni?|gg|settiman[ae]|mesi?|settimane)\b|\btra\s+\d+\b",
            t,
        )
    )


def _e_voce_solo_monitoraggio(voce: str) -> bool:
    t = (voce or "").strip()
    if not t:
        return False
    if _RE_FOLLOWUP_CONFERMA.search(t):
        return True
    if re.search(r"(?i)^valutazione\s+odontoiatric", t):
        return True
    if re.search(r"(?i)^monitorare\s*:", t):
        return True
    if re.search(r"(?i)^rivalutare\s*:", t):
        return True
    if re.search(r"(?i)^confermare\s+al\s+follow-up\s*:", t):
        return True
    return False


def _split_esercizi_e_monitoraggio(voci: List[str]) -> Tuple[List[str], List[str]]:
    esercizi: List[str] = []
    monitor_extra: List[str] = []
    for v in voci:
        t = pulisci_voce_piano(v)
        if not t:
            continue
        if _e_voce_solo_monitoraggio(t):
            monitor_extra.append(t)
        else:
            esercizi.append(t)
    return esercizi, monitor_extra


def _norm_plan_key(voce: str) -> str:
    t = re.sub(r"(?i)^al\s+follow-up\s*:\s*confermare\s*—\s*", "", (voce or "").strip())
    t = re.sub(r"(?i)^(?:monitorare|rivalutare|valutare|confermare)\s*:\s*", "", t)
    t = re.sub(r"(?i)^monitorare\s+", "", t)
    t = re.sub(r"(?i)^rivalutare\s+", "", t)
    t = re.sub(r"(?i)^valutare\s+", "", t)
    t = re.sub(r"(?i)\bl\s+", "l'", t)
    t = re.sub(r"[^\w\sàèéìòù']", " ", t)
    return re.sub(r"\s+", " ", t.lower())[:200]


_PLAN_STOPWORDS = frozenset(
    {
        "di",
        "del",
        "della",
        "delle",
        "dello",
        "dei",
        "degli",
        "da",
        "dal",
        "dalla",
        "in",
        "nel",
        "nella",
        "nei",
        "sul",
        "sulla",
        "sui",
        "su",
        "al",
        "alla",
        "ai",
        "alle",
        "lo",
        "la",
        "il",
        "i",
        "gli",
        "le",
        "un",
        "una",
        "uno",
        "e",
        "ed",
        "o",
        "per",
        "con",
        "a",
        "ad",
        "anche",
        "come",
        "tra",
        "fra",
        "gli",
        "degli",
        "the",
        "of",
        "and",
        "gli",
    }
)

_PLAN_NUM_WORDS = {
    "un": "1",
    "una": "1",
    "uno": "1",
    "due": "2",
    "tre": "3",
    "quattro": "4",
    "cinque": "5",
    "sei": "6",
    "sette": "7",
    "otto": "8",
    "nove": "9",
    "dieci": "10",
    "mesetto": "mese",
}

_RX_PLAN_FU_MARKER = re.compile(
    r"(?i)\b(?:rivalutaz\w*|follow[\s\-]?up|rived\w*|controllo|appuntamento)\b"
)
_RX_PLAN_FU_TIME = re.compile(
    r"(?i)\b(?:\d+\s*[-–/]?\s*\d*\s*)?(?:mese|mesetto|settiman\w*|giorn\w*|gg)\b|\b\d+\b"
)

# Technique anchors: same anchor + compatible district → paraphrase collapse.
_PLAN_TECH_ANCHORS = [
    (re.compile(r"(?i)\b(?:respiraz\w*|diaframm\w*|costale)\b"), "respirazione"),
    (re.compile(r"(?i)\bonde\s*d['\u2019]?\s*urto|shock\s*wave"), "onde_urto"),
    (re.compile(r"(?i)\bstretch\w*"), "stretch"),
    (re.compile(r"(?i)\btessuti\s+molli|soft\s+tissue"), "tessuti_molli"),
    (
        re.compile(
            r"(?i)\b(?:continuare|proseguire)\b.{0,40}\b(?:eserciz\w*|autocura)|"
            r"\beserciz\w*\s+domiciliar\w*"
        ),
        "esercizi_domiciliari",
    ),
    (re.compile(r"(?i)\bmobilizz\w*|riattivaz\w*\s+muscol"), "mobilizzazione"),
    (re.compile(r"(?i)\bfascial\w*|mening\w*"), "fasciale_meningea"),
]

_PLAN_DISTRICT_RX = re.compile(
    r"(?i)\b(?:"
    r"cervical\w*|lomb\w*|dorsal\w*|toracic\w*|sacr\w*|bacino|pelvi|"
    r"spalla|gomito|polso|mano|dito|digito|"
    r"anca|ginocchio|caviglia|piede|alluce|metatars\w*|raggio|mtp|"
    r"maxillo\w*|mandibol\w*|trigemin\w*|atm|cranio\w*|temporomandibol\w*"
    r")\b"
)


def _tokens_plan_voce(voce: str) -> frozenset:
    """Content tokens for near-dup (stopwords/articles stripped; number words normalized)."""
    k = _norm_plan_key(voce)
    out = set()
    for w in k.split():
        w2 = _PLAN_NUM_WORDS.get(w, w)
        if w2 in _PLAN_STOPWORDS or len(w2) < 2:
            continue
        out.add(w2)
    return frozenset(out)


def _bare_followup_window(voce: str) -> bool:
    """True if voce is only a follow-up timing (no clinical target district)."""
    t = _norm_plan_key(voce)
    if not t or not _RX_PLAN_FU_MARKER.search(t) or not _RX_PLAN_FU_TIME.search(t):
        return False
    stripped = re.sub(
        r"(?i)\b(?:"
        r"rivalutaz\w*|follow\w*|rived\w*|controllo|appuntamento|"
        r"tra|fra|mese|mesetto|settiman\w*|giorn\w*|gg|\d+"
        r")\b",
        " ",
        t,
    )
    leftover = [
        w
        for w in stripped.split()
        if w not in _PLAN_STOPWORDS and _PLAN_NUM_WORDS.get(w, w) not in _PLAN_STOPWORDS
        and len(w) > 2
    ]
    return not leftover


def _tech_anchors(voce: str) -> frozenset:
    return frozenset(name for rx, name in _PLAN_TECH_ANCHORS if rx.search(voce or ""))


def _district_tokens(voce: str) -> frozenset:
    return frozenset(m.group(0).lower() for m in _PLAN_DISTRICT_RX.finditer(voce or ""))


def _districts_compatible(a: str, b: str) -> bool:
    da, db = _district_tokens(a), _district_tokens(b)
    if not da or not db:
        return True
    # Normalize light synonyms (mtp ↔ metatarso, maxillo* family).
    def _fold(tok: str) -> str:
        t = tok.lower()
        if t.startswith("metatars") or t == "mtp":
            return "mtp"
        if t.startswith("maxillo") or t.startswith("mandibol") or t.startswith("trigemin") or t == "atm":
            return "atm"
        if t.startswith("raggio"):
            return "raggio"
        if t.startswith("cervical"):
            return "cervicale"
        if t.startswith("lomb"):
            return "lombare"
        return t

    fa, fb = {_fold(x) for x in da}, {_fold(x) for x in db}
    return bool(fa & fb) or fa <= fb or fb <= fa


def plan_voci_near_dup(a: str, b: str) -> bool:
    """
    Same therapy/technique+district paraphrase, or same bare follow-up window.

    Corpus-general: stopword-insensitive token overlap (Jaccard / containment)
    plus shared technique anchors with compatible districts.
    Does **not** collapse distinct districts (cervicale vs ginocchio).
    """
    ka, kb = _norm_plan_key(a), _norm_plan_key(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    if len(ka) > 18 and len(kb) > 18 and (ka in kb or kb in ka):
        return True
    ta, tb = _tokens_plan_voce(a), _tokens_plan_voce(b)
    if ta and tb:
        if ta <= tb or tb <= ta:
            return True
        inter = len(ta & tb)
        union = len(ta | tb) or 1
        if inter / float(union) >= 0.72:
            return True
        if inter >= 3 and inter >= min(len(ta), len(tb)) * 0.8:
            return True
    anchors = _tech_anchors(a) & _tech_anchors(b)
    if anchors and _districts_compatible(a, b):
        return True
    # Same appointment said as «un mese» / «1 mese» / «3-4 settimane».
    if _bare_followup_window(a) and _bare_followup_window(b):
        return True
    return False


def _prefer_plan_voce(keep: str, cand: str) -> str:
    """Keep richer paraphrase when collapsing near-dups (order-stable otherwise)."""
    tk, tc = _tokens_plan_voce(keep), _tokens_plan_voce(cand)
    if tc and (not tk or (tc > tk and len(cand) >= len(keep))):
        return cand
    if tk and tc and tk < tc and len(cand) > len(keep):
        return cand
    if len(cand) > int(len(keep) * 1.2) and tk <= tc:
        return cand
    return keep


def dedupe_plan_voci_near(voci: List[str]) -> List[str]:
    """Collapse exact + paraphrase duplicates preserving order (richer wins)."""
    out: List[str] = []
    for v in voci:
        t = pulisci_voce_piano(v)
        if not t:
            continue
        hit = None
        for i, prev in enumerate(out):
            if plan_voci_near_dup(prev, t):
                hit = i
                break
        if hit is None:
            out.append(t)
        else:
            out[hit] = _prefer_plan_voce(out[hit], t)
    return out


def _dedupe_monitoraggio_voci(voci: List[str]) -> List[str]:
    """Rimuove doppioni esatti e quasi-duplicati nel monitoraggio."""
    return dedupe_plan_voci_near(voci)


def deduplica_plan_sezioni(plan: Dict[str, Any]) -> None:
    """Rimuove duplicati/parafrasi tra interventi / esercizi / esami / monitoraggio (in-place)."""
    if not isinstance(plan, dict):
        return
    kept: List[str] = []
    for chiave in (
        CHIAVE_INTERVENTI,
        CHIAVE_ESERCIZI,
        CHIAVE_ESAMI,
        CHIAVE_MONITORAGGIO,
        CHIAVE_TERAPIE_IN_CORSO,
        "raccomandazioni_immediate",
        "esami_consigliati",
        "terapie_prescritte",
    ):
        cleaned: List[str] = []
        for v in _lista_stringhe(plan.get(chiave)):
            if any(plan_voci_near_dup(prev, v) for prev in kept):
                # Cross-section near-dup: skip (already represented).
                continue
            # Within-section upgrade if paraphrase of a just-added sibling.
            upgraded = False
            for i, prev in enumerate(cleaned):
                if plan_voci_near_dup(prev, v):
                    cleaned[i] = _prefer_plan_voce(prev, v)
                    # sync global kept slot for this section item
                    for j, g in enumerate(kept):
                        if g == prev:
                            kept[j] = cleaned[i]
                            break
                    upgraded = True
                    break
            if upgraded:
                continue
            cleaned.append(v)
            kept.append(cleaned[-1])
        if chiave in plan or cleaned:
            plan[chiave] = cleaned
    # Keep legacy mirror coherent after within-list collapse.
    inter = _lista_stringhe(plan.get(CHIAVE_INTERVENTI))
    if inter:
        plan["raccomandazioni_immediate"] = list(inter)
    mon = _lista_stringhe(plan.get(CHIAVE_MONITORAGGIO))
    if mon:
        plan["monitoraggio"] = " · ".join(mon)
    esami = _lista_stringhe(plan.get(CHIAVE_ESAMI))
    if esami:
        plan["esami_consigliati"] = list(esami)


def _filtra_monitoraggio_temporale_vago(voci: List[str]) -> List[str]:
    """Esclude follow-up vaghi (es. «dopo Pasqua») dal monitoraggio clinico."""
    out: List[str] = []
    for v in voci:
        t = pulisci_voce_piano(v)
        if not t:
            continue
        if _RE_MONITORAGGIO_TEMPORALE_VAGO.search(t) and not _monitoraggio_ha_intervallo_esplicito(t):
            continue
        out.append(t)
    return out


def _raccogli_esami_legacy(plan: Dict[str, Any]) -> List[str]:
    """Da esami_consigliati e/o esami_stratificati (senza livelli in output)."""
    from core.plan_esami_stratificati import esami_stratificati_da_plan

    flat = _lista_stringhe(plan.get("esami_consigliati"))
    for row in esami_stratificati_da_plan(plan):
        v = str(row.get("voce") or "").strip()
        if v:
            flat.append(v)
    return flat


def _pulisci_riga_monitoraggio(testo: str) -> str:
    t = (testo or "").strip()
    if not t:
        return ""
    t = re.sub(r"(?i)^monitorare\s*:\s*monitorare\s+", "Monitorare: ", t)
    t = re.sub(r"(?i)^rivalutare\s*:\s*rivalutare\s+", "Rivalutare: ", t)
    t = re.sub(r"(?i)^monitorare\s*:\s*", "", t).strip()
    t = re.sub(r"(?i)^rivalutare\s*:\s*", "", t).strip()
    while re.match(r"(?i)^monitorare\s+", t):
        t = re.sub(r"(?i)^monitorare\s+", "", t).strip()
    while re.match(r"(?i)^rivalutare\s+", t):
        t = re.sub(r"(?i)^rivalutare\s+", "", t).strip()
    return t


def _normalizza_monitoraggio_legacy(plan: Dict[str, Any]) -> None:
    """Ripulisce stringhe monitoraggio con prefissi duplicati (PDF)."""
    mon = plan.get("monitoraggio")
    if isinstance(mon, str) and mon.strip():
        lines = []
        for chunk in re.split(r"(?<=[.;])\s+(?=(?:Monitorare|Rivalutare|Confermare)\s*:)|[\n·]+", mon):
            c = chunk.strip()
            if not c:
                continue
            if re.match(r"(?i)^monitorare\s*:", c):
                body = _pulisci_riga_monitoraggio(c)
                if body:
                    lines.append(f"Monitorare: {body.rstrip('.')}.")
            elif re.match(r"(?i)^rivalutare\s*:", c):
                body = _pulisci_riga_monitoraggio(c)
                if body:
                    lines.append(f"Rivalutare: {body.rstrip('.')}.")
            elif re.search(r"(?i)\brivalutare\s*:", c):
                for seg in re.split(r"(?<=[.;])\s+", c):
                    if re.search(r"(?i)rivalutare", seg):
                        body = _pulisci_riga_monitoraggio(
                            re.sub(r"(?i)^.*?\brivalutare\s*:\s*", "", seg).strip()
                        )
                        if body:
                            lines.append(f"Rivalutare: {body.rstrip('.')}.")
            elif re.match(r"(?i)^confermare", c):
                if not re.match(r"(?i)^confermare\s+al\s+follow-up\s*:\s*$", c):
                    lines.append(c if c.endswith(".") else c + ".")
            else:
                lines.append(c)
        if lines:
            plan["monitoraggio"] = "\n".join(lines)
    mf = plan.get(CHIAVE_MONITORAGGIO)
    if isinstance(mf, list):
        plan[CHIAVE_MONITORAGGIO] = [
            x
            for x in (
                _pulisci_riga_monitoraggio(str(v))
                for v in mf
                if str(v).strip()
            )
            if x
        ]


def normalizza_plan_trattamento(
    plan: Dict[str, Any],
    *,
    trascrizione: str = "",
) -> Dict[str, Any]:
    """
    Popola le quattro caselle di pianificazione e mantiene i campi legacy per export/UI vecchie.
    """
    if not isinstance(plan, dict):
        return {}

    from_ui = bool(plan.pop("_plan_from_ui", False))
    monitor_esplicito = bool(_lista_stringhe(plan.get(CHIAVE_MONITORAGGIO)))

    interventi = _lista_stringhe(plan.get(CHIAVE_INTERVENTI))
    esercizi = _lista_stringhe(plan.get(CHIAVE_ESERCIZI))
    esami = _lista_stringhe(plan.get(CHIAVE_ESAMI))
    monitor = _pulisci_voci_monitoraggio(_espandi_monitoraggio_legacy(plan))

    # Prescrizione mattonella: voci strutturate vanno preservate (anche SportHealth).
    _voci_prescrizione_norm: List[Any] = []
    _has_prescrizione = False
    _nomi_prescrizione_keys: set = set()
    try:
        from core.prescrizione_fisioterapica import (
            CATALOGO_TERAPIE_SET,
            nomi_da_voci,
            normalizza_voci_prescrizione,
            numero_sedute_globale_da_voci,
            serializza_voci_prescrizione,
        )

        _voci_prescrizione_norm = normalizza_voci_prescrizione(
            plan.get("terapie_prescritte"), plan.get("numero_sedute")
        )
        _has_prescrizione = bool(_voci_prescrizione_norm)
        _nomi_prescrizione_keys = {
            _norm_plan_key(str(v.get("nome") or ""))
            for v in _voci_prescrizione_norm
            if v.get("nome")
        }
        try:
            from core.sporthealth_centro import TERAPIE_FACSIMILE, etiketta_terapia_facsimile

            for t in TERAPIE_FACSIMILE:
                _nomi_prescrizione_keys.add(_norm_plan_key(etiketta_terapia_facsimile(t)))
        except Exception:
            pass
    except Exception:
        CATALOGO_TERAPIE_SET = frozenset()  # type: ignore[misc]
        nomi_da_voci = lambda x: [  # noqa: E731
            str(i).strip() for i in (x if isinstance(x, list) else []) if str(i).strip()
        ]
        serializza_voci_prescrizione = lambda x: list(x)  # noqa: E731
        numero_sedute_globale_da_voci = lambda x: None  # noqa: E731

    if not interventi:
        interventi = _unione_unica(
            _lista_stringhe(plan.get("raccomandazioni_immediate")),
            _lista_stringhe(plan.get("modifiche_terapeutiche")),
        )
    if not esercizi:
        # Binario A: esercizi solo da campi documentati, non da suggerimenti LLM.
        # Non trasformare le terapie della mattonella in esercizi_autocura.
        raw_esercizi = [
            x
            for x in nomi_da_voci(plan.get("terapie_prescritte"))
            if x not in CATALOGO_TERAPIE_SET
            and _norm_plan_key(x) not in _nomi_prescrizione_keys
            and not _has_prescrizione
        ]
        esercizi, extra_mon = _split_esercizi_e_monitoraggio(raw_esercizi)
        if extra_mon:
            monitor = _unione_unica(monitor, extra_mon)
    if not esami:
        esami = _filtra_esami_da_prescrivere(_raccogli_esami_legacy(plan))
    else:
        esami = _filtra_esami_da_prescrivere(esami)

    if not monitor:
        monitor = _unione_unica(monitor)

    monitor = _filtra_monitoraggio_temporale_vago(monitor)
    if not (from_ui or monitor_esplicito):
        esercizi, extra_mon2 = _split_esercizi_e_monitoraggio(esercizi)
        if extra_mon2:
            monitor = _unione_unica(monitor, extra_mon2)
    monitor = _pulisci_voci_monitoraggio(monitor)

    # Evita doppioni tra interventi e monitoraggio (es. follow-up citato due volte).
    inter_keys = {_norm_plan_key(x) for x in interventi}
    monitor = [
        m
        for m in monitor
        if _norm_plan_key(m) not in inter_keys
        and not any(
            len(_norm_plan_key(m)) > 18
            and len(ik) > 18
            and (_norm_plan_key(m) in ik or ik in _norm_plan_key(m))
            for ik in inter_keys
        )
    ]

    plan[CHIAVE_INTERVENTI] = interventi
    plan[CHIAVE_ESERCIZI] = esercizi
    plan[CHIAVE_ESAMI] = esami
    plan[CHIAVE_MONITORAGGIO] = monitor

    try:
        from core.plan_interventi_richness import filtra_interventi_ammissibili

        _tx_early = (trascrizione or "").strip() or str(
            plan.get("_trascrizione_riferimento") or ""
        ).strip()
        # Edit UI / Smart: testo terapista già confermato — non svuotare P
        # con anti-inventiva (laser/kinesi/zampa d'oca digitati restano).
        if not from_ui:
            interventi = filtra_interventi_ammissibili(
                interventi, trascrizione=_tx_early
            )
            plan[CHIAVE_INTERVENTI] = interventi
    except Exception:
        pass

    # Legacy (PDF vecchi / export FSE)
    plan["raccomandazioni_immediate"] = list(interventi)
    # Prescrizione mattonella ha priorità (dict con sedute).
    # Fase A Plan P: NON mirrorare esercizi_autocura in terapie_prescritte.
    if _has_prescrizione and _voci_prescrizione_norm:
        plan["terapie_prescritte"] = serializza_voci_prescrizione(_voci_prescrizione_norm)
        _glob = numero_sedute_globale_da_voci(plan["terapie_prescritte"])
        if _glob is not None:
            plan["numero_sedute"] = _glob
    else:
        plan["terapie_prescritte"] = []

    plan["esami_consigliati"] = list(esami)
    plan["monitoraggio"] = (
        " · ".join(monitor) if monitor else "da definire con il terapista"
    )
    # Non usare più livelli urgenza in referto standard
    if "esami_stratificati" in plan and isinstance(plan.get("esami_stratificati"), list):
        if esami:
            plan["esami_stratificati"] = [{"livello": 3, "voce": v} for v in esami]
        else:
            plan["esami_stratificati"] = []

    deduplica_plan_sezioni(plan)
    tx_plan = (trascrizione or "").strip() or str(
        plan.get("_trascrizione_riferimento") or ""
    ).strip()
    # Edit UI / Smart: non re-iniettare follow-up/esercizi dal grezzo sopra il testo operatore.
    if not from_ui:
        try:
            from core.plan_da_grezzo import arricchisci_plan_da_grezzo

            if tx_plan:
                arricchisci_plan_da_grezzo(plan, grezzo=tx_plan)
                deduplica_plan_sezioni(plan)
        except Exception:
            pass
        try:
            from core.plan_interventi_richness import migliora_interventi_in_seduta

            if tx_plan:
                migliora_interventi_in_seduta(plan, trascrizione=tx_plan)
                deduplica_plan_sezioni(plan)
        except Exception:
            pass
    mf = _pulisci_voci_monitoraggio(_lista_stringhe(plan.get(CHIAVE_MONITORAGGIO)))
    if mf:
        plan[CHIAVE_MONITORAGGIO] = mf
        plan["monitoraggio"] = " · ".join(mf)
    elif not _lista_stringhe(plan.get(CHIAVE_MONITORAGGIO)):
        legacy = str(plan.get("monitoraggio") or "").strip()
        plan["monitoraggio"] = legacy if legacy else "da definire con il terapista"
    # Binario A: niente proposte LLM in Plan
    plan["suggerimenti_terapeutici"] = []
    try:
        from core.plan_output_preferences import applica_preferenze_output_plan

        applica_preferenze_output_plan(plan, prefs=plan.get("_plan_output_preferences"))
    except Exception:
        pass
    try:
        from core.prescrizione_fisioterapica import consolida_prescrizione_vs_piano

        consolida_prescrizione_vs_piano(plan)
        deduplica_plan_sezioni(plan)
    except Exception:
        pass
    try:
        from core.plan_terapie_buckets import distribuisci_terapie_buckets

        distribuisci_terapie_buckets(plan, grezzo=tx_plan)
        deduplica_plan_sezioni(plan)
    except Exception:
        pass
    return plan


def parti_plan_trattamento_per_ui(plan: Dict[str, Any]) -> Tuple[str, str, str, str, str]:
    normalizza_plan_trattamento(plan)
    return (
        "\n".join(_lista_stringhe(plan.get(CHIAVE_INTERVENTI))),
        "\n".join(_lista_stringhe(plan.get(CHIAVE_ESERCIZI))),
        "\n".join(_lista_stringhe(plan.get(CHIAVE_ESAMI))),
        "\n".join(_lista_stringhe(plan.get(CHIAVE_MONITORAGGIO))),
        "\n".join(_lista_stringhe(plan.get(CHIAVE_TERAPIE_IN_CORSO))),
    )


def aggiorna_plan_da_caselle_ui(
    plan: Dict[str, Any],
    interventi_txt: str,
    esercizi_txt: str,
    esami_txt: str,
    monitor_txt: str,
    terapie_in_corso_txt: str = "",
) -> Dict[str, Any]:
    def _lines(t: str) -> List[str]:
        return [pulisci_voce_piano(x) for x in (t or "").splitlines() if pulisci_voce_piano(x)]

    plan[CHIAVE_INTERVENTI] = _lines(interventi_txt)
    plan[CHIAVE_ESERCIZI] = _lines(esercizi_txt)
    plan[CHIAVE_ESAMI] = _filtra_esami_da_prescrivere(_lines(esami_txt))
    plan[CHIAVE_MONITORAGGIO] = _lines(monitor_txt)
    if terapie_in_corso_txt is not None:
        plan[CHIAVE_TERAPIE_IN_CORSO] = _lines(terapie_in_corso_txt)
    plan.pop("monitoraggio", None)
    plan["_plan_from_ui"] = True
    return normalizza_plan_trattamento(plan)
