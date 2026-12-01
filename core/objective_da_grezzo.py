# -*- coding: utf-8 -*-
"""
Estrazione evidence-gated dell'Obiettivo (O) dal grezzo — rete di sicurezza.

Solo reperti d'esame / osservazioni del terapista attestate nel transcript.
Corpus-general (pattern ASR parlato), niente stringhe paziente-specifiche.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

# (regex, etichetta_fallback, famiglia) — preferisci snippet grezzo se lungo abbastanza
_RX_O_GREZZO: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(
            r"(?i).{0,40}\b(?:rom|range\s+di\s+moviment|mobilit[aà])\b.{0,80}"
            r"(?:cervical|capo|collo|limit|rigid|liber)"
        ),
        "Cervicale: reperto di mobilità all'esame",
        "rom_cervicale",
    ),
    (
        re.compile(
            r"(?i)\barticolazion\w*\s+(?:di\s+)?cervical\w*.{0,40}"
            r"(?:liber|limit|rigid|buon)"
        ),
        "Cervicale: articolazioni cervicali valutate all'esame",
        "rom_cervicale",
    ),
    (
        re.compile(
            r"(?i)\brotazion\w*\s+(?:dell[e']\s*)?(?:anche|anca|capo|collo|testa)\b"
            r".{0,50}(?:buon|liber|limit|facil|difficil|dolor)"
        ),
        "Mobilità/rotazione valutata all'esame",
        "rom_rotazione",
    ),
    (
        re.compile(
            r"(?i).{0,30}\b(?:rigidit[aà]|iperton|contrattur)\b.{0,60}"
            r"(?:fascia\s+cervical|scaleni|cervical|sacrale|anca|collo|lomb)"
        ),
        "Ipertono/rigidità miofasciale rilevata all'esame",
        "ipertono",
    ),
    (
        re.compile(
            r"(?i)\b(?:lombare|l\s*[3-5]|attratto\s+lombare)\b.{0,60}"
            r"(?:rigid|tes[oa]|limit|bloc|fa\s+male|dolor)"
        ),
        "Lombare: rigidità/reperto rilevato in seduta",
        "lombare",
    ),
    (
        re.compile(
            r"(?i).{0,40}\b(?:palpazion|tenderness|tart|quando\s+tocco)\b.{0,80}"
        ),
        "Reperto palpatorio rilevato in seduta",
        "palpazione",
    ),
    (
        re.compile(
            r"(?i)\b(?:questa\s+parte\s+qua\s+ti\s+fa\s+male|"
            r"qui\s+come\s+va\??|ti\s+fa\s+male\s+di\s+(?:destr|sinistr))\b"
        ),
        "Dolorabilità locale evocata alla palpazione/test in seduta",
        "palpazione",
    ),
    (
        re.compile(
            r"(?i)\b(?:resisti\s+(?:alla\s+)?(?:mia\s+)?pression|"
            r"solleva\s+(?:il\s+)?braccio|mano\s+sulla\s+spalla)\b.{0,100}"
            r"(?:fastid|dolor|male|percepi|granc|sopport)?"
        ),
        "Spalla: test isometrico/resistenza e mobilità valutati in seduta",
        "spalla_test",
    ),
    (
        re.compile(
            r"(?i)\b(?:spalla|scapola)\b.{0,60}"
            r"(?:quando\s+tocco|tocco|palp|percepi\s+fastid|mi\s+fa\s+male\s+di\s+destr)"
        ),
        "Spalla/scapola: reperto alla palpazione in seduta",
        "spalla_palp",
    ),
    (
        re.compile(
            r"(?i)\b(?:braccio\s+ti\s+va\s+male|questo\s+braccio\s+ti\s+va\s+male|"
            r"asimmetr\w*\s+(?:di\s+)?(?:spalla|braccio)|"
            r"conflitto\s+acromial\w*)\b"
        ),
        "Spalla/braccio: asimmetria o conflitto rilevato ai test in seduta",
        "spalla_osserv",
    ),
    (
        re.compile(
            r"(?i)\b(?:apri\s+la\s+bocca|atm|articolazione\s+temporo)\b.{0,120}"
            r"(?:dolor|limit|tirat|brucia|massim|tutta|mandib)"
        ),
        "ATM/mandibola: apertura/mobilità valutata in seduta",
        "atm",
    ),
    (
        re.compile(
            r"(?i)\b(?:tendine\s+d['\u2019]?achille|achille)\b.{0,60}"
            r"(?:rigid|tes[oa]|tension|infiamm)"
        ),
        "Tendine d'Achille: tensione/rigidità rilevata in seduta",
        "achille",
    ),
    (
        re.compile(
            r"(?i)\b(?:alluce|primo\s+dito|mtp|falange)\b.{0,100}"
            r"(?:male|dolor|infiamm|decompress|pression|premere)"
        ),
        "Alluce/primo raggio: reperto/test in seduta",
        "alluce",
    ),
    (
        re.compile(
            r"(?i)\bginocch\w*.{0,80}"
            r"(?:spinger|distender|piega|estension|flession|test)"
        ),
        "Ginocchio: test/movimento richiesto in seduta",
        "ginocchio",
    ),
    (
        re.compile(
            r"(?i)\btrigger(?:\s*point)?\b.{0,80}"
            r"(?:ginocch|iliac|iaca|lomb|cervic|glute|trapez)"
        ),
        "Trigger point rilevati all'esame in seduta",
        "trigger",
    ),
    (
        re.compile(
            r"(?i)\b(?:cranio|occipit|sutur)\w*.{0,100}"
            r"(?:tes[oa]|teso|iperton|normalizz)"
        ),
        "Reperto craniale (tensione/asimmetria) rilevato e trattato in seduta",
        "craniale",
    ),
    (
        re.compile(
            r"(?i)\b(?:lato|parte)\s+(?:destro|sinistro|destra|sinistra)\s+"
            r"(?:molto\s+)?tes[oa].{0,60}normalizz"
        ),
        "Ipertono laterale rilevato e normalizzato in seduta",
        "ipertono_lat",
    ),
    (
        re.compile(
            r"(?i)\b(?:romberg|piedi\s+uniti|chiudi\s+(?:gli\s+)?occhi|"
            r"stazione\s+(?:eretta|monopodal)|equilibrio\s+(?:in\s+)?stazione|"
            r"cammina\s+(?:sul\s+)?(?:tacco|punta)s?)\b"
        ),
        "Equilibrio/stazione (test neurologico funzionale) valutato in seduta",
        "neuro_equilibrio",
    ),
    (
        re.compile(
            r"(?i)\b(?:jobe|neer|hawkins|yergason|sped\w*|empty\s+can|"
            r"las[eè]gue|slump|spurling|adson|hoffmann|babinski)\b"
        ),
        "Test ortopedico/neurologico nominato eseguito in seduta",
        "test_nominato",
    ),
    (
        re.compile(
            r"(?i)\b(?:mettiti\s+(?:di\s+)?distesa|pancia\s+(?:in\s+)?(?:alto|sotto))\b"
            r".{0,100}(?:testa|cervical|spalla|lomb|mal|dolor|fastid|braccio)"
        ),
        "Valutazione sul lettino con reperti in seduta",
        "lettino",
    ),
    (
        re.compile(
            r"(?i)\b(?:postura|assetto\s+posturale|ispezion\w*)\b.{0,60}"
            r"(?:osserv|valut|alter|asimmetr|in\s+seduta|global)"
        ),
        "Postura/ispezione valutata in seduta",
        "postura",
    ),
)

# Famiglie il cui snippet ASR è quasi sempre dialogo → preferisci etichetta
_FORCE_LABEL_FAMS = frozenset(
    {"palpazione", "lettino", "spalla_osserv", "atm", "neuro_equilibrio"}
)

_RX_O_PLACEHOLDER = re.compile(
    r"(?i)(?:nessun\s+dato\s+clinico\s+esplicito|"
    # «Non sono state documentate specifiche limitazioni di mobilità…»
    # (contiene limitazion/mobilit → altrimenti falso positivo su exam-signal)
    r"non\s+(?:sono\s+state\s+)?documentat[aeoi].{0,48}"
    r"(?:repert|(?:specifiche?\s+)?limitazion|risultat\w*\s+di\s+test|"
    r"in\s+questa\s+sezione)|"
    r"non\s+documentat[aeoi]\s+reperti\s+oggettivi|"
    r"reperti\s+oggettivi\s+(?:di\s+)?(?:segni|limitazioni)|"
    r"reperto\s+clinico\s*:?\s*$|"
    r"non\s+specificat)"
)
_RX_O_EXAM_SIGNAL = re.compile(
    r"(?i)\b(?:palpaz|tart\b|rom\b|mobilit|rotaz|resisti|pression|"
    r"iperton|contrattur|trigger|reperto|ammorbid|rigidit|"
    r"tes[oa]\b|scaleni|romberg|equilibrio|stazione|"
    r"limitazion\w*|test\s+(?:isometric|ortoped|funzion)|"
    r"solleva\s+(?:il\s+)?braccio|apri\s+la\s+bocca|"
    r"atm|lettino|dolorabilit|asimmetr|conflitto\s+acrom|"
    r"jobe|neer|hawkins|las[eè]gue|spurling)\b"
)

# Soglie: grezzo «ricco» di esame vs O stub → thin → enrich/merge (non gate skip-lean)
# 1 riga che copre 2 famiglie nella stessa frase ASR è tipica; stub vero = 1 su ≥3–5 famiglie
_O_MIN_REPERTI_RICCO = 3
_O_MIN_FAMIGLIE_RICCO = 5
_O_MIN_REPERTI_MEDIO = 2
_O_MIN_FAMIGLIE_MEDIO = 3
_O_MIN_REPERTI_BASE = 1


def _norm_key(s: str) -> str:
    t = re.sub(r"[^\w\sàèéìòù']", " ", str(s or "").lower())
    return re.sub(r"\s+", " ", t).strip()[:140]


def _snippet_frase(transcript: str, match: re.Match) -> str:
    t = str(transcript or "")
    if not t or not match:
        return ""
    start, end = match.start(), match.end()
    left = t.rfind("\n", 0, start)
    if left < 0:
        left = max(0, t.rfind(". ", 0, start))
        if left > 0:
            left += 2
        else:
            left = max(0, start - 50)
    else:
        left += 1
    rights = [t.find(x, end) for x in (". ", ".\n", "\n", ";", "?")]
    rights = [i for i in rights if i >= 0]
    right = min(rights) + 1 if rights else min(len(t), end + 110)
    snip = re.sub(r"\s+", " ", t[left:right].strip(" .;,-"))
    # Togli tag attore ASR
    snip = re.sub(r"(?i)\[\s*(?:paziente|terapista|operatore)\s*\]", " ", snip)
    snip = re.sub(r"\s+", " ", snip).strip(" .;,-")
    return snip[:420] if len(snip) >= 16 else ""


def _pulisci_reperto(line: str) -> str:
    s = re.sub(r"\s+", " ", str(line or "")).strip(" ;,.")
    if not s or len(s) < 12:
        return ""
    # Rumore ASR / dialogo: meglio etichetta clinica
    if s.count("?") >= 2:
        return ""
    if re.search(
        r"(?i)\b(?:ndi\b|buttami|fai\s+conto|come\s+va\??|dimmi|"
        r"allora\??|capito|devo\s+dire\s+la\s+verit|"
        r"secondo\s+me|passo\s+le\s+immagini|noi\s+ci\s+eravamo|"
        r"parliamo\s+di|vuoi\s+questa|diciamo)\b",
        s,
    ):
        return ""
    if len(s) > 220 and s.count(",") >= 6:
        return ""
    try:
        from core.motivo_consulto_estrazione import riga_senza_valore_clinico

        if riga_senza_valore_clinico(s):
            return ""
    except Exception:
        pass
    try:
        from core.osservazioni_esame_referto import riga_e_dialogo_asr_esame

        if riga_e_dialogo_asr_esame(s):
            return ""
    except Exception:
        pass
    # Deve restare un segnale clinico/esame
    if not re.search(
        r"(?i)\b(?:dolor|fastid|rigid|tes[oa]|tension|liber|limit|mobil|"
        r"rotaz|palp|tocco|press|achille|alluce|cervical|lomb|spalla|"
        r"scapola|ginocch|trigger|iperton|contrattur|infiamm|decompress|"
        r"falange|mtp|anche|anca|scaleni|rom\b|atm|bocca|mandib|braccio|"
        r"equilibrio|romberg|lettino|asimmetr|acrom|test\b|valutaz)\w*\b",
        s,
    ):
        return ""
    if not s[0].isupper():
        s = s[0].upper() + s[1:]
    if not s.endswith((".", "!", "?")):
        s += "."
    return s


def _o_near_dup(a: str, b: str) -> bool:
    """True se due reperti O sono parafrasi / near-duplicate."""
    ka, kb = _norm_key(a), _norm_key(b)
    if not ka or not kb:
        return False
    if ka == kb or ka in kb or kb in ka:
        return True
    try:
        from core.soap_output_polish import _nucleo_o_funzionale

        na, nb = _nucleo_o_funzionale(a), _nucleo_o_funzionale(b)
        if na and nb and len(na) >= 14 and len(nb) >= 14:
            if na == nb or na in nb or nb in na:
                return True
            ta = set(w for w in na.split() if len(w) > 3)
            tb = set(w for w in nb.split() if len(w) > 3)
            if ta and tb:
                ov = len(ta & tb) / max(len(ta | tb), 1)
                thr = 0.55 if ("apertura" in ta or "apertura" in tb) else 0.62
                if ov >= thr:
                    return True
        from core.osservazioni_esame_referto import _frase_simile_gia_presente, _fingerprint_clinico

        if _frase_simile_gia_presente(a, {_fingerprint_clinico(b), b}):
            return True
    except Exception:
        pass
    return False


def conta_famiglie_esame_grezzo(grezzo: str) -> Set[str]:
    """Famiglie d'esame attestati nel grezzo (corpus-general, evidence-gated)."""
    g = str(grezzo or "")
    if len(g) < 40:
        return set()
    found: Set[str] = set()
    for rx, _label, fam in _RX_O_GREZZO:
        if fam and rx.search(g):
            found.add(fam)
    return found


