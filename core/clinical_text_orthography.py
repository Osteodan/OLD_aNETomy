# -*- coding: utf-8 -*-
"""Bonifica ortografia clinica italiana (apostrofi, punteggiatura, refusi ASR)."""

from __future__ import annotations

import re
from typing import Any, Dict, List

# Refusi ASR / farmaci (frasi contestuali, evitano sostituzioni isolate aggressive).
_ASR_PHRASE_FIXES: tuple[tuple[str, str], ...] = (
    (r"(?i)\bbulldog\.?\s*e\s*mugiano\.?\b", "metformina e Ozempic"),
    (r"(?i)\bdettagli\s+sul\s+farmaco\s+bulldog", "dettagli sul farmaco Ozempic"),
)

# Terminologia clinica canonica (forma corretta del distretto/anatomia).
_TERMINI_CLINICI_RX: tuple[re.Pattern, ...] = (
    re.compile(r"(?i)\bmezz[oa]\s+pied[ei]\b"),
    re.compile(r"(?i)\bmezzopied[ei]\b"),
)


def _fix_termini_clinici(t: str) -> str:
    """«mezzo piede»/«mezzopiede» → «mesopiede» (preserva la maiuscola iniziale)."""
    def _repl(m: "re.Match[str]") -> str:
        return "Mesopiede" if m.group(0)[:1].isupper() else "mesopiede"

    for rx in _TERMINI_CLINICI_RX:
        t = rx.sub(_repl, t)
    return t


# Accenti mancanti su termini clinici frequenti (parola intera).
_ACCENT_FIXES: tuple[tuple[str, str], ...] = (
    (r"\bcomorbidita\b", "comorbidità"),
    (r"\bcomorbidita'", "comorbidità"),
    (r"\bpriorita\b", "priorità"),
    (r"\bseverita\b", "severità"),
)

_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\u2600-\u27BF"
    "]+",
    flags=re.UNICODE,
)


def _fix_elision_apostrophes(text: str) -> str:
    t = text
    t = re.sub(
        r"\bl\.([aeiouàèéìòù])",
        lambda m: "l'" + m.group(1),
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"\bl([AEIOUÀÈÉÌÒÙ])([a-zàèéìòù]+)",
        lambda m: "l'" + m.group(1).lower() + m.group(2),
        t,
    )
    for prep in ("dell", "dall", "nell", "sull", "coll", "all", "quest"):
        t = re.sub(
            rf"\b{prep}\.([a-zàèéìòù])",
            lambda m, p=prep: f"{p}'" + m.group(1),
            t,
            flags=re.IGNORECASE,
        )
        # «dell. Articolazione» / «all. Apertura» (punto + spazio + maiuscola)
        t = re.sub(
            rf"\b{prep}\.\s*([AEIOUÀÈÉÌÒÙ])",
            lambda m, p=prep: f"{p}'" + m.group(1).lower(),
            t,
        )
        # «all Apertura» / «dell Articolazione» (apostrofo perso, spazio + maiuscola)
        t = re.sub(
            rf"\b{prep}\s+([AEIOUÀÈÉÌÒÙ][a-zàèéìòù]{{2,}})",
            lambda m, p=prep: f"{p}'" + m.group(1)[0].lower() + m.group(1)[1:],
            t,
        )
    t = re.sub(
        r"\bun\.([AEIOUÀÈÉÌÒÙ])",
        lambda m: "un'" + m.group(1).lower(),
        t,
    )
    t = re.sub(
        r"\bcom\.([aeiouàèéìòù])",
        lambda m: "com'" + m.group(1),
        t,
        flags=re.IGNORECASE,
    )
    # Elisione "d'" davanti a vocale minuscola (es. «onde d.urto» → «onde d'urto»).
    # Solo "d." + vocale minuscola senza spazio: evita iniziali tipo «vitamina D. Assunzione».
    t = re.sub(
        r"\bd\.([aeiouàèéìòù])",
        lambda m: "d'" + m.group(1),
        t,
        flags=re.IGNORECASE,
    )
    return t


def _fix_spacing_punctuation_artifacts(text: str) -> str:
    """
    Refusi tipici da merge ASR / glue di frammenti:
    «di.addormentamento», «addormentamentoE minore», «).].»
    """
    t = str(text or "")
    if not t:
        return t
    # Punto spurio tra lettere (solo minuscole: evita di toccare sigle): di.addormentamento
    t = re.sub(r"(?<=[a-zàèéìòù])\.(?=[a-zàèéìòù])", " ", t)
    # «dell.Articolazione» (punto attaccato a maiuscola) → spazio gestito dalle elisioni
    t = re.sub(
        r"(?<=[a-zàèéìòù])\.(?=[AEIOUÀÈÉÌÒÙ])",
        ".",
        t,
    )
    # Congiunzione MAIUSCOLA attaccata: addormentamentoE minore → addormentamento e minore
    # (solo maiuscole: la «e» finale di «sollevare» non deve spezzarsi)
    t = re.sub(
        r"(?<=[a-zàèéìòù])([EOA])(?=\s+[a-zàèéìòù])",
        lambda m: " " + m.group(1).lower(),
        t,
    )
    # Parentesi / parentesi quadre / punti in coda: ).].  ].  .)
    t = re.sub(r"\)\s*\]+\s*\.?", ").", t)
    t = re.sub(r"\]+\s*\)+\s*\.?", ").", t)
    t = re.sub(r"\]+\s*\.+", ".", t)
    t = re.sub(r"\.+\s*\]+", ".", t)
    t = re.sub(r"\(\s*\)", "", t)
    t = re.sub(r"\[\s*\]", "", t)
    # Spazio mancante dopo virgola/punto e virgola (non dopo cifre tipo 5,6)
    t = re.sub(r"([,;:])(?=[A-Za-zÀ-ÖØ-öø-ÿ])", r"\1 ", t)
    # Spazio prima di parentesi aperta se manca
    t = re.sub(r"(?<=[a-zàèéìòù0-9])\(", " (", t, flags=re.IGNORECASE)
    # Solo spazi/tab: NON collassare i newline (rompono ANAMNESI/OBIETTIVO/PLAN).
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"([.!?]){2,}", r"\1", t)
    t = re.sub(r"[ \t]+([,.;:!?])", r"\1", t)
    return t


