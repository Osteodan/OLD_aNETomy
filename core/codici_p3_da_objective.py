# -*- coding: utf-8 -*-
"""
P3 = disfunzioni di **attività / partecipazione** (ADL, pratiche di movimento
quotidiane e complesse), evidence-gated — non reperti d'esame.

Regola clinica (canone) — tre strati distinti:

======= ================= ================================================
Strato  Dove vive         Cosa contiene
======= ================= ================================================
O/note  osservazioni_esame  Acquisizione reperti (palpazione, TART, test)
DS      disfunzioni_somatiche  Riporto TART da note (path note→DS intatto)
P3      classificazione_icd    Solo attività di vita (ADL / movimento complesso)
======= ================= ================================================

  - TART / sticky / palpazione / ROM-test / test funzionali → **note → DS**;
    **non** generano né duplicano righe P3. Non spostare TART fuori da DS.
  - P3 ← attività attestabili (S preferito; limitazioni O solo se già clausole
    di attività di vita, non di manovra d'esame).
  - ``integra_codici_p3_da_objective`` chiama ancora SSOT note→DS (preserve),
    poi seeda P3 solo da inventario attività.

Inventario atomico P3:
  - attività da Subjective (voce paziente)
  - limitazioni_funzionali solo se clausola di attività di vita
  - **non** note d'esame / osservazioni / nodi DS Tc

Dedup per (distretto + lato + codice ICF attività d*).
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from core.codici_pdf_distretto import etichetta_distretto_pdf, regione_anatomica_key

# Origini auto sostituibili al re-seed (non lock / non confermate).
_ORIGINI_P3_AUTO = frozenset(
    {
        "accorpato_nodo_regione",
        "disfunzione_somatica",
        "ds_strutturata",
        "componente_o",
        "esame_obiettivo_componente",
        "attivita_s",
        "attivita_vita",
        "ai",
        "gemini",
        "",
    }
)

# Origini tipiche da esame/DS: auto → drop al re-seed (non sono P3 attività).
_ORIGINI_ESAME_NON_P3 = frozenset(
    {
        "accorpato_nodo_regione",
        "disfunzione_somatica",
        "ds_strutturata",
        "esame_obiettivo_componente",
        "o_da_p1",
    }
)

_FONTI_P3_AUTO = frozenset(
    {
        "icf_terapista",
        "funzionamento_o_a",
        "esame_obiettivo",
    }
)

# Reperti O / test / TART: mai candidati P3 (anche se finiscono in «limitazioni»).
_RX_ESAME_NON_P3 = re.compile(
    r"(?i)\b(?:"
    r"tart\b|sticky|palpaz\w*|texture\s+changes?|tenderness|asymmetr\w*|asimmetr\w*|"
    r"tc\s*[:=]?\s*\d|disfunzion\w*\s+somatic|"
    r"test\s+(?:di\s+)?(?:spurling|jobe|las[eè]gue|vassoio|funzional\w*|"
    r"empty\s+can|pollice)|"
    r"all['\u2019]?\s*esame|in\s+sede\s+di\s+esame|"
    r"\brom\b|range\s+of\s+motion|"
    r"dolorabilit\w*|iperton\w*|trigger\s*point|"
    r"valgism\w*|varism\w*|"
    r"apertura\s+(?:della\s+)?bocca\s+dolor\w*|"
    r"limitazion\w*\s+(?:della\s+|di\s+|nel(?:la)?\s+|nella\s+|in\s+)?"
    r"(?:rotazion\w*|flession\w*|estension\w*|elevazion\w*|inclinazion\w*|"
    r"abduzion\w*|adduzion\w*|mobilit\w*|escursion\w*|completa\s+estension\w*)|"
    r"(?:rotazion|flession|estension|elevazion)\w*\s+"
    r"(?:dell?\w*\s+)?(?:anca|spalla|ginocchi|cervical|lombare|cavigli)\w*|"
    r"mobilit[aà]\w*\s+(?:ridott|limitat)\w*|"
    r"(?:ridotta|limitata)\s+mobilit\w*"
    r")\b"
)

# Attività di vita / partecipazione (pratiche di movimento quotidiane e complesse).
_RX_ATTIVITA_VITA_P3 = re.compile(
    r"(?i)\b(?:"
    r"accavall\w*|calzin\w*|(?:indossare|mettere)\s+(?:i\s+)?(?:calzin|vestit|scarpe)|"
    r"vestir\s*|spogliar\w*|allacci\w*|"
    r"lavorare\s+in\s+piedi|stare\s+in\s+piedi|restare\s+sedut|"
    r"sedersi|alzarsi\s+dalla\s+sedia|chinarsi|piegar\w*\s+(?:a\s+)?(?:prendere|raccogliere)|"
    r"cammin\w*|deambul\w*|zoppic\w*|salire\s+(?:le\s+)?scal|scendere\s+(?:le\s+)?scal|"
    r"sollev\w*\s+(?:pesi|oggetti|la\s+spesa)|caricare\s+(?:il\s+)?peso|"
    r"correre|corsa\b|guidare|alla\s+guida|"
    r"mastic\w*|mangiare|"
    r"attivit[aà]\s+(?:quotidiane|lavorativ\w*|sportiv\w*|funzional\w*)|"
    r"pratic\w*\s+(?:il\s+)?(?:sport|pugilat\w*|palestra)|"
    r"\badl\b|pratiche\s+di\s+movimento|"
    r"difficolt[aà]\s+a\s+\w+|impossibilit[aà]\s+(?:ad?\s+|di\s+)?\w+|"
    r"non\s+riesce\s+a\s+\w+|non\s+riesco\s+a\s+\w+"
    r")\b"
)

# ICF attività/partecipazione (d*) — non funzioni corporee b* da esame.
_ICF_ATTIVITA_RULES: Tuple[Tuple[str, str, "re.Pattern[str]"], ...] = (
    (
        "d540",
        "Vestirsi",
        re.compile(
            r"(?i)\b(?:calzin\w*|vestir\w*|spogliar\w*|indossare|allacci\w*|"
            r"mettere\s+(?:i\s+)?(?:calzin|scarpe|vestit))\b"
        ),
    ),
    (
        "d410",
        "Cambiare le posture di base del corpo",
        re.compile(
            r"(?i)\b(?:accavall\w*|alzarsi|sedersi|chinarsi|"
            r"piegar\w*\s+(?:a\s+)?(?:prendere|raccogliere)|accovacci)\b"
        ),
    ),
    (
        "d415",
        "Mantenere una posizione del corpo",
        re.compile(
            r"(?i)\b(?:lavorare\s+in\s+piedi|stare\s+in\s+piedi|"
            r"restare\s+sedut|posizion\w*\s+prolungat|"
            r"tolleranza\s+(?:alla\s+)?seduta|in\s+piedi\s+a\s+lungo)\b"
        ),
    ),
    (
        "d450",
        "Camminare",
        re.compile(r"(?i)\b(?:cammin\w*|deambul\w*|zoppic\w*)\b"),
    ),
    (
        "d455",
        "Muovere il corpo",
        re.compile(
            r"(?i)\b(?:correre|corsa\b|salire\s+(?:le\s+)?scal|"
            r"scendere\s+(?:le\s+)?scal|salt\w*)\b"
        ),
    ),
    (
        "d430",
        "Sollevare e trasportare oggetti",
        re.compile(
            r"(?i)\b(?:sollev\w*|caricare\s+(?:il\s+)?peso|"
            r"trasport\w*\s+(?:pesi|oggetti|spesa))\b"
        ),
    ),
    (
        "d550",
        "Mangiare",
        re.compile(r"(?i)\b(?:mastic\w*|mangiare)\b"),
    ),
    (
        "d920",
        "Tempo libero e svago",
        re.compile(
            r"(?i)\b(?:sport|palestra|pugilat\w*|nuoto|ciclism|"
            r"attivit[aà]\s+sportiv)\b"
        ),
    ),
    (
        "d230",
        "Eseguire la routine quotidiana",
        re.compile(
            r"(?i)\b(?:\badl\b|attivit[aà]\s+quotidiane|"
            r"pratiche\s+di\s+movimento|routine\s+quotidiana)\b"
        ),
    ),
)
_ICF_ATTIVITA_DEFAULT = ("d230", "Limitazione attività quotidiane")

# Filler / meta — corpus-general (non stringhe paziente-specifiche).
_RX_FILLER_O = re.compile(
    r"(?i)^\s*(?:"
    r"non\s+specificat\w*(?:\s+oltre\s+l['\u2019]?anamnesi)?|"
    r"non\s+rilevat\w*|"
    r"nessun(?:o|a)?\s+(?:dato|reperto|fattore)\w*(?:\s+aggiuntiv\w*)?|"
    r"n/?d\.?|"
    r"—|-|"
    r"vedi\s+anamnesi|"
    r"come\s+in\s+anamnesi"
    r")\s*\.?$"
)

_RX_NEGATIVO_ESAME = re.compile(
    r"(?i)\b(?:"
    r"non\s+presenta(?:no)?|"
    r"assenza\s+di|"
    r"senza\s+(?:gonfiore|edema|dolore|dolorabilit)|"
    r"n[eé]\s+dolor"
    r")\b"
)

_RX_FRAGMENTO_VUOTO = re.compile(
    r"(?i)^\s*(?:"
    r"(?:dell?a?|alla|della|del|di)\s+[\w'’]+(?:\s+[\w'’]+)?|"
    r"a\s+livello\s+\w+"
    r")\s*\.?$"
)

_RX_BULLET = re.compile(r"^[-*•●]\s*")
_RX_DISTRETTO_PREFIX = re.compile(
    r"(?i)^\s*(?P<dist>"
    r"cervicale|collo|lombare|dorsale|toracica?|spalla|anca|ginocchio|"
    r"caviglia|piede|gomito|polso|mano|atm|mandibola|sacro|occipital\w*|"
    r"regione\s+occipital\w*"
    r")\s*:\s*(?P<body>.+)$"
)

_RX_LATO = re.compile(
    r"(?i)\b(?:"
    r"(?:a\s+)?(?:destra|sinistra)|"
    r"destr[oa]|sinistr[oa]|"
    r"\bdx\b|\bsx\b|"
    r"controlateral\w*"
    r")\b"
)

_RX_SPLIT_E_LIMIT = re.compile(
    r"(?i)\s+e\s+(?=(?:una\s+|un\s+|marcata\s+|lieve\s+|moderata\s+)?"
    r"(?:limitazion\w*|deficit|rigidit\w*|ipomobil\w*|restrizion\w*))"
)

_ICF_DEFAULT = _ICF_ATTIVITA_DEFAULT

_LAB_TO_DISTRETTO = {
    "collo": "cervicale",
    "dorso": "dorsale",
    "mano_polso": "polso",
    "atm_trigemino": "atm",
    "masticazione": "atm",
    "tallone": "piede",
    "gluteo": "bacino",
    "coscia": "anca",
}


def _norm(s: Any) -> str:
    return str(s or "").strip().lower()


def _is_filler(text: str) -> bool:
    s = _RX_BULLET.sub("", str(text or "").strip())
    if not s or len(s) < 3:
        return True
    if _RX_FILLER_O.match(s):
        return True
    if _RX_FRAGMENTO_VUOTO.match(s):
        return True
    # Frammenti mash («Dell. Anca destra», «della spalla e della regione…»)
    if re.match(r"(?i)^\s*(?:dell?\.?|alla|della)\s+", s) and len(s) < 48:
        if not re.search(
            r"(?i)\b(limitazion|rotazion|elevazion|flession|dolor|tension|rigid|gonfior)\w*",
            s,
        ):
            return True
    return False


def _is_reperto_negativo(text: str) -> bool:
    """Reperti negativi (no gonfiore/dolore) non generano riga P3 disfunzionale."""
    s = str(text or "")
    if not _RX_NEGATIVO_ESAME.search(s):
        return False
    # Se c'è anche un reperto positivo esplicito, non scartare tutto
    if re.search(
        r"(?i)\b(?:limitazion\w*|restrizion\w*|ipomobil\w*|iperton\w*|disfunzion\w*)\b",
        s,
    ):
        return False
    return True


def is_reperto_esame_non_p3(text: str) -> bool:
    """True se il testo è TART / test / ROM d'esame / palpazione — vietato in P3."""
    s = str(text or "").strip()
    if not s:
        return False
    if _RX_ESAME_NON_P3.search(s):
        # Eccezione: stessa frase ha attività di vita esplicita → non è «solo esame»
        if is_attivita_vita_p3(s) and not re.search(
            r"(?i)\b(?:tart\b|sticky|palpaz\w*|tc\s*[:=]?\s*\d|test\s+(?:di\s+)?)\b",
            s,
        ):
            return False
        # TART/sticky/palpazione/test vincono sempre
        if re.search(
            r"(?i)\b(?:tart\b|sticky|palpaz\w*|tc\s*[:=]?\s*\d|"
            r"test\s+(?:di\s+)?(?:spurling|jobe|las[eè]gue|vassoio|funzional)|"
            r"disfunzion\w*\s+somatic|\brom\b)\b",
            s,
        ):
            return True
        # ROM/limitazione di piano articolare senza verbo di vita → esame
        if not is_attivita_vita_p3(s):
            return True
        return False
    return False