def elenco_reperti_o_qualificati(val: Any) -> List[str]:
    """Righe O non-placeholder con segnale d'esame."""
    texts: List[str] = []
    if isinstance(val, list):
        texts = [str(x).strip() for x in val if str(x).strip()]
    elif isinstance(val, str) and val.strip():
        texts = [val.strip()]
    out: List[str] = []
    seen: Set[str] = set()
    for s in texts:
        if _RX_O_PLACEHOLDER.search(s):
            continue
        if not _RX_O_EXAM_SIGNAL.search(s):
            # Accetta etichette cliniche distretto: esito anche senza keyword «ROM»
            if not re.search(
                r"(?i)\b(?:cervicale|lombare|spalla|atm|ginocchio|achille|"
                r"alluce|craniale|trigger|palpator|isometric|resistenza|"
                r"equilibrio|postura|lettino)\b",
                s,
            ):
                continue
        k = _norm_key(s)
        if not k or k in seen:
            continue
        if any(_o_near_dup(s, y) for y in out):
            continue
        seen.add(k)
        out.append(s)
    return out


def conta_reperti_o_in_objective(obj: Any) -> int:
    if not isinstance(obj, dict):
        return 0
    n = 0
    for key in ("osservazioni_esame", "segni_clinici", "limitazioni_funzionali"):
        n += len(elenco_reperti_o_qualificati(obj.get(key)))
    return n


