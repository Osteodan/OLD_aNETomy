# -*- coding: utf-8 -*-
"""Privacy post-LLM: ban su tracce dialogo, date assolute, nomi, luoghi identificanti.

Allinea Privacy by Design: il grezzo è già anonimizzato in ingresso; questi scrub
impediscono che il modello reintroduca citazioni ASR, date precise o anagrafe.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

# Blocco da iniettare nei prompt Step1 / EC / Pipeline B / Smart.
PRIVACY_LLM_OUTPUT_BAN = """
**PRIVACY — VIETATO in output (anche se compare nel transcript):**
- Nomi propri di persone (paziente, familiari, medici, colleghi).
- Date assolute identificanti (DOB, es. 12/03/2024, 12 marzo 2024, 2024-03-12).
  Consentito: timing clinico relativo («circa 10 giorni fa», «anni fa») oppure
  ancoraggio seduta privacy-safe senza giorno (mese+anno: «verso fine giugno 2026»)
  quando il fatto è riusato tra sedute.
- Tracce di colloquio: citazioni dialogo, tag speaker ([Paziente]/[Terapista]), «come detto nel colloquio», «nel trascritto», virgolettati ASR lunghi.
- Luoghi/cliniche/città identificanti: usa «altro centro» / tipo prestazione, mai nomi di strutture.
- Qualsiasi dato che consenta re-identificazione.
""".strip()

_RX_SPEAKER_TAG = re.compile(
    # Solo tag speaker espliciti ([Paziente]: / Paziente:) — NON la parola «paziente» nuda.
    r"\[\s*(?:Paziente|Terapista|Medico|Operatore|Doctor|Patient)\s*\]\s*:?"
    r"|(?:(?<=^)|(?<=\n))\s*(?:Paziente|Terapista|Medico|Operatore|Doctor|Patient)\s*:",
    re.I,
)
_RX_DIALOGUE_META = re.compile(
    r"(?i)\b(?:"
    r"come\s+detto\s+(?:nel|in)\s+(?:colloquio|trascritto|seduta)|"
    r"come\s+riferito\s+nel\s+(?:colloquio|trascritto)|"
    r"nel\s+trascritto|"
    r"dalla\s+trascrizione|"
    r"il\s+paziente\s+dice\s*[«\"']|"
    r"cito\s+dal\s+colloquio"
    r")\b[^.!\n]*[.!]?"
)
_RX_QUOTED_ASR = re.compile(r"[«\"]([^»\"]{40,})[»\"]")
_RX_ABS_DATE_ISO = re.compile(r"\b(?:19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\b")
_RX_ABS_DATE_DMY = re.compile(
    r"\b\d{1,2}[/.-]\d{1,2}[/.-](?:19|20)?\d{2}\b"
)
_RX_ABS_DATE_IT = re.compile(
    r"\b\d{1,2}\s+"
    r"(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
    r"settembre|ottobre|novembre|dicembre)\s+(?:19|20)\d{2}\b",
    re.I,
)
_RX_YEAR_ONLY_CONTEXT = re.compile(
    r"(?i)\b(?:il|dal|nel|fino\s+al)\s+(?:19|20)\d{2}\b"
)
# Nome CapWord + CapWord (es. Mario Rossi) — conservativo.
_RX_NAMEISH = re.compile(
    r"\b([A-ZÀÉÈÌÒÙ][a-zàèéìòù']{2,})"
    r"(?:\s+([A-ZÀÉÈÌÒÙ][a-zàèéìòù']{2,})){1,2}\b"
)
# «Il paziente Luca» / «paziente Marco, 41 anni» — nome isolato dopo paziente/sig.
_RX_PAZIENTE_GIVEN = re.compile(
    r"(?i)\b((?:il|la)\s+)?paziente\s+"
    r"([A-ZÀÉÈÌÒÙ][a-zàèéìòù']{2,})"
    r"(?=\s*[,.;:·•…]|\s+\d|\s+(?:anni|si|riferisce|presenta|ha|è|e')\b|$)"
)
_RX_SIG_GIVEN = re.compile(
    r"(?i)\b(sig\.?ra?|signor[ae]?|dott\.?ssa?|dr\.?ssa?)\s+"
    r"([A-ZÀÉÈÌÒÙ][a-zàèéìòù']{2,})\b"
)

# Nomi di battesimo italiani comuni (bare token → [Paziente]). Cognomi solo via
# Nome+Cognome (_RX_NAMEISH) o known_names da anagrafica.
_COMMON_IT_GIVEN = frozenset(
    {
        "mario",
        "luigi",
        "giuseppe",
        "francesco",
        "antonio",
        "giovanni",
        "luca",
        "marco",
        "andrea",
        "matteo",
        "alessandro",
        "lorenzo",
        "davide",
        "paolo",
        "stefano",
        "riccardo",
        "simone",
        "fabio",
        "roberto",
        "michele",
        "nicola",
        "daniele",
        "emanuele",
        "salvatore",
        "vincenzo",
        "angelo",
        "carlo",
        "pietro",
        "alberto",
        "enrico",
        "massimo",
        "claudio",
        "giulio",
        "tommaso",
        "samuele",
        "gabriele",
        "cristian",
        "christian",
        "diego",
        "ivan",
        "kevin",
        "manuel",
        "mirko",
        "nanni",
        "ugo",
        "maria",
        "anna",
        "giulia",
        "francesca",
        "laura",
        "sara",
        "chiara",
        "elena",
        "valentina",
        "alessia",
        "martina",
        "silvia",
        "paola",
        "elisa",
        "federica",
        "giorgia",
        "sofia",
        "rosa",
        "angela",
        "barbara",
        "carla",
        "cinzia",
        "daniela",
        "debora",
        "eleonora",
        "irene",
        "ilaria",
        "lucia",
        "marta",
        "monica",
        "nadia",
        "patrizia",
        "rita",
        "roberta",
        "serena",
        "simona",
        "stefania",
        "teresa",
        "vanessa",
        "veronica",
    }
)

_NAMEISH_ALLOW = frozenset(
    {
        "dolore",
        "cervicale",
        "lombare",
        "ginocchio",
        "spalla",
        "anca",
        "piede",
        "destra",
        "sinistra",
        "bilaterale",
        "intervento",
        "frattura",
        "trauma",
        "paziente",
        "terapista",
        "osteopata",
        "fisioterapista",
        "clinica",
        "texture",
        "changes",
        "assessment",
        "subjective",
        "objective",
        "plan",
    }
)

_PROBLEMA_TEXT_KEYS = frozenset(
    {
        "descrizione",
        "diagnosi",
        "label",
        "motivazione",
        "condizione",
        "condition",
        "descrizione_breve",
        "descrizione_codice",
        "nota",
        "testo",
        "sintesi",
        "evidenza",
    }
)


def _scrub_nameish(text: str) -> str:
    def _repl(m: re.Match) -> str:
        full = m.group(0)
        parts = full.split()
        if any(p.lower() in _NAMEISH_ALLOW for p in parts):
            return full
        return "[Paziente]"

    return _RX_NAMEISH.sub(_repl, text)


def _scrub_paziente_given(text: str) -> str:
    """Toglie il nome dopo «paziente» / titoli (es. «Il paziente Luca» → «Il paziente»)."""

    def _repl_paz(m: re.Match) -> str:
        art = (m.group(1) or "").strip()
        return f"{art} paziente".strip() if art else "paziente"

    t = _RX_PAZIENTE_GIVEN.sub(_repl_paz, text)
    t = _RX_SIG_GIVEN.sub(r"\1 [Paziente]", t)
    return t


def _scrub_known_and_common_names(
    text: str,
    *,
    known_names: Optional[Sequence[str]] = None,
) -> str:
    """Sostituisce nomi noti (anagrafica) e comuni italiani isolati."""
    t = text
    names: List[str] = []
    for n in known_names or ():
        s = str(n or "").strip()
        if len(s) >= 3:
            names.append(s)
    # Dedup case-insensitive, preferisci i più lunghi
    seen = {x.lower() for x in names}
    for n in sorted(_COMMON_IT_GIVEN, key=len, reverse=True):
        if n not in seen and " " not in n:
            names.append(n.title() if n.islower() else n)
            seen.add(n)
    names.sort(key=len, reverse=True)
    for name in names:
        if len(name) < 3:
            continue
        # Evita sostituzione mid-word; case-insensitive.
        rx = re.compile(rf"\b{re.escape(name)}\b", re.IGNORECASE)
        if rx.search(t):
            # Non toccare se è già placeholder
            t = rx.sub("[Paziente]", t)
    # Collassa «Il paziente [Paziente]» → «Il paziente»
    t = re.sub(
        r"(?i)\b((?:il|la)\s+)?paziente\s*\[paziente\]",
        lambda m: f"{(m.group(1) or '').strip()} paziente".strip() or "paziente",
        t,
    )
    t = re.sub(r"(?i)\[paziente\]\s*\[paziente\]", "[Paziente]", t)
    return t


def scrub_llm_clinical_text(
    text: str,
    *,
    known_names: Optional[Sequence[str]] = None,
) -> str:
    """Scrub deterministico su testo clinico generato da LLM."""
    t = (text or "").strip()
    if not t:
        return ""
    t = _RX_SPEAKER_TAG.sub("", t)
    t = _RX_DIALOGUE_META.sub("", t)
    t = _RX_QUOTED_ASR.sub("", t)
    t = _RX_ABS_DATE_ISO.sub("in data non specificata", t)
    t = _RX_ABS_DATE_DMY.sub("in data non specificata", t)
    t = _RX_ABS_DATE_IT.sub("in periodo non specificato", t)
    t = _RX_YEAR_ONLY_CONTEXT.sub("in periodo non specificato", t)
    t = _scrub_paziente_given(t)
    t = _scrub_known_and_common_names(t, known_names=known_names)
    t = _scrub_nameish(t)
    try:
        from core.soap_compila_da_step1 import scrub_privacy_clinical_text

        t = scrub_privacy_clinical_text(t)
    except Exception:
        pass
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    t = re.sub(r"\s+([,.;:])", r"\1", t)
    return t.strip(" ,;.\n\t")


def _scrub_list(
    items: Any,
    *,
    known_names: Optional[Sequence[str]] = None,
) -> List[Any]:
    out: List[Any] = []
    if not isinstance(items, list):
        return out
    for it in items:
        if isinstance(it, dict):
            out.append(_scrub_dict(it, known_names=known_names))
            continue
        s = scrub_llm_clinical_text(str(it or ""), known_names=known_names)
        if s:
            out.append(s)
    return out


def _scrub_dict(
    d: Dict[str, Any],
    *,
    known_names: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    out = dict(d)
    for k, v in list(out.items()):
        if isinstance(v, str) and v.strip():
            if k in _PROBLEMA_TEXT_KEYS or k.endswith("_testo") or "descrizione" in k:
                out[k] = scrub_llm_clinical_text(v, known_names=known_names)
            elif k in (
                "voce_paziente",
                "evento",
                "terminologia_clinica",
                "testo",
                "periodo",
                "dominio",
                "motivazione",
                "condizione",
            ):
                out[k] = scrub_llm_clinical_text(v, known_names=known_names)
        elif isinstance(v, list):
            out[k] = _scrub_list(v, known_names=known_names)
        elif isinstance(v, dict):
            out[k] = _scrub_dict(v, known_names=known_names)
    return out


def scrub_step1_parsed_privacy(
    parsed: Optional[Dict[str, Any]],
    *,
    known_names: Optional[Sequence[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Applica scrub su estratto Step1 / lean / EC-normalized."""
    if not isinstance(parsed, dict):
        return parsed
    out = dict(parsed)
    for key in ("narrativa_clinica_estratta", "note_operatore_integrale"):
        if isinstance(out.get(key), str) and out[key].strip():
            out[key] = scrub_llm_clinical_text(out[key], known_names=known_names)
    es = out.get("estratto_strutturato")
    if isinstance(es, dict):
        es2 = dict(es)
        for k, v in list(es2.items()):
            if isinstance(v, list):
                es2[k] = _scrub_list(v, known_names=known_names)
            elif isinstance(v, str) and v.strip():
                es2[k] = scrub_llm_clinical_text(v, known_names=known_names)
        out["estratto_strutturato"] = es2
    for list_key in (
        "sintomi_attuali",
        "timeline_anamnesi",
        "reperti_esame_seduta",
        "test_funzionali_seduta",
        "indicazioni_terapista",
        "percorso_cure",
    ):
        if isinstance(out.get(list_key), list):
            out[list_key] = _scrub_list(out[list_key], known_names=known_names)
    return out