def is_attivita_vita_p3(text: str) -> bool:
    """True se clausola di attività quotidiana/complessa (candidato P3)."""
    s = str(text or "").strip()
    if not s or len(s) < 6:
        return False
    if re.search(
        r"(?i)\b(?:tart\b|sticky|palpaz\w*|tc\s*[:=]?\s*\d|"
        r"disfunzion\w*\s+somatic)\b",
        s,
    ):
        return False
    return bool(_RX_ATTIVITA_VITA_P3.search(s))


def _lato_da_testo(text: str) -> str:
    m = _RX_LATO.search(str(text or ""))
    if not m:
        return ""
    tok = m.group(0).lower()
    if "sinistr" in tok or tok.strip() in ("sx", "a sinistra"):
        return "sinistra"
    if "destr" in tok or tok.strip() in ("dx", "a destra"):
        return "destra"
    return ""


def _distretto_da_testo(text: str) -> str:
    blob = str(text or "").strip()
    if not blob:
        return ""
    # Prefisso Distretto:
    m = _RX_DISTRETTO_PREFIX.match(_RX_BULLET.sub("", blob))
    if m:
        lab = m.group("dist").lower()
        if "occipital" in lab:
            return "cervicale"
        if lab in ("collo",):
            return "cervicale"
        if lab.startswith("toracic"):
            return "dorsale"
        if lab in ("mandibola",):
            return "atm"
        k = regione_anatomica_key({"condizione": lab})
        if k:
            return k
        return lab
    k = regione_anatomica_key({"condizione": blob})
    if k:
        return k
    try:
        from core.codici_problema_n_geo import region_labels_da_testo

        labs = region_labels_da_testo(blob)
    except Exception:
        labs = set()
    for lab in (
        "ginocchio",
        "anca",
        "spalla",
        "lombare",
        "collo",
        "dorso",
        "caviglia",
        "piede",
        "gomito",
        "mano_polso",
        "atm_trigemino",
        "masticazione",
        "sacro",
        "tallone",
    ):
        if lab in labs:
            return _LAB_TO_DISTRETTO.get(lab, lab if lab != "sacro" else "bacino")
    if re.search(r"(?i)\boccipital", blob):
        return "cervicale"
    return ""