def objective_thin_vs_grezzo(obj: Any, grezzo: str = "") -> bool:
    """
    True se O è vuota/stub rispetto alle famiglie d'esame attestate nel grezzo.

    Usato per: enrich/merge O (``arricchisci_objective_da_grezzo``), sync rete
    di sicurezza. Non è un hard-fail / blocco skip-lean.
    """
    g = str(grezzo or "")
    fams = conta_famiglie_esame_grezzo(g)
    n_o = conta_reperti_o_in_objective(obj)
    if not fams:
        return n_o == 0 and _objective_clinicamente_vuoto(obj)
    if len(fams) >= _O_MIN_FAMIGLIE_RICCO:
        return n_o < _O_MIN_REPERTI_RICCO
    if len(fams) >= _O_MIN_FAMIGLIE_MEDIO:
        return n_o < _O_MIN_REPERTI_MEDIO
    return n_o < _O_MIN_REPERTI_BASE


def estratto_o_thin_vs_grezzo(estr: Any, grezzo: str = "") -> bool:
    """Thinness sullo slot Step1 ``reperti_obiettivi_terapista``."""
    reps = []
    if isinstance(estr, dict):
        reps = elenco_reperti_o_qualificati(estr.get("reperti_obiettivi_terapista"))
    fake_obj = {"osservazioni_esame": reps}
    return objective_thin_vs_grezzo(fake_obj, grezzo)


