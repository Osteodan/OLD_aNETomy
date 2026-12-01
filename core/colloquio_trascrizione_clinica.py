# -*- coding: utf-8 -*-
"""
Trascrizione colloquio in DB: grezzo → testo solo clinico organizzato (template colloquio).
Non è la SOAP: è la prima organizzazione AI per facilitare Step 2.

S → ANAMNESI (Soggettivo): anamnesi + sintomi riferiti
O → OBIETTIVO: palpazione TART + valutazione funzionale
A → VALUTAZIONE EVOLUTIVA / ASSESSMENT
P → PLAN
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any, Dict, Tuple

from core.soap_prosa_referto import pulisci_prosa_referto

TEMPLATE_TRASCRIZIONE_CLINICA = """ANAMNESI (Soggettivo):
Anamnesi: [storia clinica, comorbidità, farmaci, antecedenti]
Sintomi riferiti: [motivo consulto, sintomi attuali, fattori aggravanti/allevianti]

OBIETTIVO (se eseguito):
Palpazione TART: [reperti palpatori, disfunzioni somatiche, trigger points]
Valutazione funzionale: [ROM, test clinici, limitazioni funzionali osservate]

VALUTAZIONE EVOLUTIVA DELLO STATO CLINICO / ASSESSMENT:
[sintesi clinica, priorità, trend rispetto sedute precedenti se citato]