def _icf_da_testo(text: str) -> Tuple[str, str]:
    """ICF attività (d*) da clausola di vita — non b* da esame."""
    blob = str(text or "")
    for code, label, rx in _ICF_ATTIVITA_RULES:
        if rx.search(blob):
            return code, label
    return _ICF_DEFAULT


def _as_lines(val: Any) -> List[str]:
    if val is None:
        return []
    if isinstance(val, list):
        out: List[str] = []
        for x in val:
            out.extend(_as_lines(x))
        return out
    s = str(val).replace("\r\n", "\n").strip()
    if not s:
        return []
    lines: List[str] = []
    for raw in s.split("\n"):
        core = _RX_BULLET.sub("", raw.strip()).strip()
        if core:
            lines.append(core)
    return lines


def _espandi_clausole(line: str) -> List[str]:
    """Spezza limitazioni composte multi-distretto (corpus-general)."""
    core = _RX_BULLET.sub("", str(line or "").strip()).strip()
    if not core:
        return []
    try:
        from core.soap_output_polish import _expand_limitazione_line

        expanded = _expand_limitazione_line(core)
    except Exception:
        expanded = [core]
    out: List[str] = []
    for frag in expanded or [core]:
        f = str(frag or "").strip()
        if not f:
            continue
        # «… anca destra e marcata limitazione … spalla»
        parts = _RX_SPLIT_E_LIMIT.split(f)
        if len(parts) >= 2:
            for p in parts:
                p = p.strip(" ,;.-")
                if len(p) >= 8:
                    out.append(p if p.endswith(".") else p + ".")
            continue
        out.append(f if f.endswith(".") else f + ".")
    return out or ([core] if core else [])