def estrai_reperti_da_grezzo(grezzo: str, *, max_items: int = 16) -> List[str]:
    """Lista reperti O evidence-gated dal grezzo (deterministico)."""
    g = str(grezzo or "").strip()
    if len(g) < 80:
        return []
    out: List[str] = []
    seen: Set[str] = set()
    for rx, label, fam in _RX_O_GREZZO:
        m = rx.search(g)
        if not m:
            continue
        if fam:
            fam_key = f"fam:{fam}"
            if fam_key in seen:
                continue
        snip = _snippet_frase(g, m)
        # Snippet lunghi ASR / famiglie dialogiche → etichetta clinica
        if fam in _FORCE_LABEL_FAMS or (snip and len(snip) > 140):
            cleaned = _pulisci_reperto(label)
        else:
            cleaned = _pulisci_reperto(snip) if snip else ""
            if not cleaned:
                cleaned = _pulisci_reperto(label)
        if not cleaned:
            continue
        k = _norm_key(cleaned)
        if k in seen:
            # Stessa frase ASR con più famiglie → etichetta dedicata
            cleaned = _pulisci_reperto(label)
            k = _norm_key(cleaned) if cleaned else ""
            if not cleaned or k in seen:
                continue
        if fam:
            seen.add(f"fam:{fam}")
        seen.add(k)
        out.append(cleaned)
        if len(out) >= max_items:
            break
    return out