def scrub_soap_privacy_inplace(
    soap: Optional[Dict[str, Any]],
    *,
    known_names: Optional[Sequence[str]] = None,
    codici: Optional[List[Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    """Scrub S/O/A/P e problemi_clinici nested; opzionalmente anche lista codici."""
    if not isinstance(soap, dict):
        return soap
    sub = soap.get("subjective")
    if isinstance(sub, dict):
        for k in (
            "descrizione_sintomi",
            "storia_clinica",
            "medicazioni_attuali",
            "fattori_aggravanti",
            "fattori_allevianti",
        ):
            v = sub.get(k)
            if isinstance(v, str) and v.strip():
                sub[k] = scrub_llm_clinical_text(v, known_names=known_names)
            elif isinstance(v, list):
                sub[k] = _scrub_list(v, known_names=known_names)
        soap["subjective"] = sub
    for section in ("assessment", "plan", "objective"):
        blk = soap.get(section)
        if not isinstance(blk, dict):
            continue
        for k, v in list(blk.items()):
            if isinstance(v, str) and v.strip():
                blk[k] = scrub_llm_clinical_text(v, known_names=known_names)
            elif isinstance(v, list):
                blk[k] = _scrub_list(v, known_names=known_names)
            elif isinstance(v, dict):
                blk[k] = _scrub_dict(v, known_names=known_names)
        soap[section] = blk
    if isinstance(codici, list):
        for i, c in enumerate(codici):
            if isinstance(c, dict):
                codici[i] = _scrub_dict(c, known_names=known_names)
    return soap


def text_has_privacy_leak(text: str) -> bool:
    """True se restano pattern vietati (per test / gate soft)."""
    t = text or ""
    if _RX_ABS_DATE_ISO.search(t) or _RX_ABS_DATE_DMY.search(t) or _RX_ABS_DATE_IT.search(t):
        return True
    if re.search(r"(?i)\[?\s*paziente\s*\]\s*:", t):
        return True
    if re.search(r"(?i)come\s+detto\s+nel\s+colloquio", t):
        return True
    if _RX_PAZIENTE_GIVEN.search(t):
        return True
    return False
