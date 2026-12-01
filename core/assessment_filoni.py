# -*- coding: utf-8 -*-
"""
PROVA — Sezione A come filoni interpretativi ancorati ai codici.

Principio: A non duplica i codici, li ORGANIZZA e li interpreta, ma ogni filone
porta SEMPRE il riferimento ai codici (concretezza dello stato del paziente).

Ruoli di un problema in A:
  - "focus"               → motivo/episodio della seduta (Priorità 1)
  - "secondario"          → filone associato, non il focus
  - "modulatore_contesto" → comorbidità cronica ATTIVA o terapia in corso:
                            non è il focus osteopatico, ma modula prognosi/cautele.

Ancoraggio codici (robusto):
  Non ci si fida del solo ``problema_n`` (sui dati reali risulta talvolta
  mescolato: es. «blocco sacro-lombare» → «Pain in foot»). Si aggancia il codice
  al problema per **coerenza semantica** (lessico bilingue IT/EN di regioni,
  funzioni e sintomi), usando ``problema_n`` solo come spareggio. I codici che non
  hanno un filone coerente restano "orfani" (mostrati a parte, da rivedere).

Interruttore della prova: ``ABILITA_FILONI_A`` (False = ripristino immediato).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

# ─────────────────────────────────────────────────────────────────────────────
# Interruttore prova filoni A (default attivo con ``ANETOMY_SOAP_REGOLE_EVOLUTIVE=1``).
# Disattiva: ``ANETOMY_SOAP_REGOLE_EVOLUTIVE=0``.
def filoni_a_abilitati() -> bool:
    try:
        from core.soap_regole_evolutive import soap_regole_evolutive_abilitate

        return soap_regole_evolutive_abilitate()
    except Exception:
        return False


# Compatibilità import diretto (True = sezione A a filoni se flag attivo).
ABILITA_FILONI_A = True
# ─────────────────────────────────────────────────────────────────────────────

# Comorbidità croniche ATTIVE (di contesto, non focus osteopatico)
_RX_COMORBIDITA_CRONICA = re.compile(
    r"(?i)\b("
    r"diabet\w*|iperten\w*|ipertes\w*|"
    r"ipercolesterol\w*|dislipidem\w*|"
    r"ipotiroid\w*|ipertiroid\w*|tiroidit\w*|"
    r"artrite\s+reumatoide|artrite\s+psoriasica|"
    r"osteoporos\w*|osteopen\w*|"
    r"bpco|"
    r"aritmi\w*|fibrillazione\s+atriale|scompenso\s+cardiaco|"
    r"insufficienza\s+(?:renale|cardiaca|epatica|respiratoria)|"
    r"epatopat\w*|cirrosi|nefropat\w*|"
    r"parkinson\w*|sclerosi\s+multipla"
    r")\b"
)

# Terapie/farmaci cronici (non sono "problemi", sono contesto)
_RX_TERAPIA = re.compile(
    r"(?i)\b("
    r"terapia\s+\w+|in\s+terapia|in\s+trattamento(?:\s+con)?|"
    r"anticoagulant\w*|antiaggregant\w*|statin\w*|insulin\w*|"
    r"cortison\w*|cortico\w*|betabloccant\w*|ace[\s-]?inibitor\w*"
    r")\b"
)

# Lessico clinico/anatomico bilingue: (concetto_canonico, tipo, regex).
# tipo: "region" (peso 2), "azione"/"sintomo" (peso 1).
_CONCETTI: Tuple[Tuple[str, str, "re.Pattern[str]"], ...] = (
    ("collo", "region", re.compile(r"(?i)coll[oi]|cervic\w*|\bneck\b|whiplash|colpo di frusta")),
    ("rachide", "region", re.compile(r"(?i)lombar\w*|lombo|\blumbar\b|low\s+back|sacr\w*|\btrunk\b|tronco|schien\w*|dorsal\w*|toracic\w*|rachide|colonna")),
    ("lombalgia", "region", re.compile(r"(?i)lombalgia|lombo-?sacralg\w*|lombosacralg\w*")),
    ("cervicalgia", "region", re.compile(r"(?i)cervicalgia|cervic\w*algia")),
    ("piede", "region", re.compile(r"(?i)pied[ei]|\bfoot\b|\btoe\b|alluc\w*|metatars\w*|calcagn\w*|dito del piede|primo dito")),
    ("ginocchio", "region", re.compile(r"(?i)ginocch\w*|\bknee\b")),
    ("anca", "region", re.compile(r"(?i)\banca\b|\banche\b|\bhip\b|sacro[\s-]?iliac\w*")),
    ("spalla", "region", re.compile(r"(?i)spall\w*|shoulder|scapol\w*|cuffia|sovraspinat\w*")),
    ("mano", "region", re.compile(r"(?i)\bman[oi]\b|\bhand\b|pols[oi]|\bwrist\b|dito della mano")),
    ("mandibola", "region", re.compile(r"(?i)\batm\b|mandibol\w*|temporomandibol\w*|\bjaw\b|temporomandibular")),
    ("testa", "region", re.compile(r"(?i)\btest[ae]\b|cefal\w*|cranic\w*|cranio|\bhead\b")),
    ("camminare", "azione", re.compile(r"(?i)cammin\w*|deambul\w*|\bwalk\w*|\bgait\b|march\w*")),
    ("parlare", "azione", re.compile(r"(?i)\bparl\w*|speak\w*|speech|elocu\w*|loqui\w*")),
    ("piegarsi", "azione", re.compile(r"(?i)pieg\w*|chinar\w*|flett\w*|flession\w*|\bbend\w*|alzar\w*|sollevar\w*")),
    ("dolore", "sintomo", re.compile(r"(?i)\bdolor\w*|\bpain\b")),
    ("blocco", "sintomo", re.compile(r"(?i)rigid\w*|blocc\w*|stiff\w*|\bblock\b|irrigidim\w*")),
    ("mobilita", "sintomo", re.compile(r"(?i)mobilit\w*|range of motion|\brom\b|escursion\w*|limited range|movement|movimento")),
    ("formicolio", "sintomo", re.compile(r"(?i)formicol\w*|parestesi\w*|\bnumb\w*|intorpid\w*|tingl\w*")),
    ("debolezza", "sintomo", re.compile(r"(?i)debol\w*|\bweak\w*|ipoton\w*|ipostenia")),
    # Comorbidità: identità forte e bilingue (problema↔codice si agganciano per nome)
    ("diabete", "comorbidita", re.compile(r"(?i)diabet\w*|diabetes")),
    ("ipertensione", "comorbidita", re.compile(r"(?i)iperten\w*|ipertes\w*|hypertens\w*")),
    ("colesterolo", "comorbidita", re.compile(r"(?i)ipercolesterol\w*|cholesterol\w*|dislipidem\w*")),
    ("tiroide", "comorbidita", re.compile(r"(?i)tiroid\w*|thyroid\w*")),
    ("osteoporosi", "comorbidita", re.compile(r"(?i)osteoporos\w*|osteopen\w*")),
    ("artrite", "comorbidita", re.compile(r"(?i)artrite|arthritis")),
)

# Concetti con identità forte (peso 2): regione anatomica o comorbidità nominata.
_KIND_PESO_FORTE = ("region", "comorbidita")


def _testo_problema(problema: Dict[str, Any]) -> str:
    return str((problema or {}).get("descrizione") or "").split("| O:")[0].strip()


def problema_e_comorbidita_cronica(descrizione: str) -> bool:
    """True se la descrizione è una comorbidità cronica attiva o una terapia in corso."""
    t = str(descrizione or "")
    return bool(_RX_COMORBIDITA_CRONICA.search(t) or _RX_TERAPIA.search(t))


def _priorita_e_focus(problema: Dict[str, Any]) -> bool:
    p = str((problema or {}).get("priorita") or (problema or {}).get("priorita_clinica") or "").strip().lower()
    return p in ("1", "p1", "alta", "alta_priorita")


def ruolo_problema(problema: Dict[str, Any]) -> str:
    """Assegna il ruolo del problema nel filone interpretativo di A."""
    if problema_e_comorbidita_cronica(_testo_problema(problema)):
        return "modulatore_contesto"
    if _priorita_e_focus(problema):
        return "focus"
    return "secondario"


# --- (A) Validità clinica del problema ---------------------------------------

def _concetti(testo: str) -> Set[str]:
    s = str(testo or "")
    return {nome for (nome, _kind, rx) in _CONCETTI if rx.search(s)}


def _concetti_kind(testo: str) -> Dict[str, str]:
    s = str(testo or "")
    return {nome: kind for (nome, kind, rx) in _CONCETTI if rx.search(s)}


# Frasi-META del ragionamento clinico, NON problemi del paziente: descrivono l'atto
# valutativo/diagnostico anziché nominare una condizione (es. «Ipotesi diagnostica
# basata su dolore», «Correlazione con la componente ATM da approfondire»,
# «Descrizione dei sintomi di bruciore»). Vanno tenute fuori da `problemi_clinici`.
_RX_META_PROBLEMA = re.compile(
    r"(?i)^\s*("
    r"ipotesi\s+(?:diagnostic\w*|clinic\w*|di\s+lavoro)|"
    r"correlazione\s+(?:con|tra|a)\b|"
    r"descrizione\s+(?:dei|del|della|di)\s+sintom\w*|"
    r"valutazione\s+(?:della|del|di|interpretativa)\b|"
    r"approfondi\w+|da\s+approfondire|da\s+verificare|da\s+confermare|"
    r"quadro\s+(?:clinico|da\s+valutare)|"
    r"componente\s+da\b|"
    r"considerazion\w+|osservazion\w+\s+gener\w*"
    r")"
)
_RX_FRAMMENTO_VOCE = re.compile(
    r"(?i)^(?:"
    r"con\s+(?:sensazione|persistente)|"
    r"specialmente\s+(?:in|durante|nei|nelle)|"
    r"inoltre\s+|"
    r"e\s+(?:con|in)\s+"
    r")"
)
_RX_NARRAZIONE_GENERICO = re.compile(
    r"(?i)^(?:paziente\s+)?riferisce\s+(?:persistente\s+)?(?:solo\s+)?(?:dolore|fastidio|bruciore)\s*\.?$"
)


def descrizione_e_frammento_voce(descrizione: str) -> bool:
    """True se la voce è una coda di frase o un sintomo generico senza distretto."""
    t = str(descrizione or "").split("| O:")[0].strip()
    if not t:
        return True
    if _RX_FRAMMENTO_VOCE.match(t):
        return True
    if _RX_NARRAZIONE_GENERICO.match(t):
        return True
    conc = _concetti(t)
    regioni = {n for n in conc if _concetti_kind(t).get(n) == "region"}
    sintomi = {n for n in conc if _concetti_kind(t).get(n) == "sintomo"}
    if sintomi and not regioni and len(t) < 48:
        return True
    return False


def descrizione_e_meta_non_problema(descrizione: str) -> bool:
    """True se la descrizione è meta-linguaggio del ragionamento (non un problema reale)."""
    t = str(descrizione or "").split("| O:")[0].strip()
    if not t:
        return False
    if _RX_META_PROBLEMA.match(t):
        return True
    # «… da approfondire/verificare/confermare» come coda di frase puramente valutativa.
    if re.search(r"(?i)\bda\s+(approfondire|verificare|confermare|valutare)\s*\.?$", t):
        # tieni se nomina comunque una regione/sintomo concreto oltre alla coda meta
        return not bool(_concetti(re.sub(r"(?i)\bda\s+\w+\s*\.?$", "", t)))
    return False


def problema_e_clinicamente_valido(descrizione: str) -> bool:
    """
    Scarta frammenti non clinici (es. «bluastro») e meta-frasi del ragionamento
    (es. «Ipotesi diagnostica basata su…»): un problema è valido se nomina una
    condizione/regione/sintomo concreto, non l'atto valutativo del clinico.
    """
    t = str(descrizione or "").split("| O:")[0].strip()
    if len(t) < 4:
        return False
    if descrizione_e_frammento_voce(t):
        try:
            from core.soap_regole_evolutive import soap_regole_evolutive_abilitate

            if soap_regole_evolutive_abilitate():
                return False
        except Exception:
            return False
    if descrizione_e_meta_non_problema(t):
        try:
            from core.soap_regole_evolutive import soap_regole_evolutive_abilitate

            if soap_regole_evolutive_abilitate():
                return False
        except Exception:
            return False
    if _concetti(t):
        return True
    parole = [w for w in re.split(r"\s+", t) if w]
    return len(parole) >= 3


# --- Ancoraggio codici per coerenza semantica --------------------------------

def _codice_str(c: Dict[str, Any]) -> str:
    for k in ("codice_icd11", "codice_icf", "codice_icd", "codice", "codice_osics"):
        v = str((c or {}).get(k) or "").strip()
        if v and v.upper() not in ("", "N/D", "N/A", "—"):
            return v
    return ""


def _cond_str(c: Dict[str, Any]) -> str:
    for k in ("condizione", "descrizione_breve", "diagnosis", "descrizione_codice", "descrizione"):
        v = str((c or {}).get(k) or "").strip()
        if v and len(v) >= 3:
            return v[:60]
    return ""


def etichetta_codice_ancora(c: Dict[str, Any]) -> str:
    """Etichetta «codice — condizione» per UI A e card contesto."""
    return _anchor_label(c)


def _anchor_label(c: Dict[str, Any]) -> str:
    code = _codice_str(c)
    cond = _cond_str(c)
    if code and cond:
        return f"{code} — {cond}"
    return code or cond


def _testo_codice(c: Dict[str, Any]) -> str:
    return f"{_codice_str(c)} {_cond_str(c)} {str((c or {}).get('condizione') or '')}"


def _score_coerenza(
    concetti_problema: Dict[str, str],
    concetti_codice: Dict[str, str],
    problema_n: Any,
    codice_pn: Any,
) -> int:
    """Punteggio di coerenza problema↔codice: regione=2, azione/sintomo=1, +1 se stesso problema_n."""
    score = 0
    for nome in set(concetti_problema) & set(concetti_codice):
        score += 2 if concetti_problema[nome] in _KIND_PESO_FORTE else 1
    if score > 0 and problema_n is not None and problema_n == codice_pn:
        score += 1
    return score


def assegna_codici_a_filoni(
    problemi: List[Dict[str, Any]],
    codici: List[Dict[str, Any]],
    *,
    soglia: int = 2,
) -> Tuple[Dict[Any, List[str]], List[str]]:
    """
    Assegna ogni codice al filone (problema) semanticamente più coerente.

    Ritorna (ancore_per_problema_n, codici_orfani):
      - ancore_per_problema_n: {problema_n: [etichette-àncora]}
      - codici_orfani: etichette dei codici senza filone coerente (da rivedere)
    """
    problemi_validi = [p for p in (problemi or []) if isinstance(p, dict)]
    concetti_p = {
        p.get("problema_n"): _concetti_kind(_testo_problema(p)) for p in problemi_validi
    }
    ancore: Dict[Any, List[str]] = {p.get("problema_n"): [] for p in problemi_validi}
    orfani: List[str] = []

    for c in codici or []:
        if not isinstance(c, dict):
            continue
        lab = _anchor_label(c)
        if not lab:
            continue
        cc = _concetti_kind(_testo_codice(c))
        c_pn = c.get("problema_n")
        best_pn, best_score = None, 0
        for p in problemi_validi:
            p_pn = p.get("problema_n")
            sc = _score_coerenza(concetti_p.get(p_pn, {}), cc, p_pn, c_pn)
            if sc > best_score:
                best_pn, best_score = p_pn, sc
        if best_pn is not None and best_score >= soglia:
            if lab not in ancore[best_pn]:
                ancore[best_pn].append(lab)
        else:
            if lab not in orfani:
                orfani.append(lab)
    return ancore, orfani


def _problemi_clinici_by_n(problemi: List[Dict[str, Any]]) -> Dict[Any, Dict[str, Any]]:
    return {
        p.get("problema_n"): p
        for p in (problemi or [])
        if isinstance(p, dict) and p.get("problema_n") is not None
    }


def codice_e_ambito_p1(c: Dict[str, Any], problemi_clinici: List[Dict[str, Any]]) -> bool:
    """True se il codice appartiene al blocco P1 (dinamico / motivo attuale)."""
    try:
        from core.codici_ambito_clinico import AMBITO_DINAMICO, classifica_ambito_codice_soap

        by_n = _problemi_clinici_by_n(problemi_clinici)
        return classifica_ambito_codice_soap(c, by_n) == AMBITO_DINAMICO
    except Exception:
        return True


def filtra_orfani_solo_p1(
    orfani: List[str],
    codici: List[Dict[str, Any]],
    problemi_clinici: List[Dict[str, Any]],
) -> List[str]:
    """Orfani solo su codici P1: P2/P3 in griglia non generano avviso in A."""
    if not orfani:
        return []
    p1_labels: Set[str] = set()
    for c in codici or []:
        if not isinstance(c, dict):
            continue
        if not codice_e_ambito_p1(c, problemi_clinici):
            continue
        lab = _anchor_label(c)
        if lab:
            p1_labels.add(lab)
    return [o for o in orfani if o in p1_labels]


def _validi_problemi(problemi: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        p
        for p in (problemi or [])
        if isinstance(p, dict) and problema_e_clinicamente_valido(_testo_problema(p))
    ]


def _dedup_problemi_per_pn(problemi: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen: Set[Any] = set()
    for p in problemi:
        pn = p.get("problema_n")
        if pn in seen:
            continue
        seen.add(pn)
        out.append(p)
    return out


def raggruppa_problemi_a_filoni(
    problemi: List[Dict[str, Any]],
    codici: List[Dict[str, Any]],
    *,
    problemi_pregressi: Optional[List[Dict[str, Any]]] = None,
    orfani_solo_p1: bool = True,
) -> Dict[str, Any]:
    """
    Filtra i problemi non clinici, raggruppa per ruolo e ancora i codici per coerenza.

    ``problemi_pregressi``: inclusi nell'ancoraggio codici (P2) e nel gruppo
    ``baseline_pregressa``. Gli orfani, se ``orfani_solo_p1``, riguardano solo P1.

    Ritorna focus, secondario, modulatore_contesto, baseline_pregressa, codici_orfani.
    """
    validi_att = _validi_problemi(problemi)
    validi_preg = _validi_problemi(problemi_pregressi or [])
    validi_ancoraggio = _dedup_problemi_per_pn(validi_att + validi_preg)
    tutti_problemi = validi_ancoraggio

    ancore, orfani = assegna_codici_a_filoni(validi_ancoraggio, codici)
    if orfani_solo_p1:
        orfani = filtra_orfani_solo_p1(orfani, codici, tutti_problemi)

    gruppi: Dict[str, Any] = {
        "focus": [],
        "secondario": [],
        "modulatore_contesto": [],
        "baseline_pregressa": [],
        "codici_orfani": orfani,
    }
    for p in validi_att:
        r = ruolo_problema(p)
        item = dict(p)
        item["ruolo"] = r
        item["codici_anchor"] = list(ancore.get(p.get("problema_n"), []))
        gruppi[r].append(item)
    for p in validi_preg:
        item = dict(p)
        item["ruolo"] = "baseline_pregressa"
        item["codici_anchor"] = list(ancore.get(p.get("problema_n"), []))
        gruppi["baseline_pregressa"].append(item)
    return gruppi