def _dedup_key(distretto: str, lato: str, codice_icf: str) -> Tuple[str, str, str]:
    return (_norm(distretto), _norm(lato), _norm(codice_icf))


def _clausola_ok_p3_attivita(frag: str) -> bool:
    """Gate: solo attività di vita; mai TART/test/ROM d'esame."""
    if _is_filler(frag) or _is_reperto_negativo(frag):
        return False
    if is_reperto_esame_non_p3(frag):
        return False
    return is_attivita_vita_p3(frag)


def _s_testo_attivita(soap: Dict[str, Any]) -> str:
    if not isinstance(soap, dict):
        return ""
    try:
        from core.codici_coerenza_clinica import estratto_sintomi_riferiti_subjective

        t = estratto_sintomi_riferiti_subjective(soap) or ""
        if t.strip():
            return t
    except Exception:
        pass
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    return str((sub or {}).get("descrizione_sintomi") or "")


def inventario_attivita_da_subjective(soap: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Attività di vita da S (voce paziente) → candidati P3.

    Spezza su frasi/bullet; evidence-gated (niente invent).
    """
    blob = _s_testo_attivita(soap)
    if not blob.strip():
        return []
    chunks: List[str] = []
    for raw in re.split(r"[\n;]+|(?<=[.!?])\s+", blob):
        core = _RX_BULLET.sub("", str(raw or "").strip()).strip()
        if core:
            chunks.append(core)
    out_raw: List[str] = []
    for ch in chunks:
        if not _clausola_ok_p3_attivita(ch):
            # Frase lunga: cerca sotto-match attività senza jargon O
            for m in _RX_ATTIVITA_VITA_P3.finditer(ch):
                a = max(0, m.start() - 40)
                b = min(len(ch), m.end() + 60)
                frag = ch[a:b].strip(" ,;.-")
                if _clausola_ok_p3_attivita(frag) or (
                    is_attivita_vita_p3(frag) and not is_reperto_esame_non_p3(frag)
                ):
                    out_raw.append(frag if frag.endswith(".") else frag + ".")
            continue
        out_raw.append(ch if ch.endswith(".") else ch + ".")
    return _dedup_componenti([(c, "attivita_s") for c in out_raw], prefer_fonti=("attivita_s",))


def _dedup_componenti(
    raw_items: List[Tuple[str, str]],
    *,
    prefer_fonti: Tuple[str, ...] = ("attivita_s", "limitazioni_funzionali"),
) -> List[Dict[str, Any]]:
    prefer = {f: i for i, f in enumerate(prefer_fonti)}
    best: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    order: List[Tuple[str, str, str]] = []
    for cit, fonte in raw_items:
        dist = _distretto_da_testo(cit)
        if not dist:
            # Attività trasversali (calzini/accavallare) senza sede anatomica tipica:
            # ancora ammesse con distretto «funzionale» soft da lato/gesto.
            if is_attivita_vita_p3(cit):
                if re.search(r"(?i)\b(?:calzin|accavall|gamba|pied)\w*", cit):
                    dist = "gamba" if re.search(r"(?i)\bgamba\b", cit) else "arto_inferiore"
                elif re.search(r"(?i)\bmastic\w*|mangiare\b", cit):
                    dist = "atm"
                else:
                    dist = "funzionale"
            else:
                continue
        code, label = _icf_da_testo(cit)
        lato = _lato_da_testo(cit)
        key = _dedup_key(dist, lato, code)
        row = {
            "distretto": dist,
            "lato": lato,
            "codice_icf": code,
            "etichetta_funzione": label,
            "citazione": cit.strip()[:280],
            "fonte_componente": fonte,
        }
        if key not in best:
            best[key] = row
            order.append(key)
        else:
            prev = best[key]
            score_new = (prefer.get(fonte, 50), len(cit))
            score_old = (
                prefer.get(str(prev.get("fonte_componente") or ""), 50),
                len(str(prev.get("citazione") or "")),
            )
            if score_new < score_old:
                best[key] = row
    return [best[k] for k in order]


def inventario_componenti_objective(soap: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Componenti → candidati P3 (solo attività di vita).

    Preferisce S; da O prende solo ``limitazioni_funzionali`` già in forma ADL.
    Non include segni/note/osservazioni/DS (restano in O).
    """
    if not isinstance(soap, dict):
        return []

    raw_items: List[Tuple[str, str]] = []

    # 1) S prima (voce paziente)
    for comp in inventario_attivita_da_subjective(soap):
        cit = str(comp.get("citazione") or "").strip()
        if cit:
            raw_items.append((cit, "attivita_s"))

    obj = soap.get("objective") or soap.get("obiettivo")
    if isinstance(obj, dict):
        for line in _as_lines(obj.get("limitazioni_funzionali")):
            if not _clausola_ok_p3_attivita(line):
                continue
            for frag in _espandi_clausole(line):
                if not _clausola_ok_p3_attivita(frag):
                    continue
                raw_items.append((frag, "limitazioni_funzionali"))

    # osservazioni_esame / segni / DS / fattori: mai seed P3
    return _dedup_componenti(raw_items)


def _motivazione_da_attivita(
    component: Dict[str, Any], soap: Dict[str, Any]
) -> str:
    """Motivazione: citazione attività (S o limitazioni ADL), senza jargon O/TART."""
    cit = str(component.get("citazione") or "").strip()
    if not cit:
        return ""
    fonte = str(component.get("fonte_componente") or "").strip()
    if fonte == "attivita_s":
        return f"Attività riferita (S): {cit}"[:320]
    if fonte == "limitazioni_funzionali":
        return f"Limitazione attività (ADL): {cit}"[:320]
    return f"Attività funzionale: {cit}"[:320]


def riga_icf_da_componente_o(
    component: Dict[str, Any], soap: Optional[Dict[str, Any]] = None
) -> Optional[dict]:
    if not isinstance(component, dict):
        return None
    dist = str(component.get("distretto") or "").strip()
    code = str(component.get("codice_icf") or "").strip().lower()
    if not dist or not code:
        return None
    # Mai b* da esame come P3 attività
    if code.startswith("b") and not is_attivita_vita_p3(
        str(component.get("citazione") or "")
    ):
        return None
    cit = str(component.get("citazione") or "").strip()
    if cit and not _clausola_ok_p3_attivita(cit) and not is_attivita_vita_p3(cit):
        return None
    if cit and is_reperto_esame_non_p3(cit):
        return None
    label_fun = str(component.get("etichetta_funzione") or _ICF_DEFAULT[1])
    label_dist = etichetta_distretto_pdf(dist) or dist.replace("_", " ")
    lato = str(component.get("lato") or "").strip()
    lato_sfx = f" {lato}" if lato else ""
    cond = f"{code.upper()} — {label_fun} {label_dist.lower()}{lato_sfx}"
    if cit and len(cit) < 120:
        if _norm(label_fun) not in _norm(cit)[:40]:
            cond = f"{cond} ({cit.rstrip('.')})"
    fonte_comp = str(component.get("fonte_componente") or "")
    origine = "attivita_s" if fonte_comp == "attivita_s" else "attivita_vita"
    if fonte_comp == "limitazioni_funzionali":
        origine = "attivita_vita"
    row = {
        "condizione": cond[:900],
        "codice_icf": code,
        "codice": code,
        "tipo": "ICF",
        "fonte_codifica": "icf_terapista",
        "origine_codifica": origine,
        "sezione_ui": "codici_soap",
        "regione_anatomica": dist,
        "distretto_icf": dist,
        "lato_distretto": lato or None,
        "stato_rilevazione": "🤖 Automatica",
        "tipo_problema_suggested": "attuale",
        "citazione_esame": cit[:280] if cit else None,
        "motivazione": _motivazione_da_attivita(component, soap or {}),
    }
    try:
        from core.codici_termine_who_strato import arricchisci_voce_icf_termine_who

        row = arricchisci_voce_icf_termine_who(row)
    except Exception:
        pass
    return row


def estrai_righe_icf_da_componenti_o(soap: Dict[str, Any]) -> List[dict]:
    out: List[dict] = []
    for comp in inventario_componenti_objective(soap):
        row = riga_icf_da_componente_o(comp, soap)
        if row:
            out.append(row)
    return out


def _voce_p3_auto_sostituibile(item: dict) -> bool:
    """True se riga P3 automatica può essere sostituita dal re-seed componenti/DS."""
    if not isinstance(item, dict):
        return False
    if bool(item.get("confermato_umano")) or _norm(item.get("stato_pipeline")) == "confermato_umano":
        return False
    try:
        from core.codici_lock_operatore import voce_lock_operatore

        if voce_lock_operatore(item):
            return False
    except Exception:
        pass
    if item.get("ambito_ui_operatore"):
        return False
    fc = _norm(item.get("fonte_codifica"))
    orig = _norm(item.get("origine_codifica"))
    if fc in _FONTI_P3_AUTO:
        if orig in _ORIGINI_P3_AUTO or not orig:
            return True
        # Gemini spesso lascia origine vuota o «ai»
        if orig in ("ai", "gemini", "llm"):
            return True
    if orig in ("accorpato_nodo_regione", "disfunzione_somatica", "ds_strutturata", "componente_o"):
        return True
    return False


def _chiave_p3_voce(item: dict) -> Tuple[str, str, str]:
    dist = _norm(item.get("distretto_icf") or item.get("regione_anatomica") or "")
    if not dist:
        dist = _norm(
            regione_anatomica_key(
                {
                    "condizione": " ".join(
                        str(item.get(k) or "")
                        for k in ("condizione", "motivazione", "citazione_esame")
                    )
                }
            )
        )
    lato = _norm(item.get("lato_distretto") or "")
    if not lato:
        lato = _lato_da_testo(
            " ".join(str(item.get(k) or "") for k in ("condizione", "motivazione", "citazione_esame"))
        )
    code = _norm(item.get("codice_icf") or item.get("codice") or "")
    return (dist, lato, code)


def _voce_auto_esame_non_p3(item: dict) -> bool:
    """True se riga auto deriva da TART/DS/esame (da droppare: non è P3 attività)."""
    if not isinstance(item, dict):
        return False
    orig = _norm(item.get("origine_codifica"))
    if orig in _ORIGINI_ESAME_NON_P3:
        return True
    if orig == "componente_o":
        # Legacy seed da ROM/note: drop se testo esame o codice b*
        code = _norm(item.get("codice_icf") or item.get("codice") or "")
        blob = " ".join(
            str(item.get(k) or "")
            for k in ("condizione", "motivazione", "citazione_esame")
        )
        if code.startswith("b") or is_reperto_esame_non_p3(blob):
            return True
        if not is_attivita_vita_p3(blob):
            return True
    blob = " ".join(
        str(item.get(k) or "")
        for k in ("condizione", "motivazione", "citazione_esame")
    )
    if re.search(
        r"(?i)\b(?:tart\b|sticky|palpaz\w*|tc\s*max|disfunzion\w*\s+somatic|"
        r"accorpato\s+nodo)\b",
        blob,
    ):
        return True
    code = _norm(item.get("codice_icf") or item.get("codice") or "")
    if code.startswith("b") and _norm(item.get("fonte_codifica")) in _FONTI_P3_AUTO:
        if not is_attivita_vita_p3(blob):
            return True
    return False


def integra_codici_p3_da_objective(
    codici: Any,
    soap: Dict[str, Any],
) -> List[dict]:
    """
    Re-seed P3 da inventario **attività di vita** (S + limitazioni ADL), deduplicato.

    Non seeda da DS/TART/note d'esame/ROM-test. Droppa auto P3 d'esame legacy.
    Preserva voci lock/confermate/manuali.
    """
    if not isinstance(soap, dict):
        return codici if isinstance(codici, list) else []

    # Hook SSOT: allinea O (DS restano in O; non diventano P3).
    try:
        from core.soap_ssot_objective import allinea_objective_ssot

        allinea_objective_ssot(
            soap,
            scrub=False,
            sync_ds=True,
            sanitize_icf=False,
            preserve_prosa=True,
        )
    except Exception:
        pass

    base = [copy.deepcopy(c) for c in (codici or []) if isinstance(c, dict)]

    # Solo attività (S / limitazioni ADL) — mai DS / note esame
    comp_rows = estrai_righe_icf_da_componenti_o(soap)

    inventory: Dict[Tuple[str, str, str], dict] = {}
    inv_order: List[Tuple[str, str, str]] = []
    for r in comp_rows:
        key = _chiave_p3_voce(r)
        if not key[0] or not key[2]:
            continue
        if key not in inventory:
            inv_order.append(key)
            inventory[key] = r
        else:
            # Preferisci evidenza da S
            prev = inventory[key]
            if _norm(r.get("origine_codifica")) == "attivita_s":
                inventory[key] = r
            elif _norm(prev.get("origine_codifica")) != "attivita_s":
                inventory[key] = r

    # Chiavi senza lato collassano sulla variante lateralizzata (stesso distretto+icf)
    soft_drop: set = set()
    for key in list(inventory.keys()):
        dist, lato, code = key
        if lato:
            soft = (dist, "", code)
            if soft in inventory and soft != key:
                sided = inventory[key]
                bare = inventory[soft]
                if not sided.get("motivazione") and bare.get("motivazione"):
                    sided = copy.deepcopy(sided)
                    sided["motivazione"] = bare["motivazione"]
                    inventory[key] = sided
                if not sided.get("citazione_esame") and bare.get("citazione_esame"):
                    sided = copy.deepcopy(inventory[key])
                    sided["citazione_esame"] = bare["citazione_esame"]
                    inventory[key] = sided
                soft_drop.add(soft)
    for soft in soft_drop:
        inventory.pop(soft, None)
        if soft in inv_order:
            inv_order = [k for k in inv_order if k != soft]

    preserved: List[dict] = []
    for c in base:
        if not _voce_p3_auto_sostituibile(c):
            preserved.append(c)
            continue
        # Auto da TART/DS/esame ROM → drop (non P3)
        if _voce_auto_esame_non_p3(c):
            continue
        key = _chiave_p3_voce(c)
        if key[0] and key[2] and key in inventory:
            continue
        mot = str(c.get("motivazione") or c.get("condizione") or "")
        if _is_filler(mot):
            continue
        soft = (_norm(key[0]), "", _norm(key[2]))
        if soft[0] and soft[2] and soft in inventory and key[1]:
            continue
        if soft[0] and soft[2]:
            if any(
                k[0] == soft[0] and k[2] == soft[2]
                for k in inventory
            ) and _norm(c.get("fonte_codifica")) in _FONTI_P3_AUTO:
                continue
        # Conserva auto P3 attività non coperte (es. d* già corretti)
        code = _norm(c.get("codice_icf") or c.get("codice") or "")
        blob = " ".join(
            str(c.get(k) or "") for k in ("condizione", "motivazione", "citazione_esame")
        )
        if code.startswith("d") and is_attivita_vita_p3(blob):
            preserved.append(c)
            continue
        if inventory and _norm(c.get("fonte_codifica")) in _FONTI_P3_AUTO:
            if key[0] and any(k[0] == key[0] for k in inventory):
                continue
            # Auto generica non-attività → drop
            if not is_attivita_vita_p3(blob):
                continue
        preserved.append(c)

    seen_keys = {_chiave_p3_voce(c) for c in preserved if _chiave_p3_voce(c)[0]}
    merged = list(preserved)
    for key in inv_order:
        r = inventory.get(key)
        if not r:
            continue
        if key in seen_keys:
            continue
        # Evita doppio se preserved ha stessa sede+icf senza lato
        soft = (key[0], "", key[2])
        if soft in seen_keys and not key[1]:
            continue
        merged.append(r)
        seen_keys.add(key)

    # Motivazioni ICF O: stesso distretto della riga (no mashup piede+cervicale).
    try:
        from core.soap_ssot_objective import sanitizza_motivazioni_icf_o_cross_distretto

        sanitizza_motivazioni_icf_o_cross_distretto(merged, soap=soap)
    except Exception:
        pass

    return merged