def _campo_o_ha_reperti(val: Any) -> bool:
    """True se il campo O ha reperti d'esame reali (non placeholder / narrativa S)."""
    return bool(elenco_reperti_o_qualificati(val))


def _objective_clinicamente_vuoto(obj: Any) -> bool:
    if not isinstance(obj, dict):
        return True
    for key in ("osservazioni_esame", "segni_clinici", "limitazioni_funzionali"):
        if _campo_o_ha_reperti(obj.get(key)):
            return False
    return True


def _merge_osservazioni(cur: Any, nuovi: List[str]) -> List[str]:
    base: List[str] = []
    if isinstance(cur, list):
        base = [str(x).strip() for x in cur if str(x).strip()]
    elif isinstance(cur, str) and cur.strip():
        base = [cur.strip()]
    # Togli placeholder dal base prima del merge
    base = [x for x in base if not _RX_O_PLACEHOLDER.search(x)]
    # Collapse near-dup già presenti (evita stub ripetuti in limitazioni/OE)
    collapsed: List[str] = []
    for x in base:
        if any(_o_near_dup(x, y) for y in collapsed):
            continue
        collapsed.append(x)
    base = collapsed
    seen = {_norm_key(x) for x in base}
    out = list(base)
    for n in nuovi or []:
        t = _pulisci_reperto(n)
        if not t:
            continue
        k = _norm_key(t)
        if k in seen:
            continue
        if any(_o_near_dup(t, y) for y in out):
            continue
        seen.add(k)
        out.append(t)
    return out[:16]


def arricchisci_objective_da_grezzo(
    objective: Optional[Dict[str, Any]],
    *,
    grezzo: str = "",
    merge: bool = True,
    solo_se_vuoto: bool = True,
) -> Dict[str, Any]:
    """
    Integra reperti O dal grezzo (in-place sul dict restituito).

    Default: riempie se O è clinicamente vuota **o thin** rispetto alle
    famiglie d'esame attestate nel grezzo (rete di sicurezza evolutiva).
    """
    obj = objective if isinstance(objective, dict) else {}
    g = str(grezzo or "").strip()
    if len(g) < 80:
        return obj
    # Vuoto clinico O thin vs famiglie d'esame grezzo → merge (non lasciare stub)
    if solo_se_vuoto and not objective_thin_vs_grezzo(obj, g):
        return obj

    reperti = estrai_reperti_da_grezzo(g)
    if not reperti:
        return obj

    cur = obj.get("osservazioni_esame")
    if merge and cur not in (None, "", []):
        obj["osservazioni_esame"] = _merge_osservazioni(cur, reperti)
    else:
        obj["osservazioni_esame"] = list(reperti)

    # Segni clinici: sintesi breve se ancora vuota / placeholder
    segni = obj.get("segni_clinici")
    segni_list = elenco_reperti_o_qualificati(segni)
    if not segni_list and reperti:
        sintesi = " ".join(reperti[:3])
        if len(sintesi) > 420:
            try:
                from core.clinical_text_truncation import tronca_a_parola
                from core.soap_output_polish import ripara_parentesi_aperte_o

                sintesi = ripara_parentesi_aperte_o(
                    tronca_a_parola(sintesi, 417, ellipsis=True)
                ) or tronca_a_parola(sintesi, 417, ellipsis=True)
            except Exception:
                sintesi = sintesi[:417].rsplit(" ", 1)[0].rstrip(" -–—:;,.") + "…"
                if sintesi.count("(") > sintesi.count(")"):
                    sintesi = sintesi[: sintesi.rfind("(")].rstrip(" ,;:-")
        obj["segni_clinici"] = sintesi

    obj["_objective_arricchito_grezzo"] = True
    return obj