PLAN:
[pianificazione trattamento: esercizi, esami da prescrivere, monitoraggio]"""

SEZIONI_ORDINE = (
    "SINTESI",
    "ANAMNESI",
    "OBIETTIVO",
    "VALUTAZIONE EVOLUTIVA",
    "PLAN",
)

# Titoli su riga dedicata OPPURE incollati a metà prosa (bug pulito Gemini).
_RE_TITOLO_SEZIONE = re.compile(
    r"(?im)(?:^|[.!?]\s+|:\s*)(?:###\s+)?("
    r"SINTESI(?:\s+CLINICA(?:\s*\([^)]*\))?)?\s*:?"
    r"|ANAMNESI(?:\s*\([^)]*\))?\s*:?"
    r"|OBIETTIVO(?:\s*\([^)]*\))?\s*:?"
    r"|VALUTAZIONE\s+PALPATORIA(?:\s*\([^)]*\))?\s*:?"
    r"|VALUTAZIONE\s+OBIETTIVA(?:\s*\([^)]*\))?\s*:?"
    r"|VALUTAZIONE\s+EVOLUTIVA(?:\s+DELLO\s+STATO\s+CLINICO(?:\s*/\s*ASSESSMENT)?)?\s*:?"
    r"|VALUTAZIONE\s+EVOLUTIVA\s+DELLO\s+STATO\s+CLINICO\s+ASSESSMENT\s*:?"
    r"|PLAN\s*:?"
    r"|Soggettivo\s*[—\-]\s*Anamnesi(?:\s+e\s+sintomi(?:\s+riferiti)?)?"
    r"|Obiettivo\s*[—\-]\s*(?:Esame(?:\s+e\s+reperti)?|Palpatoria(?:\s+e\s+valutazione\s+funzionale)?)"
    r"|Valutazione\s*[—\-]\s*Sintesi\s+clinica"
    r"|Piano\s*:?"
    r")\s*(?=\n|$|[A-ZÀÈÉÌÒÙ(])"
)

_RX_TAGLIA_LEAK_OAP = re.compile(
    r"(?is)\b(?:"
    r"OBIETTIVO(?:\s*\([^)]*\))?\s*:?"
    r"|VALUTAZIONE\s+EVOLUTIVA(?:\s+DELLO\s+STATO\s+CLINICO)?(?:\s*/\s*ASSESSMENT)?\s*:?"
    r"|VALUTAZIONE\s+EVOLUTIVA\s+DELLO\s+STATO\s+CLINICO\s+ASSESSMENT\s*:?"
    r"|VALUTAZIONE\s+PALPATORIA\s*:?"
    r"|VALUTAZIONE\s+OBIETTIVA\s*:?"
    r"|(?<![A-Za-z])ASSESSMENT\s*:?"
    r"|PLAN\s*:"
    r").*$"
)

_PLACEHOLDER = "(Nessun dato clinico esplicito in seduta per questa sezione.)"


def _normalizza_titolo_sezione(raw: str) -> str:
    t = (raw or "").strip().upper()
    if "SINTESI" in t and "CLINICA" in t:
        return "SINTESI"
    if t.startswith("SINTESI"):
        return "SINTESI"
    if "ANAMNESI" in t or "SOGGETTIVO" in t:
        return "ANAMNESI"
    if (
        "OBIETTIVO" in t
        or "PALPATOR" in t
        or ("VALUTAZIONE" in t and "OBIETTIV" in t)
        or ("OBIETTIV" in t and "ESAME" in t)
    ):
        return "OBIETTIVO"
    if "EVOLUTIV" in t or "ASSESSMENT" in t or ("VALUTAZIONE" in t and "SINTESI" in t):
        return "VALUTAZIONE EVOLUTIVA"
    if t.startswith("PLAN") or t == "PIANO":
        return "PLAN"
    return raw.strip()


def split_sezioni_trascrizione(testo: str) -> Dict[str, str]:
    """Spezza ANAMNESI / OBIETTIVO / ASSESSMENT / PLAN (o legacy ### Step 1)."""
    t = (testo or "").replace("\r\n", "\n").strip()
    if not t:
        return {}
    matches = list(_RE_TITOLO_SEZIONE.finditer(t))
    if not matches:
        return {"__body__": t}
    out: Dict[str, str] = {}
    for i, m in enumerate(matches):
        key = _normalizza_titolo_sezione(m.group(1))
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(t)
        body = t[start:end].strip()
        if body:
            out[key] = (out.get(key, "") + "\n" + body).strip() if key in out else body
    return out


def sembra_trascrizione_clinica_organizzata(testo: str) -> bool:
    if not (testo or "").strip():
        return False
    sec = split_sezioni_trascrizione(testo)
    if sec.get("__body__"):
        return False
    keys = {k for k in sec if k != "__body__"}
    return "ANAMNESI" in keys and len(keys) >= 2


def organizzato_simile_a_grezzo(grezzo: str, organizzato: str, *, soglia: float = 0.82) -> bool:
    g = (grezzo or "").strip()
    o = (organizzato or "").strip()
    if not g or not o:
        return False
    if g == o:
        return True
    if len(o) >= 50 and o in g:
        return True
    return SequenceMatcher(None, g.lower(), o.lower()).ratio() >= soglia


def _pulisci_righe(raw: str) -> str:
    lines = []
    for ln in (raw or "").split("\n"):
        ln = pulisci_prosa_referto(ln.strip())
        if ln:
            lines.append(ln)
    return "\n".join(lines) if lines else _PLACEHOLDER


def _normalizza_soggettivo(body: str) -> str:
    raw = (body or "").strip()
    if not raw:
        return f"Anamnesi: {_PLACEHOLDER}\nSintomi riferiti: {_PLACEHOLDER}"
    if re.search(r"(?im)^sintomi\s+riferiti\s*:", raw):
        anam_m = re.search(r"(?is)^anamnesi\s*:\s*(.*?)(?=^\s*sintomi\s+riferiti\s*:|\Z)", raw, re.M)
        sint_m = re.search(r"(?is)sintomi\s+riferiti\s*:\s*(.*)$", raw)
        anam = _pulisci_righe(anam_m.group(1) if anam_m else "")
        sint = _pulisci_righe(sint_m.group(1) if sint_m else "")
    elif re.match(r"(?i)^paziente\s+riferisce", raw):
        anam = _PLACEHOLDER
        sint = _pulisci_righe(re.sub(r"(?i)^paziente\s+riferisce\s*", "", raw, count=1).strip())
    else:
        anam = _pulisci_righe(raw)
        sint = _PLACEHOLDER
    return f"Anamnesi: {anam}\nSintomi riferiti: {sint}"


def taglia_leak_oap_da_prosa_s(testo: str) -> str:
    """Taglia qualsiasi coda O/A/P incollata nella prosa dei sintomi."""
    s = str(testo or "").strip()
    if not s:
        return ""
    s = _RX_TAGLIA_LEAK_OAP.sub("", s).strip()
    s = re.sub(r"\s{2,}", " ", s).strip(" .;")
    return s.strip()


def estrai_sintomi_riferiti_da_trascrizione_organizzata(testo: str) -> str:
    """
    Solo il paragrafo «Sintomi riferiti» dalla trascrizione Step 1 (ANAMNESI).
    Esclude Obiettivo, Assessment e Plan presenti nello stesso documento.
    """
    t = (testo or "").replace("\r\n", "\n").strip()
    if not t:
        return ""
    sec = split_sezioni_trascrizione(t)
    corpus = (sec.get("ANAMNESI") or "").strip()
    if not corpus:
        corpus = t
    m = re.search(r"(?is)sintomi\s+riferiti\s*:\s*(.*)$", corpus)
    if not m:
        return ""
    raw = taglia_leak_oap_da_prosa_s(m.group(1).strip())
    out = pulisci_prosa_referto(raw)
    return taglia_leak_oap_da_prosa_s(out).strip()


# --- Ripartizione OBIETTIVO: Palpazione TART (reperti palpatori) vs Valutazione
# funzionale (ROM / test / movimento). Regola generale, indipendente dal colloquio:
# un reperto puramente palpatorio finito sotto «funzionale» viene riportato sotto
# TART (e viceversa), così entrambe le sotto-sezioni restano coerenti e non si
# perde il dato palpatorio lasciando «Palpazione TART» vuota.
_RX_O_PALPATORIO = re.compile(
    r"(?i)\b("
    r"palpazion\w*|palpator\w*|dolent\w*|dolorabil\w*|dolenz\w*|"
    r"tension\w*|tes[oaei]\b|contrattur\w*|iperton\w*|ton[oi]\s+muscolar\w*|"
    r"trigger|tender\w*|tessut\w*|miofascial\w*|fascial\w*|"
    r"scalen\w*|sub-?occipital\w*|paravertebr\w*|trapezi\w*|"
    r"sternocleidomastoid\w*|massetere\w*|pterigoid\w*|"
    r"tumefazion\w*|gonfior\w*|edem\w*|calore|nodul\w*|cordon\w*|bandellett\w*|"
    r"asimmetri\w*"
    r")\b"
)
_RX_O_FUNZIONALE = re.compile(
    r"(?i)\b("
    r"mobilit\w*|r\.?o\.?m\.?|range|escursion\w*|"
    r"moviment\w*|flession\w*|estension\w*|rotazion\w*|inclinazion\w*|"
    r"abduzion\w*|adduzion\w*|circonduzion\w*|"
    r"test|manovr\w*|las[eè]gue|spurling|stabilit\w*|instabilit\w*|"
    r"articolar\w*|forza|deficit|andatur\w*|deambulazion\w*"
    r")\b"
)


def _o_is_placeholder(s: str) -> bool:
    return (not (s or "").strip()) or (s.strip() == _PLACEHOLDER)


def _o_split_clausole(text: str) -> list[str]:
    """Atomizza un blocco O in clausole (per riga e per «;»), togliendo i bullet."""
    out: list[str] = []
    for line in (text or "").split("\n"):
        line = re.sub(r"^[-*•]\s*", "", line.strip()).strip()
        if not line:
            continue
        for cl in re.split(r"\s*;\s*", line):
            cl = cl.strip()
            if cl:
                out.append(cl)
    return out


def _o_bullets(clausole: list[str]) -> str:
    righe: list[str] = []
    for cl in clausole:
        cl = cl.strip().rstrip(";")
        if not cl:
            continue
        if not re.search(r"[.!?:]$", cl):
            cl += "."
        righe.append(f"- {cl}")
    return "\n".join(righe)


def _riparti_palp_func(palp: str, func: str) -> Tuple[str, str]:
    """Sposta clausole puramente palpatorie sotto TART e puramente funzionali sotto
    Valutazione funzionale. Le clausole miste (palpatorio + funzionale) restano dove
    sono. Riformatta solo se almeno una clausola cambia sezione."""
    palp_cl = [] if _o_is_placeholder(palp) else _o_split_clausole(palp)
    func_cl = [] if _o_is_placeholder(func) else _o_split_clausole(func)
    if not palp_cl and not func_cl:
        return palp, func

    new_palp: list[str] = []
    new_func: list[str] = []
    _visti: set[str] = set()

    def _push(bucket: list[str], cl: str) -> None:
        # Dedup cross-sezione: lo stesso reperto può arrivare sia da osservazioni_esame
        # sia da limitazioni_funzionali (confluenza nota d'esame) → una sola occorrenza.
        k = re.sub(r"\s+", " ", cl).strip().lower().rstrip(".")
        if k and k in _visti:
            return
        if k:
            _visti.add(k)
        bucket.append(cl)

    for cl in palp_cl:
        is_p = bool(_RX_O_PALPATORIO.search(cl))
        is_f = bool(_RX_O_FUNZIONALE.search(cl))
        _push(new_func if (is_f and not is_p) else new_palp, cl)
    for cl in func_cl:
        is_p = bool(_RX_O_PALPATORIO.search(cl))
        is_f = bool(_RX_O_FUNZIONALE.search(cl))
        _push(new_palp if (is_p and not is_f) else new_func, cl)

    if new_palp == palp_cl and new_func == func_cl:
        return palp, func

    palp_out = _o_bullets(new_palp) if new_palp else _PLACEHOLDER
    func_out = _o_bullets(new_func) if new_func else _PLACEHOLDER
    return palp_out, func_out


def _normalizza_obiettivo(body: str) -> str:
    raw = (body or "").strip()
    if not raw:
        return f"Palpazione TART: {_PLACEHOLDER}\nValutazione funzionale: {_PLACEHOLDER}"
    if re.search(r"(?im)^valutazione\s+funzionale\s*:", raw):
        palp_m = re.search(
            r"(?is)^(?:palpazione\s+tart\s*:\s*)?(.*?)(?=^\s*valutazione\s+funzionale\s*:|\Z)",
            raw,
            re.M,
        )
        func_m = re.search(r"(?is)valutazione\s+funzionale\s*:\s*(.*)$", raw)
        palp = _pulisci_righe(palp_m.group(1) if palp_m else "")
        func = _pulisci_righe(func_m.group(1) if func_m else "")
    elif re.match(r"(?i)^palpazione\s+tart", raw):
        palp = _pulisci_righe(re.sub(r"(?i)^palpazione\s+tart\s*:\s*", "", raw, count=1).strip())
        func = _PLACEHOLDER
    else:
        palp = _pulisci_righe(raw)
        func = _PLACEHOLDER
    palp, func = _riparti_palp_func(palp, func)
    return f"Palpazione TART: {palp}\nValutazione funzionale: {func}"


def normalizza_trascrizione_clinica(testo: str) -> str:
    """Pulizia prosa + normalizza titoli al template standard."""
    if not (testo or "").strip():
        return ""
    sec = split_sezioni_trascrizione(testo)
    if sec.get("__body__") and not sembra_trascrizione_clinica_organizzata(testo):
        return ""

    sog = _normalizza_soggettivo(sec.get("ANAMNESI") or "")
    obj = _normalizza_obiettivo(sec.get("OBIETTIVO") or "")
    ass = _pulisci_righe(sec.get("VALUTAZIONE EVOLUTIVA") or "")
    plan = _pulisci_righe(sec.get("PLAN") or "")

    testo_out = (
        f"ANAMNESI (Soggettivo):\n{sog}\n\n"
        f"OBIETTIVO (se eseguito):\n{obj}\n\n"
        f"VALUTAZIONE EVOLUTIVA DELLO STATO CLINICO / ASSESSMENT:\n{ass}\n\n"
        f"PLAN:\n{plan}"
    ).strip()

    # Bonifica ortografica finale: vale per ogni percorso di trascrizione (incluso il
    # PLAN ricostruito dalla SOAP, che altrimenti salterebbe la normalizzazione apostrofi).
    try:
        from core.clinical_text_orthography import normalize_clinical_italian_orthography

        testo_out = normalize_clinical_italian_orthography(testo_out)
    except Exception:
        pass
    return testo_out


def trascrizione_organizzata_valida(grezzo: str, organizzato: str) -> Tuple[bool, str]:
    o = normalizza_trascrizione_clinica(organizzato)
    if not o:
        return False, "Trascrizione clinica non ancora generata (eseguire analisi AI — Step 1)."
    if organizzato_simile_a_grezzo(grezzo, o):
        return (
            False,
            "Il testo è ancora uguale al colloquio grezzo. "
            "Serve l'organizzazione AI (solo elementi clinici, sezioni ANAMNESI / OBIETTIVO / ASSESSMENT / PLAN).",
        )
    if not sembra_trascrizione_clinica_organizzata(o):
        return (
            False,
            "Testo non organizzato: attese sezioni ANAMNESI (Soggettivo), OBIETTIVO, "
            "VALUTAZIONE EVOLUTIVA / ASSESSMENT e PLAN.",
        )
    return True, ""


def ricostruisci_trascrizione_da_soap(soap: Dict[str, Any]) -> str:
    """Fallback: compone template colloquio dalla SOAP già generata (se Step 1 non ha salvato)."""
    if not isinstance(soap, dict):
        return ""
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    ass = soap.get("assessment") if isinstance(soap.get("assessment"), dict) else {}
    plan = soap.get("plan") if isinstance(soap.get("plan"), dict) else {}

    def _txt(v: Any) -> str:
        if isinstance(v, str):
            return v.strip()
        if isinstance(v, list):
            return "\n".join(str(x).strip() for x in v if str(x).strip())
        return ""

    storia = _txt(sub.get("storia_clinica"))
    sintomi = _txt(sub.get("descrizione_sintomi"))
    anamnesi = "\n\n".join(x for x in (storia, _txt(sub.get("medicazioni_attuali"))) if x).strip()
    # `osservazioni_esame` è il contenitore in cui la compilazione Step 1 versa i
    # reperti palpatori (vedi compila_soap_da_narrativa_step1): senza recuperarlo qui
    # la Palpazione TART resterebbe vuota anche con reperti presenti.
    palp = "\n".join(
        p for p in (_txt(obj.get("osservazioni_esame")), _txt(obj.get("segni_clinici"))) if p
    )
    func = _txt(obj.get("limitazioni_funzionali"))
    ass_lines: list[str] = []
    for k in ("osservazioni_generiche", "ipotesi_diagnostiche", "problemi_clinici"):
        v = ass.get(k)
        if isinstance(v, list):
            ass_lines.extend(str(x).strip() for x in v if str(x).strip())
        elif isinstance(v, str) and v.strip():
            ass_lines.append(v.strip())
    assessment = "\n".join(ass_lines).strip()
    plan_lines: list[str] = []
    for k in ("raccomandazioni_immediate", "esami_consigliati", "terapie_prescritte", "monitoraggio"):
        v = plan.get(k)
        if isinstance(v, list):
            plan_lines.extend(str(x).strip() for x in v if str(x).strip())
        elif isinstance(v, str) and v.strip() and v.strip().lower() not in ("da definire con il terapista",):
            plan_lines.append(v.strip())
    plan_txt = "\n".join(plan_lines).strip()

    raw = (
        f"ANAMNESI (Soggettivo):\nAnamnesi: {anamnesi or _PLACEHOLDER}\n"
        f"Sintomi riferiti: {sintomi or _PLACEHOLDER}\n\n"
        f"OBIETTIVO (se eseguito):\nPalpazione TART: {palp or _PLACEHOLDER}\n"
        f"Valutazione funzionale: {func or _PLACEHOLDER}\n\n"
        f"VALUTAZIONE EVOLUTIVA DELLO STATO CLINICO / ASSESSMENT:\n{assessment or _PLACEHOLDER}\n\n"
        f"PLAN:\n{plan_txt or _PLACEHOLDER}"
    )
    return normalizza_trascrizione_clinica(raw) or raw.strip()