def normalize_clinical_italian_orthography(text: str) -> str:
    """
    Corregge refusi ricorrenti in output Step 1 / SOAP / PDF:
    apostrofi persi (lImpatto, dell.irritazione), doppi punti, emoji PDF, farmaci ASR,
    spaziature e punteggiatura da glue ASR.
    """
    if not isinstance(text, str) or not text.strip():
        return text or ""

    t = text.replace("\r\n", "\n")
    t = _EMOJI_RE.sub("", t)
    t = re.sub(r"\bn\s+Automatica\b", "Automatica", t, flags=re.IGNORECASE)
    t = re.sub(
        r"Stato\s+rilevazione:\s*n\s+Automatica",
        "Stato rilevazione: Automatica",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(r"\.{2,}", ".", t)
    t = re.sub(r"\s+\.", ".", t)
    t = re.sub(r"\.\s*,", ",", t)
    t = re.sub(r",\s*,+", ", ", t)
    t = re.sub(r",\s*\.", ".", t)

    for pat, repl in _ASR_PHRASE_FIXES:
        t = re.sub(pat, repl, t)
    for pat, repl in _ACCENT_FIXES:
        t = re.sub(pat, repl, t, flags=re.IGNORECASE)
    t = _fix_termini_clinici(t)

    # Prima le elisioni (dell.irritazione → dell'irritazione), poi glue ASR
    t = _fix_elision_apostrophes(t)
    t = re.sub(
        r"\bdell([A-Z][a-z]{2,})\b",
        lambda m: f"dell'{m.group(1)[0].lower()}{m.group(1)[1:]}",
        t,
    )
    t = re.sub(r"(?i)\bdell(anca|omero|auto|irritazione)\b", r"dell'\1", t)
    t = _fix_spacing_punctuation_artifacts(t)
    t = re.sub(r"\s+Traumi remoti:\s*$", "", t, flags=re.IGNORECASE)
    t = re.sub(
        r"([.!?])\s+([a-zàèéìòù])",
        lambda m: f"{m.group(1)} {m.group(2).upper()}",
        t,
    )
    t = re.sub(r"\bAllerta\.", "allerta", t)
    t = _fix_spacing_punctuation_artifacts(t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r" *\n *", "\n", t)
    return t.strip()


def _walk_apply(obj: Any, fn) -> None:
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if isinstance(v, str):
                obj[k] = fn(v)
            else:
                _walk_apply(v, fn)
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            if isinstance(item, str):
                obj[i] = fn(item)
            else:
                _walk_apply(item, fn)


def apply_orthography_to_step1_parsed_inplace(data: Dict[str, Any]) -> None:
    """Applica normalizzazione a narrativa e array estratto Step 1."""
    if not isinstance(data, dict):
        return
    fn = normalize_clinical_italian_orthography
    for key in ("narrativa_clinica_estratta",):
        if isinstance(data.get(key), str):
            data[key] = fn(data[key])
    structured = data.get("estratto_strutturato")
    if isinstance(structured, dict):
        _walk_apply(structured, fn)
    cmr = data.get("clinical_medical_reasoning")
    if isinstance(cmr, dict):
        _walk_apply(cmr, fn)


def apply_orthography_to_objective_inplace(obj: Dict[str, Any]) -> None:
    """Apostrofi e refusi su campi testo libero e note d'esame in objective."""
    if not isinstance(obj, dict):
        return
    fn = normalize_clinical_italian_orthography
    for key in ("segni_clinici", "limitazioni_funzionali", "fattori_rischio"):
        if isinstance(obj.get(key), str) and obj.get(key).strip():
            obj[key] = fn(obj[key])
    obs = obj.get("osservazioni_esame")
    if isinstance(obs, list):
        obj["osservazioni_esame"] = [fn(str(x)) for x in obs if str(x).strip()]
    elif isinstance(obs, str) and obs.strip():
        obj["osservazioni_esame"] = fn(obs)
    for key in ("nota_disfunzioni_somatiche", "nota_trigger_point"):
        if isinstance(obj.get(key), str) and obj.get(key).strip():
            obj[key] = fn(obj[key])
    ds_list = obj.get("disfunzioni_somatiche")
    if isinstance(ds_list, list):
        for ds in ds_list:
            if isinstance(ds, dict) and isinstance(ds.get("note"), str):
                ds["note"] = fn(ds["note"])
            if isinstance(ds, dict) and isinstance(ds.get("stato_rilevazione"), str):
                ds["stato_rilevazione"] = fn(ds["stato_rilevazione"])
