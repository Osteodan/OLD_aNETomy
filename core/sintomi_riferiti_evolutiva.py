# -*- coding: utf-8 -*-
"""
Sintomi riferiti evolutivi integrati (S-EVOL-S-NARR).

Composizione longitudinale in ``descrizione_sintomi`` (voce paziente):
  1. Filoni ancora attivi (``sintomi_invariati_rispetto_baseline``, senza racconto di insorgenza)
  2. Delta rispetto alla seduta precedente (``evoluzione_rispetto_seduta_precedente``)
  3. Sintomi nuovi o cambiati (``sintomi_attuali``)

Il confronto persistenza vs novità usa il **percorso clinico completo** (tutte le sedute
precedenti, via ``_motivo_percorso_storico``), non solo la seduta N-1.

Il motivo integrale della seduta N-1 **non** si re-incolla: resta in archivio storia (S-EVOL-08).
Se manca lo stato attivo ma il filo è lo stesso, si usa al massimo una **sintesi breve** del filone.
Il giudizio clinico strutturato (trend, bucket migliorati/peggiorati) resta in **A** (invariato).

**Linguaggio:** testo in voce paziente, registro clinico professionale (S-EVOL-11); vietati
etichette interne («filo», «compare coinvolgimento», «beneficio con il movimento» generico).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

_RX_DISTRETTO = re.compile(
    r"(?i)\b("
    r"meralgia|lombalg|sciatalg|ginocch|spalla|anca|cosci|piede|cervical|"
    r"mandibol|brux|tiroide|cefalea|brucior|parestes|formicol|ernia"
    r")\w*"
)

_RX_EVO_MARCATORE = re.compile(
    r"(?i)\b("
    r"rispetto\s+(?:alla\s+)?seduta|seduta\s+precedente|peggior|miglior|"
    r"ripresent|recidiv|beneficio|trattamento\s+mirato|dopo\s+circa|"
    r"inizialmente\s+efficace|si\s+è\s+ripresent"
    r")\b"
)

_RX_EVO_JUNK_S = re.compile(
    r"(?i)\b("
    r"obiettivo\s+(?:di\s+)?stabilizzazione|obiettivo\s+attuale\s+del\s+percorso|"
    r"grotta\s+di\s+sale|sinusite\s+in\s+passato|terapia\s+in\s+passato|"
    r"follow-up\s+per\s+problematiche|problematiche\s+muscoloscheletriche\s+diffuse|"
    r"paziente\s+in\s+follow-up|"
    r"esclus[ae]\s+patolog|patologie\s+reumatiche|analisi\s+precedenti|"
    r"percorso\s+terapeutico\s+è|stabilizzazione\s+delle\s+condizioni\s+attuali|"
    r"continuare\s+lavoro|riarmonizzazione\s+del\s+corpo|"
    r"miglioramento\s+generale\s+del\s+benessere|"
    r"paziente\s+con\s+anamnesi|paziente\s+di\s+\d+\s+anni|"
    r"anamnesi\s+di\s+(?:intervent|traum|patolog)|interventi\s+chirurgic"
    r")\b"
)

_RX_ANAMNESI_IN_VOCE_S = re.compile(
    r"(?i)\b("
    r"paziente\s+con\s+anamnesi|paziente\s+di\s+\d+|"
    r"anamnesi\s+(?:di|patolog)|interventi?\s+chirurgic|"
    r"storia\s+(?:di\s+)?(?:traum|intervent|patolog)|"
    r"antecedent[ei]\s+(?:patolog|traumat)|"
    r"(?:ha|hanno)\s+subito\s+(?:intervent|operaz|traum)|"
    r"sottopost[oa]\s+a\s+(?:intervent|operaz)|"
    r"protesi\s+(?:d['\u2019])?(?:anca|ginocchio)|artroplast|tiroidectom|meniscectom|"
    r"comorbilit[aà]|terapia\s+cronica|"
    r"precedent[ei]\s+episod|episod[oi]\s+pregress"
    r")\b"
)

_RX_ASR_JUNK_S = re.compile(
    r"(?i)"
    r"descritto\s+come|spina\s+di\s+viale|cresta\s+di|\[indirizzo\]|"
    r"proprio\s+il\s+termine|piccolo\"|chiodi\.|"
    r"\bqua\s+sempre\b|randomici\s+e\s+non|"
    r"^lo\s+zaino|^\(spalla|^in\s+particolare\s+al\s+polpaccio|"
    r"^masticazione\s+di\s+cibi\s+duri\s+problematica|"
    r"^proprio\s+il\s+termine|^\(cervicale\)\s*:|^cervicale\s*$|"
    r"presenza\s+di\s+\"chiodi"
)

_RX_PIANO_LEAK_S = re.compile(
    r"(?i)\b("
    r"continuare\s+lavoro|riarmonizzazione|"
    r"^miglioramento\s+mobilit[aà]\s*$|"
    r"miglioramento\s+generale\s+del\s+benessere"
    r")\b"
)

_RX_SINTOMO_CHIARO_S = re.compile(
    r"(?i)\b("
    r"dolor\w*|fastid\w*|limitaz\w*|difficolt\w*|rigid\w*|parestes\w*|"
    r"intorpid\w*|formicol\w*|mastic\w*|blocc\w*|insorg\w*|brux\w*|serramento\s+mandibol|"
    r"mobilit\w*|sonno\b|benessere\b|miglior\w*|peggior\w*"
    r")\b"
)

_RX_SINTESI_GLOBALE_EVO = re.compile(
    r"(?i)\b("
    r"miglioramento\s+generale|"
    r"miglior\w+.*\b(?:mobilit|sonno|benessere)\b|"
    r"beneficio.*(?:trattament|terapia|seduta|movimento)|"
    r"rispetto\s+(?:alla\s+)?seduta\s+precedente|"
    r"dopo\s+(?:la\s+)?(?:precedente\s+)?seduta|"
    r"ma\s+persistono|tuttavia\s+persist"
    r")\b"
)

_RX_BASELINE_RECOPY_INV = re.compile(
    r"(?i)^("
    r"progressiva\s+limitazione\s+dei\s+movimenti\s+del\s+capo|"
    r"rigidit[aà]\s+cervicale\s+e\s+dolore\.?|"
    r"dolore\s+dorsale\s+e\s+lombare\.?"
    r")"
)

_MAX_RIGHE_PERSISTENZA = 10
_MAX_RIGHE_NOVITA = 8

_RX_INV_JUNK_S = re.compile(
    r"(?i)\b("
    r"persistenza\s+dello\s+sperone|carico\s+\(es\.|zaino/spesa|"
    r"\(ginocchio\s+(?:destro|sinistro)\)\s*:\s*$"
    r")\b"
)

_RX_MARCA_NOVITA = re.compile(
    r"(?i)\b("
    r"insort[oa]\s+di\s+recente|più\s+accentuat|nuov[oa]|compare\b|"
    r"intermittent|di\s+recente"
    r")\b"
)

_RX_LATO = re.compile(r"(?i)\b(destra|sinistra|destro|sinistro)\b")

_RX_FILO_CERVICALE_NOTTURNO = re.compile(
    r"(?i)"
    r"(?:cervic|collo).{0,90}(?:notturn|nott|risveglio|decubito|dormo)|"
    r"(?:notturn|nott|risveglio|dolori?\s+alla\s+notte).{0,90}(?:cervic|collo|testa|capo)|"
    r"rigidit\w*\s+cervicale|moviment\w*\s+(?:del\s+)?(?:capo|testa).{0,40}limitat"
)

_RX_SONNO_DECUBITO = re.compile(r"(?i)\b(sonno|decubito|dormo|notturn)\w*")

_RX_RIGIDITA_CERVICALE = re.compile(
    r"(?i)(?:rigidit\w*|rigida\b).{0,50}cervic|cervic.{0,50}(?:rigidit\w*|rigida\b)"
)

_RX_INTORPIDIMENTO_DECUBITO = re.compile(
    r"(?i)"
    r"(?:addorment|intorpid|formicol|parestes).{0,90}(?:decubito|sinistr|laterale|notte)|"
    r"(?:decubito|sinistr|laterale).{0,50}(?:addorment|intorpid|formicol|parestes)"
)

_RX_BENEFICIO_MOVIMENTO = re.compile(
    r"(?i)\b(?:muovendo|con\s+(?:il\s+)?movimento).{0,50}(?:meglio|sta\s+meglio|beneficio)|"
    r"\bbeneficio\s+(?:con\s+)?(?:il\s+)?movimento"
)

_RX_EVO_GINOCCHIO_DELTA = re.compile(
    r"(?i)ginocch.*(?:destro|sinistro|principale|compare\s+coinvolgimento|emerge\s+sintomatolog)"
)

# --- Linguaggio professionale S evolutiva (S-EVOL-11) ---
_AGGANCIO_EVO = "Rispetto alla seduta precedente"
_INTRO_CERVICALE_NOTTURNO = "per il disturbo cervicale con aggravamento notturno"
_INTRO_CERVICALE = "per il disturbo cervicale"
_RX_GERG0_INTERNO = (
    (re.compile(r"(?i)\bnel filo cervicale-notturno\b"), _INTRO_CERVICALE_NOTTURNO),
    (re.compile(r"(?i)\bnel disturbo cervicale\b"), _INTRO_CERVICALE),
    (
        re.compile(r"(?i)\bbeneficio con il movimento nel disturbo cervicale\b"),
        "miglioramento con il movimento attivo",
    ),
    (
        re.compile(r"(?i)\bbeneficio con il movimento quotidiano\b"),
        "miglioramento con il movimento nelle attività quotidiane",
    ),
    (
        re.compile(r"(?i)\bbeneficio riferito da movimento\b"),
        "miglioramento con il movimento attivo",
    ),
    (re.compile(r"(?i)\bbeneficio riferito\b"), "miglioramento riferito"),
    (
        re.compile(r"(?i)\bcompare coinvolgimento del ginocchio\b"),
        "emerge sintomatologia al ginocchio",
    ),
    (re.compile(r"(?i)^compare\s+"), "Riferisce insorgenza di "),
)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def _distretti(testo: str) -> set[str]:
    return {m.group(1).lower() for m in _RX_DISTRETTO.finditer(str(testo or ""))}


def _normalizza_riga_operatore_per_s(line: str) -> str:
    """Referto operatore → voce paziente per filtro S (senza cambiare il contenuto clinico)."""
    s = re.sub(r"\s+", " ", str(line or "").strip())
    if not s:
        return ""
    s = re.sub(
        r"(?i)^la paziente è stata trattata",
        "Riferisce di essere stata sottoposta a trattamento",
        s,
    )
    s = re.sub(
        r"(?i)^il trattamento mirato",
        "Riferisce che il trattamento mirato",
        s,
    )
    s = re.sub(r"(?i)^la paziente riferisce", "Riferisce", s)
    return s


def _righe_per_prosa_evolutiva(righe: List[str]) -> List[str]:
    out: List[str] = []
    for raw in righe or []:
        s = _normalizza_riga_operatore_per_s(raw)
        if s:
            out.append(s)
    return out


_RX_TOKEN_DEBOLE = re.compile(
    r"(?i)^(sinistra|destra|bilaterale|riferisce|paziente|trattamento|problema|"
    r"volta|scorsa|giorni|circa|parte|zona|area|stato|essere|stata|sottoposta)$"
)


def _token_significativi(testo: str) -> List[str]:
    return [
        t
        for t in re.findall(r"[a-zàèéìòù]{6,}", _norm(testo))
        if not _RX_TOKEN_DEBOLE.match(t)
    ]


def _prosa_copre_righe(prosa: str, righe: List[str]) -> bool:
    low = _norm(prosa)
    if not low or not righe:
        return False
    coperte = 0
    for raw in righe:
        toks = _token_significativi(raw)
        if not toks:
            continue
        if any(tok in low for tok in toks):
            coperte += 1
    return coperte >= max(1, len(righe) - 1)


def coincidono_motivo_precedente_e_oggi(
    motivo_precedente: str,
    righe_oggi: List[str],
    *,
    estr: Optional[Dict[str, Any]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> bool:
    """Stesso filo clinico tra percorso precedente e contenuto odierno."""
    try:
        from core.percorso_clinico_storico import motivo_percorso_da_step1
    except Exception:
        motivo_percorso_da_step1 = lambda sp, n1="": str(n1 or "")  # type: ignore
    prev = _norm(motivo_percorso_da_step1(step1_parsed, motivo_precedente) or motivo_precedente)
    if not prev:
        return False
    pool_parts = [str(x) for x in (righe_oggi or []) if str(x).strip()]
    if isinstance(estr, dict):
        for key in (
            "sintomi_attuali",
            "sintomi_invariati_rispetto_baseline",
            "evoluzione_rispetto_seduta_precedente",
            "storia_recente_problema_attuale",
        ):
            pool_parts.extend(str(x) for x in (estr.get(key) or []) if str(x).strip())
    pool = _norm(" ".join(pool_parts))
    if not pool:
        return False
    d_prev, d_oggi = _distretti(prev), _distretti(pool)
    tok_prev = {t for t in re.findall(r"[a-zàèéìòù]{5,}", prev) if len(t) >= 5}
    tok_oggi = {t for t in re.findall(r"[a-zàèéìòù]{5,}", pool) if len(t) >= 5}
    if d_prev & d_oggi:
        return True
    if re.search(r"(?i)\b(ripresent\w*|recidiv\w*|stessa\s+area|stesso\s+sintom)\b", pool):
        return bool(d_prev or len(tok_prev & tok_oggi) >= 1)
    if len(tok_prev & tok_oggi) >= 2:
        return True
    if len(prev) >= 30 and (prev[:50] in pool or pool[:50] in prev):
        return True
    return False


def _near_dup(a: str, b: str) -> bool:
    try:
        from core.step1_longitudinale import _near_duplicate_line

        return _near_duplicate_line(a, b)
    except Exception:
        la, lb = _norm(a), _norm(b)
        return la == lb or (len(la) > 40 and la[:50] in lb) or (len(lb) > 40 and lb[:50] in la)


def _filone_condensato(motivo_precedente: str, *, max_len: int = 360) -> str:
    """Prima frase del filo precedente, senza re-incollare l'intero motivo di consulto."""
    try:
        from core.soap_subjective_evolutiva import pulisci_sintomi_senza_aggancio
    except Exception:
        pulisci_sintomi_senza_aggancio = lambda x: x  # type: ignore

    s = pulisci_sintomi_senza_aggancio(str(motivo_precedente or "").strip())
    if not s:
        return ""
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", s) if p.strip()]
    head = parts[0] if parts else s
    if len(head) > max_len:
        head = head[:max_len].rsplit(" ", 1)[0].strip() + "…"
    return head


def _blob_seduta_attuale(
    estr: Optional[Dict[str, Any]],
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    parts: List[str] = []
    if isinstance(estr, dict):
        for key in (
            "sintomi_attuali",
            "evoluzione_rispetto_seduta_precedente",
            "storia_recente_problema_attuale",
        ):
            parts.extend(str(x) for x in (estr.get(key) or []) if str(x).strip())
    if isinstance(step1_parsed, dict):
        parts.append(str(step1_parsed.get("testo_sorgente") or ""))
    return _norm(" ".join(parts))


def _discusso_in_seduta_attuale(line: str, blob_oggi: str) -> bool:
    if not blob_oggi.strip():
        return False
    toks = _token_significativi(line)
    if not toks:
        return False
    hit = sum(1 for t in toks if t in blob_oggi)
    return hit >= max(2, int(len(toks) * 0.45))


def _riga_leggibile_s(line: str) -> bool:
    """Frase ammissibile in S: voce paziente comprensibile, non ASR/piano (S-EVOL-13)."""
    s = re.sub(r"\s+", " ", str(line or "").strip())
    if len(s) < 18 or len(s) > 280:
        return False
    if _RX_ASR_JUNK_S.search(s) or _RX_PIANO_LEAK_S.search(s):
        return False
    if _RX_EVO_JUNK_S.search(s):
        return False
    if re.search(r'["\']{2,}|"\s*$', s):
        return False
    if s.count('"') >= 2:
        return False
    if not _RX_SINTOMO_CHIARO_S.search(s):
        return False
    alpha = sum(1 for c in s if c.isalpha())
    if alpha < 12:
        return False
    return True


def _voce_e_sintomo_attuale(line: str) -> bool:
    """
    True se la riga descrive un disturbo/limitazione attuale (voce paziente in S),
    non anamnesi, contesto demografico o referto storico.
    """
    s = re.sub(r"\s+", " ", str(line or "").strip()).rstrip(".")
    if len(s) < 6:
        return False
    if _RX_ASR_JUNK_S.search(s) or _RX_PIANO_LEAK_S.search(s) or _RX_EVO_JUNK_S.search(s):
        return False
    if _RX_ANAMNESI_IN_VOCE_S.search(s):
        return False
    if _RX_SINTOMO_CHIARO_S.search(s):
        return True
    if re.search(
        r"(?i)\b(cervical|lombar|ginocch|spalla|mandibol|atm\b|cervicalgia|lombalgia|"
        r"bruxism|parestes|formicol|tendinopat|epicondil)"
        ,
        s,
    ):
        return True
    return False


def _riformula_riga_persistenza(line: str) -> str:
    """Ripulisce ASR residuo e normalizza voce paziente professionale."""
    s = re.sub(r"\s+", " ", str(line or "").strip())
    if not s:
        return ""
    s = re.sub(r'["\'][^"\']*["\']', "", s)
    s = re.sub(r"\s*\((?:ginocchio|cervicale|spalla\s+sinistra)\)\s*:?\s*", " ", s, flags=re.I)
    s = re.sub(r"\s{2,}", " ", s).strip(" ,;:.")
    if re.match(r"(?i)^rigide\b", s):
        s = "Rigidità" + s[5:]
    if re.search(r"(?i)(anche|anca).*(spesa|zaino)|spesa.*(anche|anca)", s):
        return "Fastidio all'anca sinistra durante la spesa con zaino."
    if re.search(r"(?i)descritto come|spina di viale|cresta di|\[indirizzo\]", s):
        return ""
    if not s:
        return ""
    if s[-1] not in ".!?":
        s += "."
    if s[0].islower():
        s = s[0].upper() + s[1:]
    return s


def _compatta_parti_cervicale_notturno(parts: List[str]) -> List[str]:
    """Evita contraddizioni ripetute miglioramento/persistenza notturna."""
    miglior = [p for p in parts if re.search(r"(?i)miglioramento", p) and re.search(r"(?i)notturn", p)]
    persist = [
        p
        for p in parts
        if re.search(r"(?i)(persistenza|rigidit|risveglio)", p)
        and re.search(r"(?i)(notturn|cervic|risveglio)", p)
    ]
    if miglior and persist:
        rest = [
            p
            for p in parts
            if p not in miglior and p not in persist
        ]
        return [
            "miglioramento parziale del dolore cervicale notturno, con persistenza di rigidità al risveglio",
            *rest,
        ]
    return parts


def _ancora_in_seduta_odierna(line: str, estr: Optional[Dict[str, Any]]) -> bool:
    """True se il sintomo compare esplicitamente nei dati della seduta odierna."""
    if not isinstance(estr, dict):
        return False
    pool: List[str] = []
    for key in (
        "sintomi_invariati_rispetto_baseline",
        "sintomi_attuali",
        "evoluzione_rispetto_seduta_precedente",
        "storia_recente_problema_attuale",
    ):
        pool.extend(str(x) for x in (estr.get(key) or []) if str(x).strip())
    for p in pool:
        if _near_dup(line, p):
            return True
        if _coperto_da_seduta_precedente(line, p) or _coperto_da_seduta_precedente(p, line):
            return True
    return _discusso_in_seduta_attuale(line, _blob_seduta_attuale(estr))


def _ha_ancoraggio_clinico(line: str) -> bool:
    low = str(line or "").lower()
    if _distretti(line):
        return True
    return bool(
        re.search(
            r"(?i)\b("
            r"cervicale|collo|ginocchio|spalla|anca|lombare|dorsale|atm|mandibol|"
            r"masticazione|quadricipite|polpaccio|tendine|schiena"
            r")\b",
            low,
        )
    )


def _depura_blocchi_leggibili(
    stato: List[str],
    evo: List[str],
    novita: List[str],
    *,
    motivo_precedente: str = "",
    estr: Optional[Dict[str, Any]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> tuple[List[str], List[str], List[str]]:
    """Filtra junk Step1, baseline non discussa oggi, piano in S (S-EVOL-13)."""

    stato_out: List[str] = []
    for raw in stato:
        if _RX_BASELINE_RECOPY_INV.match(str(raw or "").strip()):
            continue
        if (
            motivo_precedente.strip()
            and isinstance(estr, dict)
            and _coperto_da_percorso_clinico(raw, motivo_precedente, step1_parsed)
            and not _ancora_in_seduta_odierna(raw, estr)
        ):
            continue
        if not _riga_leggibile_s(raw):
            alt = _riformula_riga_persistenza(raw)
            if not alt or not _riga_leggibile_s(alt):
                continue
            raw = alt
        else:
            raw = _riformula_riga_persistenza(raw) or raw
        if raw and not any(_near_dup(raw, x) for x in stato_out):
            stato_out.append(raw)

    evo_out: List[str] = []
    for raw in evo:
        if not _riga_leggibile_s(raw) and not _RX_EVO_MARCATORE.search(str(raw or "")):
            continue
        if _RX_PIANO_LEAK_S.search(str(raw or "")) or _RX_EVO_JUNK_S.search(str(raw or "")):
            continue
        s = _pulisci_nucleo_evo(_applica_linguaggio_professionale_s(str(raw or "")))
        if s and not any(_near_dup(s, x) for x in evo_out):
            evo_out.append(_ensure_dot(s) if not s.endswith(".") else s)

    nov_out: List[str] = []
    for raw in novita:
        if not _riga_leggibile_s(raw):
            alt = _riformula_riga_persistenza(raw)
            if alt and _riga_leggibile_s(alt):
                raw = alt
            else:
                continue
        if motivo_precedente.strip() and _coperto_da_percorso_clinico(
            raw, motivo_precedente, step1_parsed
        ):
            if not any(_near_dup(raw, x) for x in stato_out):
                stato_out.append(_riformula_riga_persistenza(raw) or raw)
            continue
        r = _riformula_riga_persistenza(raw) or raw
        if not _ha_ancoraggio_clinico(r):
            continue
        if r and not any(_near_dup(r, x) for x in nov_out):
            nov_out.append(r)

    stato_out = _compatta_per_distretto(stato_out)[:_MAX_RIGHE_PERSISTENZA]
    nov_out = _compatta_per_distretto(nov_out)[:_MAX_RIGHE_NOVITA]
    return stato_out, evo_out, nov_out


def _ammissibile_riga_evoluzione(line: str) -> bool:
    s = str(line or "").strip()
    if not s or _RX_EVO_JUNK_S.search(s) or _RX_PIANO_LEAK_S.search(s):
        return False
    if not _riga_leggibile_s(s) and not _RX_EVO_MARCATORE.search(s):
        return False
    if _RX_EVO_MARCATORE.search(s) or re.search(
        r"(?i)\b(miglior|peggior|sonno|beneficio|ripresent|decubito)\b", s
    ):
        return True
    try:
        from core.step1_subjective_smistamento import classifica_riga_subiettiva as _cls

        return _cls(s, evolutiva=True) in ("sintomo", "iter")
    except Exception:
        return True


def _ammissibile_riga_stato(line: str) -> bool:
    s = str(line or "").strip()
    if not s or _RX_INV_JUNK_S.search(s):
        return False
    if _RX_MARCA_NOVITA.search(s):
        return False
    if not _riga_leggibile_s(s):
        return False
    return _classifica_riga_subiettiva(s)


def _classifica_distretto(line: str) -> str:
    try:
        from core.sintomi_riferiti_narrativa import _classifica_distretto as _cd

        return _cd(line)
    except Exception:
        return "generale"


def _compatta_per_distretto(righe: List[str]) -> List[str]:
    """Una riga per distretto (la più informativa) per evitare elenchi ripetuti."""
    best: Dict[str, str] = {}
    for raw in righe or []:
        s = str(raw or "").strip()
        if not s:
            continue
        d = _classifica_distretto(s)
        if d not in best or len(s) > len(best[d]):
            best[d] = s
    return list(best.values())


def _estrai_lato_distretto(testo: str, distretto: str) -> Optional[str]:
    low = testo.lower()
    if distretto == "ginocchio" and "ginocch" not in low:
        return None
    if distretto == "cervicale" and "cervic" not in low and "collo" not in low:
        return None
    m = _RX_LATO.search(low)
    return m.group(1).lower() if m else None


def _delta_lateralita_da_precedente(
    motivo_precedente: str,
    stato: List[str],
    evo: List[str],
    novita: List[str],
) -> List[str]:
    """Confronto esplicito destro/sinistro vs seduta precedente (voce paziente)."""
    prev = str(motivo_precedente or "")
    if not prev.strip():
        return []
    pool = list(stato) + list(novita)
    out: List[str] = []
    for dist in ("ginocchio", "cervicale"):
        lp = _estrai_lato_distretto(prev, dist)
        lc = None
        for line in pool:
            if dist == "ginocchio" and "ginocch" in line.lower():
                lc = _estrai_lato_distretto(line, dist)
                break
            if dist == "cervicale" and re.search(r"(?i)\bcervic", line):
                lc = _estrai_lato_distretto(line, dist)
                break
        if dist == "ginocchio" and lp and lc:
            norm_p = lp.replace("destro", "destra").replace("sinistro", "sinistra")
            norm_c = lc.replace("destro", "destra").replace("sinistro", "sinistra")
            if norm_p == norm_c:
                continue
            msg = (
                f"Rispetto alla seduta precedente, il disturbo al ginocchio {lp} non è più "
                f"riferito come principale; emerge sintomatologia al ginocchio {lc}."
            )
            if not any(_near_dup(msg, x) for x in evo):
                out.append(msg)
        elif dist == "cervicale" and lc and re.search(r"(?i)\baccentuat|peggior", " ".join(pool)):
            if any(re.search(r"(?i)cervic.*accentuat", x) for x in evo):
                continue
            lato = lc.replace("sinistra", "sinistro").replace("destra", "destro")
            out.append(
                f"Rispetto alla seduta precedente, il disturbo cervicale risulta più accentuato "
                f"dal lato {lato}."
            )
    return out


def _depura_novita_rispetto_evo(evo: List[str], novita: List[str]) -> List[str]:
    """Evita di ripetere in novità ciò che è già nel delta evolutivo."""
    evo_blob = " ".join(evo).lower()
    out: List[str] = []
    for line in novita:
        low = line.lower()
        if "cervic" in low and "cervic" in evo_blob and re.search(r"(?i)accentuat|peggior|miglior", evo_blob):
            continue
        if "ginocch" in low and "ginocch" in evo_blob and re.search(
            r"(?i)insort|intermittent|sinistro|destro", low
        ):
            continue
        out.append(line)
    return out


def _normalizza_riga_prosa(line: str) -> str:
    try:
        from core.sintomi_riferiti_narrativa import _normalizza_frase_sintomo, _ripara_riga_sintomo

        s = _ripara_riga_sintomo(line) or _normalizza_frase_sintomo(line)
        return (s or "").strip()
    except Exception:
        return re.sub(r"\s+", " ", str(line or "").strip())


def _ensure_dot(s: str) -> str:
    t = (s or "").strip()
    if not t:
        return ""
    if t[-1] not in ".!?":
        return t + "."
    return t


def _frasi_seduta_precedente(motivo_precedente: str) -> List[str]:
    return [
        p.strip()
        for p in re.split(r"(?<=[.!?])\s+", str(motivo_precedente or ""))
        if p.strip()
    ]


def _coperto_da_seduta_precedente(line: str, motivo_precedente: str) -> bool:
    """
    True se il sintomo era già in ``descrizione_sintomi`` del riferimento passato (S-EVOL-12).
    Per il percorso completo usare ``_coperto_da_percorso_clinico``.
    """
    s = str(line or "").strip()
    prev = str(motivo_precedente or "").strip()
    if not s or not prev:
        return False
    if _near_dup(s, prev):
        return True
    try:
        from core.sintomi_step1_fidelity import struttura_copre_narrativa_riga as _copre
    except Exception:
        _copre = None  # type: ignore
    for frase in _frasi_seduta_precedente(prev):
        if _near_dup(s, frase):
            return True
        if _copre and (_copre(frase, s) or _copre(s, frase)):
            return True
    low, prev_low = s.lower(), prev.lower()
    if re.search(r"(?i)\b(mastic|cibi duri|atm|mandibol|articolazione temporo)\b", low):
        if re.search(r"(?i)\b(mastic|cibi duri|atm|mandibol|articolazione temporo)\b", prev_low):
            return True
    toks = _token_significativi(s)
    if toks:
        prev_toks = set(_token_significativi(prev))
        hit = sum(1 for t in toks if t in prev_toks)
        if hit >= max(2, int(len(toks) * 0.55)):
            return True
    return False


def _righe_percorso_da_step1(step1_parsed: Optional[Dict[str, Any]]) -> List[str]:
    if isinstance(step1_parsed, dict):
        righe = step1_parsed.get("_righe_percorso_storico")
        if isinstance(righe, list):
            return [str(x) for x in righe if str(x).strip()]
    return []


def _coperto_da_percorso_clinico(
    line: str,
    motivo_precedente: str,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> bool:
    """True se il sintomo compare già nel percorso clinico (tutte le sedute precedenti)."""
    try:
        from core.percorso_clinico_storico import filone_coperto_da_percorso, motivo_percorso_da_step1
    except Exception:
        return _coperto_da_seduta_precedente(line, motivo_precedente)
    blob = motivo_percorso_da_step1(step1_parsed, motivo_precedente)
    if not blob.strip():
        return _coperto_da_seduta_precedente(line, motivo_precedente)
    return filone_coperto_da_percorso(
        line,
        blob,
        righe_percorso=_righe_percorso_da_step1(step1_parsed),
    )


def _riclassifica_persistenza_vs_novita(
    stato: List[str],
    novita: List[str],
    motivo_precedente: str,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> tuple[List[str], List[str]]:
    """Sintomi già nel percorso → persistenza (non insorgenza) se ancora presenti oggi."""
    if not motivo_precedente.strip() and not _righe_percorso_da_step1(step1_parsed):
        return stato, novita
    nuova_novita: List[str] = []
    for line in novita:
        if _coperto_da_percorso_clinico(line, motivo_precedente, step1_parsed):
            if not any(_near_dup(line, x) for x in stato):
                stato.append(line)
            continue
        nuova_novita.append(line)
    return _compatta_per_distretto(stato), nuova_novita


def _pulisci_nucleo_evo(part: str) -> str:
    """Rimuove agganci temporali duplicati nel corpo del delta."""
    s = _strip_prefisso_evo(part)
    s = re.sub(r"(?i)\s+rispetto\s+(?:alla\s+)?seduta\s+precedente\.?$", "", s)
    s = re.sub(r"(?i)\brispetto\s+(?:alla\s+)?seduta\s+precedente,?\s*", "", s)
    return s.strip().rstrip(".")


def _unifica_aggancio_evoluzione(evo_lines: List[str]) -> str:
    """Un solo «Rispetto alla seduta precedente» per l'intero blocco delta (S-EVOL-12)."""
    parts: List[str] = []
    for raw in evo_lines:
        s = _pulisci_nucleo_evo(_normalizza_riga_prosa(raw) or str(raw or "").strip())
        if not s:
            continue
        if not any(_near_dup(s, p) for p in parts):
            parts.append(s)
    if not parts:
        return ""
    return _ensure_dot(f"{_AGGANCIO_EVO}, {'; '.join(parts)}")


def _applica_linguaggio_professionale_s(testo: str) -> str:
    """Normalizza gergo interno → registro clinico professionale (S-EVOL-11)."""
    s = re.sub(r"\s+", " ", str(testo or "").strip())
    if not s:
        return ""
    for rx, repl in _RX_GERG0_INTERNO:
        s = rx.sub(repl, s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    s = re.sub(r"\.\s*\.", ".", s)
    return s


def _frase_stato_persistente(stato_n: List[str]) -> str:
    """Prosa per sintomi ancora presenti (no «persistenza di: elenco»)."""
    if not stato_n:
        return ""
    try:
        from core.narrazione_evolutiva_seduta import _prosa_da_nuclei_sintomo

        nuclei = _prosa_da_nuclei_sintomo([s.rstrip(".") for s in stato_n])
        if nuclei:
            return _ensure_dot(f"Riferisce ancora {nuclei}")
    except Exception:
        pass
    corpo = "; ".join(s.rstrip(".") for s in stato_n)
    return _ensure_dot(f"Riferisce ancora {corpo}")


def _compila_prosa_evolutiva_ordinata(
    stato: List[str],
    evo: List[str],
    novita: List[str],
) -> str:
    """
    Prosa longitudinale ordinata: persistenza → delta temporale → novità.
    Non riordina per distretto (evita perdita dell'evoluzione).
    """
    stato_n = [_ensure_dot(_normalizza_riga_prosa(x)) for x in stato if _normalizza_riga_prosa(x)]
    evo_n = [_ensure_dot(_normalizza_riga_prosa(x)) for x in evo if _normalizza_riga_prosa(x)]
    nov_n = [_ensure_dot(_normalizza_riga_prosa(x)) for x in novita if _normalizza_riga_prosa(x)]

    paragrafi: List[str] = []
    if stato_n:
        paragrafi.append(_frase_stato_persistente(stato_n))
    if evo_n:
        evo_blob = _unifica_aggancio_evoluzione(evo_n)
        if evo_blob:
            paragrafi.append(evo_blob)
    if nov_n:
        first = nov_n[0].rstrip(".")
        if not _RX_MARCA_NOVITA.search(first) and not re.search(
            r"(?i)^(riferisce|compare|segnala)\b", first
        ):
            first = f"Riferisce insorgenza di {first[0].lower()}{first[1:]}" if len(first) > 1 else first
            nov_n[0] = _ensure_dot(first)
        if len(nov_n) == 1:
            paragrafi.append(nov_n[0])
        else:
            paragrafi.append(_ensure_dot("; ".join(s.rstrip(".") for s in nov_n)))

    if not paragrafi:
        return ""
    blob = ". ".join(p.rstrip(".") for p in paragrafi if p)
    try:
        from core.clinical_narrative_flow import smooth_continuous_prose

        blob = smooth_continuous_prose(blob)
    except Exception:
        blob = re.sub(r"\s{2,}", " ", blob).strip()
    return _applica_linguaggio_professionale_s(blob)


def _spezza_proposizioni_s(testo: str) -> List[str]:
    text = (testo or "").strip()
    if not text:
        return []
    return [p.strip() for p in re.split(r"(?<=[.!?])\s+", text) if len(p.strip()) >= 12]


def _filtra_accumulo_seduta_precedente(testo: str, motivo_precedente: str) -> str:
    """LTR-1: non re-incollare frasi intere della S(N-1) se non marcate come delta."""
    if not testo or not motivo_precedente:
        return testo
    prev_parts = _spezza_proposizioni_s(motivo_precedente)
    if not prev_parts:
        return testo
    kept: List[str] = []
    for sent in _spezza_proposizioni_s(testo):
        if any(_near_dup(sent, p) for p in prev_parts):
            if _RX_EVO_MARCATORE.search(sent):
                kept.append(sent)
            continue
        kept.append(sent)
    if not kept:
        return testo
    return " ".join(_ensure_dot(s.rstrip(".")) for s in kept if s).strip()


_RX_CMR_META_S = re.compile(
    r"(?i)^(?:paziente di \d+ anni,?\s*)?"
    r"(?:in follow[\s-]?up per (?:un )?quadro clinico complesso,?\s*)?"
    r"(?:presenta l['\u2019]?)?"
)
_RX_CMR_STOPWORDS = frozenset(
    {
        "paziente",
        "anni",
        "follow",
        "quadro",
        "clinico",
        "complesso",
        "presenta",
        "riferisce",
        "persistono",
        "persiste",
        "ancora",
        "sempre",
        "stesso",
        "motivo",
        "seduta",
        "precedente",
        "rispetto",
        "alla",
        "operato",
    }
)


def _tokeni_clinici_significativi(testo: str) -> set[str]:
    out: set[str] = set()
    for m in _RX_DISTRETTO.finditer(str(testo or "")):
        out.add(m.group().lower()[:8])
    for w in re.findall(r"[a-zàèéìòù']{5,}", str(testo or "").lower()):
        if w not in _RX_CMR_STOPWORDS:
            out.add(w[:12])
    return out


def _copertura_clause_in_prosa(clause: str, prosa: str) -> float:
    tokens = _tokeni_clinici_significativi(clause)
    if not tokens:
        return 1.0
    blob = str(prosa or "").lower()
    hit = sum(1 for t in tokens if t in blob)
    return hit / max(len(tokens), 1)


_RX_INTERPRETAZIONE_S = re.compile(
    r"(?i)\b("
    r"da confermare|da valutare|ipotesi diagnost|componente neuro|"
    r"terapista del dolore|filone\s+(?:probabil|diagnost)|possibile\s+(?:origine|causa)|"
    r"valutazione e gestione|gestione della componente"
    r")\b"
)


def _segmento_e_interpretazione_clinica(seg: str) -> bool:
    """True se il segmento CMR è interpretazione clinica (non voce paziente per S)."""
    s = str(seg or "").strip()
    if not s or not _RX_INTERPRETAZIONE_S.search(s):
        return False
    return not bool(_RX_SINTOMO_CHIARO_S.search(s))


def _cmr_rappresentazione_a_segmenti_voce_paziente(rapp: str) -> List[str]:
    """Spezza la CMR Step 1 in frasi voce-paziente utilizzabili in S."""
    raw = re.sub(r"\s+", " ", str(rapp or "").strip())
    if len(raw) < 40:
        return []
    raw = _RX_CMR_META_S.sub("", raw).strip(" ,;.")
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", raw) if len(p.strip()) >= 18]
    out: List[str] = []
    for part in parts:
        s = part.rstrip(".")
        if re.match(r"(?i)^persistono?\b", s):
            seg = _ensure_dot(s if s[0].isupper() else s.capitalize())
        elif re.match(r"(?i)^riferisce\b", s):
            seg = _ensure_dot(s)
        else:
            body = s[0].lower() + s[1:] if len(s) > 1 else s.lower()
            seg = _ensure_dot(f"Riferisce {body}")
        if _voce_e_sintomo_attuale(seg) or re.search(
            r"(?i)\b(peggior|miglior|persist|bruci|parestes|formicol|dolore|bruxism)\b",
            seg,
        ):
            out.append(seg)
    return out


def arricchisci_s_da_cmr_rappresentazione(
    descrizione_sintomi: str,
    step1_parsed: Optional[Dict[str, Any]],
    *,
    soglia_copertura: float = 0.50,
    force: bool = False,
) -> str:
    """
    Storicamente integrava in S i segmenti di ``rappresentazione_del_problema`` (CMR).

    **Disabilitato di default**: il CMR è interpretazione clinica → va in A (Lettura),
    non nella voce paziente di S. Passare ``force=True`` solo per test legacy / debug.
    """
    ds = str(descrizione_sintomi or "").strip()
    if not force:
        return ds
    if not isinstance(step1_parsed, dict):
        return ds
    cmr = step1_parsed.get("clinical_medical_reasoning")
    if not isinstance(cmr, dict):
        return ds
    rapp = str(cmr.get("rappresentazione_del_problema") or "").strip()
    if len(rapp) < 50:
        return ds
    segments = _cmr_rappresentazione_a_segmenti_voce_paziente(rapp)
    if not segments:
        return ds
    missing: List[str] = []
    for seg in segments:
        if _segmento_e_interpretazione_clinica(seg):
            continue
        if _copertura_clause_in_prosa(seg, ds) >= soglia_copertura:
            continue
        if any(_near_dup(seg, m) for m in missing):
            continue
        missing.append(seg)
    if not missing:
        return ds
    if len(missing) <= 1 and len(ds) >= len(rapp) * 0.82:
        return ds
    merged = ds
    for seg in missing:
        if merged and _copertura_clause_in_prosa(seg, merged) >= soglia_copertura:
            continue
        merged = f"{merged} {seg}".strip() if merged else seg
    try:
        from core.clinical_narrative_flow import smooth_continuous_prose

        merged = smooth_continuous_prose(merged)
    except Exception:
        pass
    return _applica_linguaggio_professionale_s(merged)


def _righe_cliniche_estratto(estr: Optional[Dict[str, Any]]) -> int:
    if not isinstance(estr, dict):
        return 0
    return sum(
        len(estr.get(k) or [])
        for k in (
            "sintomi_invariati_rispetto_baseline",
            "evoluzione_rispetto_seduta_precedente",
            "sintomi_attuali",
        )
    )


def _s_evolutiva_sufficiente(testo: str, estr: Optional[Dict[str, Any]], *, min_chars: int = 90) -> bool:
    if len((testo or "").strip()) >= min_chars:
        return True
    return _righe_cliniche_estratto(estr) < 2


def _normalizza_riga_evoluzione(line: str) -> str:
    """Voce paziente con aggancio temporale esplicito se mancante."""
    s = _normalizza_riga_operatore_per_s(line)
    if not s:
        return ""
    if _RX_EVO_MARCATORE.search(s):
        return s
    if s.lower().startswith("riferisce"):
        return s
    if len(s) > 1:
        return f"Rispetto alla seduta precedente, {s[0].lower()}{s[1:]}"
    return s


def _strip_prefisso_evo(line: str) -> str:
    return re.sub(
        r"(?i)^(?:rispetto\s+(?:alla\s+)?seduta\s+precedente,?\s*)+",
        "",
        str(line or "").strip(),
    ).strip().rstrip(".")


def _ha_filo_cervicale_notturno(
    motivo_precedente: str,
    estr: Optional[Dict[str, Any]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> bool:
    """True se baseline o seduta N-1 avevano dolore cervicale con componente notturna/decubito."""
    parts: List[str] = [str(motivo_precedente or "")]
    if isinstance(step1_parsed, dict):
        storico = str(step1_parsed.get("_motivo_percorso_storico") or "").strip()
        if storico and storico not in parts[0]:
            parts.append(storico)
    if isinstance(estr, dict):
        for key in ("storia_recente_problema_attuale", "sintomi_attuali"):
            parts.extend(str(x) for x in (estr.get(key) or []) if str(x).strip())
    if isinstance(step1_parsed, dict):
        parts.extend(str(x) for x in (step1_parsed.get("_motivo_baseline_percorso") or []) if str(x).strip())
        cmr = step1_parsed.get("clinical_medical_reasoning") or {}
        parts.extend(str(x) for x in (cmr.get("timeline_clinica") or [])[:4] if str(x).strip())
    blob = " ".join(parts)
    return bool(_RX_FILO_CERVICALE_NOTTURNO.search(blob))


def _reframe_parte_cervicale_notturna(part: str) -> str:
    """Sonno/decubito generico → disturbo cervicale notturno, registro professionale (S-EVOL-10c/11)."""
    s = _strip_prefisso_evo(part)
    if not s:
        return ""
    if re.search(r"(?i)\bcervic|\bcollo\b|notturn", s):
        return s
    if _RX_SONNO_DECUBITO.search(s) and re.search(r"(?i)miglior", s):
        dec = ""
        m = re.search(r"(?i)(decubito\s+laterale\s+sinistr\w*)", s)
        if m:
            dec = f" del {m.group(1)}"
        return f"miglioramento del dolore cervicale notturno{dec}"
    if _RX_BENEFICIO_MOVIMENTO.search(s):
        return "miglioramento con il movimento attivo"
    return s


def _estrai_evoluzione_extra_da_step1(
    step1_parsed: Optional[Dict[str, Any]],
    *,
    evo_esistente: Optional[List[str]] = None,
) -> List[str]:
    """Voce paziente non ancora in evoluzione (es. «muovendo sta meglio»)."""
    if not isinstance(step1_parsed, dict):
        return []
    evo_blob = " ".join(evo_esistente or []).lower()
    out: List[str] = []

    for fact in step1_parsed.get("clinical_facts") or []:
        if not isinstance(fact, dict):
            continue
        if fact.get("_array_key") == "reperti_obiettivi_terapista":
            continue
        if str(fact.get("categoria") or "") not in ("sintomo", "altro", "storia_recente"):
            continue
        txt = str(fact.get("testo_grezzo") or "").strip()
        if not txt or not _ammissibile_riga_evoluzione(txt):
            continue
        if _RX_BENEFICIO_MOVIMENTO.search(txt) and "movimento" not in evo_blob:
            out.append("miglioramento con il movimento nelle attività quotidiane")
            evo_blob += " movimento"

    for field in ("_testo_colloquio_per_tipo", "testo_sorgente"):
        tx = str(step1_parsed.get(field) or "")
        if tx and _RX_BENEFICIO_MOVIMENTO.search(tx) and "movimento" not in evo_blob:
            out.append("miglioramento con il movimento nelle attività quotidiane")
            break

    deduped: List[str] = []
    for line in out:
        if line and not any(_near_dup(line, x) for x in deduped):
            deduped.append(line)
    return deduped


def _normalizza_voce_paziente_s(testo: str) -> str:
    """Terza persona clinica → voce paziente per ``descrizione_sintomi``."""
    try:
        from core.clinical_narrative_flow import apri_prosa_voce_paziente

        return apri_prosa_voce_paziente(testo)
    except Exception:
        s = re.sub(r"\s+", " ", str(testo or "").strip())
        if not s:
            return ""
        s = re.sub(r"(?i)^il\s+paziente\s+riferisce\s+", "Riferisce ", s)
        s = re.sub(r"(?i)^paziente\s+riferisce\s+", "Riferisce ", s)
        s = re.sub(
            r"(?i)^(?:il\s+)?paziente\s+(?:lamenta|segnala|descrive|presenta)\s+",
            "Riferisce ",
            s,
        )
        s = re.sub(r"(?i)^il\s+paziente\s+", "Riferisce ", s)
        if s and s[0].islower() and not s.lower().startswith("riferisce"):
            s = f"Riferisce {s[0].lower()}{s[1:]}"
        return s.strip()


def _linea_gia_in_prosa(line: str, *pool: List[str]) -> bool:
    if not line:
        return True
    for bucket in pool:
        for existing in bucket or []:
            if _near_dup(line, existing):
                return True
    low = line.lower()
    blob = " ".join(str(x) for x in sum([list(b or []) for b in pool], [])).lower()
    if len(low) > 24 and low[:40] in blob:
        return True
    return False


def _candidati_sintesi_globale_evo(
    step1_parsed: Optional[Dict[str, Any]],
    estr: Optional[Dict[str, Any]],
    *,
    assessment: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Fonti A/Step1 con delta globale seduta (mobilità, sonno, persistenza)."""
    out: List[str] = []
    seen: set[str] = set()

    def add(raw: str) -> None:
        s = re.sub(r"\s+", " ", str(raw or "").strip())
        if len(s) < 20 or not _RX_SINTESI_GLOBALE_EVO.search(s):
            return
        k = s.lower()[:120]
        if k in seen:
            return
        seen.add(k)
        out.append(s)

    if isinstance(step1_parsed, dict):
        cmr = step1_parsed.get("clinical_medical_reasoning")
        if isinstance(cmr, dict):
            add(str(cmr.get("rappresentazione_del_problema") or ""))
            for item in cmr.get("timeline_clinica") or []:
                add(str(item or ""))
        try:
            from core.step1_evolutivo import build_analisi_evolutiva_from_step1

            evo_block = build_analisi_evolutiva_from_step1(step1_parsed)
            add(str(evo_block.get("andamento_globale") or ""))
            add(str(evo_block.get("efficacia_interventi") or ""))
            cs = evo_block.get("confronto_sintomi") or {}
            if isinstance(cs, dict):
                for key in ("migliorati", "peggiorati", "invariati"):
                    for line in cs.get(key) or []:
                        add(str(line or ""))
        except Exception:
            pass

    if isinstance(estr, dict):
        for line in estr.get("evoluzione_rispetto_seduta_precedente") or []:
            add(str(line or ""))

    if isinstance(assessment, dict):
        for og in assessment.get("osservazioni_generiche") or []:
            add(str(og or ""))
        trend = str(assessment.get("trend_evolutivo") or "").strip()
        if trend and trend.lower() not in ("stabile", "misto", "in valutazione"):
            add(f"Andamento {trend} rispetto alla seduta precedente.")

    return out


def _estrai_sintesi_globale_evo_voce_paziente(
    step1_parsed: Optional[Dict[str, Any]],
    estr: Optional[Dict[str, Any]],
    evo_esistente: List[str],
    *,
    stato_esistente: Optional[List[str]] = None,
    assessment: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """Sintesi globale seduta (mobilità/sonno + persistenza) in voce paziente per S."""
    stato_esistente = stato_esistente or []
    for raw in _candidati_sintesi_globale_evo(step1_parsed, estr, assessment=assessment):
        line = _normalizza_voce_paziente_s(raw)
        line = _applica_linguaggio_professionale_s(line)
        if not line:
            continue
        if _RX_EVO_JUNK_S.search(line) and "mobilit" not in line.lower():
            continue
        if _linea_gia_in_prosa(line, evo_esistente, stato_esistente):
            continue
        if not _RX_EVO_MARCATORE.search(line) and "miglior" not in line.lower():
            line = _normalizza_riga_evoluzione(line)
        return _ensure_dot(line.rstrip("."))
    return None


def integra_sintesi_globale_da_assessment_in_s(
    descrizione_sintomi: str,
    assessment: Optional[Dict[str, Any]],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Se A contiene sintesi evolutiva globale assente da S, la antepone in voce paziente.
    """
    ds = str(descrizione_sintomi or "").strip()
    if not isinstance(assessment, dict):
        return ds
    estr = None
    if isinstance(step1_parsed, dict):
        estr = step1_parsed.get("estratto_strutturato")
        if not isinstance(estr, dict):
            estr = None
    sintesi = _estrai_sintesi_globale_evo_voce_paziente(
        step1_parsed,
        estr,
        [],
        assessment=assessment,
    )
    if not sintesi:
        return ds
    if ds and (sintesi.lower()[:50] in ds.lower() or ds.lower()[:50] in sintesi.lower()):
        return ds
    low = ds.lower()
    if any(tok in low for tok in ("miglioramento generale", "mobilità e del sonno", "dopo la precedente seduta")):
        return ds
    return f"{sintesi} {ds}".strip() if ds else sintesi


def _promuovi_correlati_cervicale_notturno(
    stato: List[str],
    evo: List[str],
    novita: List[str],
    *,
    ha_filo_notturno: bool,
) -> tuple[List[str], List[str], List[str]]:
    """Intorpidimento decubito e rigidità cervicale → blocco evolutivo cervicale."""
    if not ha_filo_notturno:
        return stato, evo, novita

    nuovo_stato: List[str] = []
    for line in stato:
        if _RX_RIGIDITA_CERVICALE.search(line):
            frag = _strip_prefisso_evo(line) or line
            if not any(_near_dup(frag, x) for x in evo):
                base = frag.lower()
                if base.startswith("persistenza"):
                    evo.append(frag[0].upper() + frag[1:] if frag else frag)
                else:
                    evo.append(f"persistenza di {base}")
            continue
        nuovo_stato.append(line)

    nuova_novita: List[str] = []
    for line in novita:
        if _RX_INTORPIDIMENTO_DECUBITO.search(line):
            frag = _strip_prefisso_evo(line)
            msg = frag if frag.lower().startswith(("intorpid", "parestes", "formicol", "addorment")) else f"parestesia in decubito: {frag}"
            if not any(_near_dup(msg, x) for x in evo):
                evo.append(msg)
            continue
        nuova_novita.append(line)

    return nuovo_stato, evo, nuova_novita


def _is_evo_cervicale(line: str, *, ha_filo_notturno: bool) -> bool:
    low = line.lower()
    if re.search(r"(?i)\bcervic|\bcollo\b", line):
        return True
    if ha_filo_notturno and _RX_SONNO_DECUBITO.search(line):
        return True
    if ha_filo_notturno and _RX_BENEFICIO_MOVIMENTO.search(line):
        return True
    if ha_filo_notturno and _RX_INTORPIDIMENTO_DECUBITO.search(line):
        return True
    if "persistenza" in low and "cervic" in low:
        return True
    return False


def _compila_filone_evoluzione(intro: str, parts: List[str], *, ha_filo_notturno: bool) -> str:
    clean: List[str] = []
    seen: set[str] = set()
    for raw in parts:
        s = _strip_prefisso_evo(raw)
        if ha_filo_notturno:
            s = _reframe_parte_cervicale_notturna(s)
        if not s:
            continue
        key = _norm(s)
        if key in seen:
            continue
        seen.add(key)
        clean.append(s)
    if not clean:
        return ""
    if ha_filo_notturno:
        clean = _compatta_parti_cervicale_notturno(clean)
    return _ensure_dot(f"{_AGGANCIO_EVO}, {intro}, riferisce {'; '.join(clean)}")


def _consolida_evo_per_filone(
    evo: List[str],
    *,
    ha_filo_notturno: bool,
) -> List[str]:
    """Raggruppa delta per filone clinico con un solo aggancio temporale (S-EVOL-10b)."""
    cervicale: List[str] = []
    ginocchio: List[str] = []
    altro: List[str] = []

    for line in evo:
        if _RX_EVO_GINOCCHIO_DELTA.search(line):
            ginocchio.append(line)
        elif _is_evo_cervicale(line, ha_filo_notturno=ha_filo_notturno):
            cervicale.append(line)
        else:
            altro.append(line)

    out: List[str] = []
    if ginocchio:
        for g in ginocchio:
            if g and not any(_near_dup(g, x) for x in out):
                out.append(_ensure_dot(g if _RX_EVO_MARCATORE.search(g) else _normalizza_riga_evoluzione(g)))

    if cervicale:
        intro = _INTRO_CERVICALE_NOTTURNO if ha_filo_notturno else _INTRO_CERVICALE
        block = _compila_filone_evoluzione(intro, cervicale, ha_filo_notturno=ha_filo_notturno)
        if block:
            out.append(block)

    for line in altro:
        s = line if _RX_EVO_MARCATORE.search(line) else _normalizza_riga_evoluzione(line)
        if s and not any(_near_dup(s, x) for x in out):
            out.append(_ensure_dot(s))

    return out


def _applica_regole_evoluzione_s(
    stato: List[str],
    evo: List[str],
    novita: List[str],
    *,
    motivo_precedente: str = "",
    estr: Optional[Dict[str, Any]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> tuple[List[str], List[str], List[str]]:
    """
    Post-process S evolutiva (S-EVOL-10): filoni, reframe cervicale-notturno, arricchimento voce paziente.
    """
    ha_filo = _ha_filo_cervicale_notturno(motivo_precedente, estr, step1_parsed)

    for extra in _estrai_evoluzione_extra_da_step1(step1_parsed, evo_esistente=evo):
        if extra and not any(_near_dup(extra, x) for x in evo):
            evo.append(_normalizza_riga_evoluzione(extra))

    stato, evo, novita = _promuovi_correlati_cervicale_notturno(
        stato, evo, novita, ha_filo_notturno=ha_filo
    )

    evo = _consolida_evo_per_filone(evo, ha_filo_notturno=ha_filo)
    novita = _depura_novita_rispetto_evo(evo, novita)
    stato, novita = _riclassifica_persistenza_vs_novita(
        stato, novita, motivo_precedente, step1_parsed
    )

    return stato, evo, novita


def _build_blocchi_evolutivi(
    righe: List[str],
    *,
    motivo_precedente: str = "",
    estr: Optional[Dict[str, Any]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
    skip_sintesi_globale: bool = False,
) -> tuple[List[str], List[str], List[str]]:
    """Costruisce stato / evoluzione / novità con filtri e confronto seduta N-1."""
    stato, evo, novita = [], [], []
    if isinstance(estr, dict):
        stato, evo, novita = _scompone_estratto_evolutivo(estr)
    if not (stato or evo or novita):
        for raw in righe or []:
            s = str(raw).strip()
            if not s:
                continue
            if _RX_EVO_MARCATORE.search(s):
                evo.append(_normalizza_riga_evoluzione(s))
            else:
                novita.append(s)

    stato = _compatta_per_distretto(stato)
    novita = _compatta_per_distretto(novita)

    for delta in _delta_lateralita_da_precedente(motivo_precedente, stato, evo, novita):
        if delta and not any(_near_dup(delta, x) for x in evo):
            evo.insert(0, delta)

    stato, evo, novita = _applica_regole_evoluzione_s(
        stato,
        evo,
        novita,
        motivo_precedente=motivo_precedente,
        estr=estr,
        step1_parsed=step1_parsed,
    )

    if not stato and not evo and motivo_precedente.strip():
        anchor = _filone_condensato(motivo_precedente)
        pool = list(stato) + list(evo) + list(novita)
        if anchor and coincidono_motivo_precedente_e_oggi(
            motivo_precedente,
            pool,
            estr=estr if isinstance(estr, dict) else None,
            step1_parsed=step1_parsed,
        ):
            if not any(_near_dup(anchor, x) for x in pool):
                stato.insert(0, anchor)

    stato, evo, novita = _depura_blocchi_leggibili(
        stato,
        evo,
        novita,
        motivo_precedente=motivo_precedente,
        estr=estr,
        step1_parsed=step1_parsed,
    )

    sintesi_glob = _estrai_sintesi_globale_evo_voce_paziente(
        step1_parsed,
        estr if isinstance(estr, dict) else None,
        evo,
        stato_esistente=stato,
    )
    if (
        sintesi_glob
        and not skip_sintesi_globale
        and not any(_near_dup(sintesi_glob, x) for x in evo)
    ):
        evo.insert(0, sintesi_glob)

    return stato, evo, novita


def _classifica_riga_subiettiva(line: str) -> bool:
    try:
        from core.step1_subjective_smistamento import classifica_riga_subiettiva as _cls

        return _cls(line, evolutiva=True) == "sintomo"
    except Exception:
        return True


def _scompone_estratto_evolutivo(
    estr: Dict[str, Any],
) -> tuple[List[str], List[str], List[str]]:
    """(stato attivo, evoluzione, novità/cambiati) da Step 1."""
    try:
        from core.step1_longitudinale import _invariati_per_stato_corrente, _near_duplicate_line
    except Exception:
        _invariati_per_stato_corrente = lambda xs: list(xs or [])  # type: ignore
        _near_duplicate_line = _near_dup  # type: ignore

    referto_s = bool(estr.get("_referto_operatore_sintomi"))
    inv_raw = estr.get("sintomi_invariati_rispetto_baseline") or []
    att_raw = estr.get("sintomi_attuali") or []
    evo_raw = estr.get("evoluzione_rispetto_seduta_precedente") or []

    try:
        from core.sintomi_riferiti_narrativa import _unisci_fragmenti_righe

        att_raw = _unisci_fragmenti_righe([str(x) for x in att_raw if str(x).strip()])
    except Exception:
        att_raw = [str(x).strip() for x in att_raw if str(x).strip()]

    stato: List[str] = []
    novita_da_inv: List[str] = []
    for line in _invariati_per_stato_corrente([str(x).strip() for x in inv_raw if str(x).strip()]):
        if referto_s:
            stato.append(line)
            continue
        if _RX_MARCA_NOVITA.search(line):
            if re.search(r"(?i)(più\s+accentuat|peggior|miglior|più\s+rigida)", line):
                evo.append(_normalizza_riga_evoluzione(line))
            else:
                novita_da_inv.append(line)
            continue
        if _ammissibile_riga_stato(line):
            stato.append(line)

    evo_raw_clean: List[str] = []
    try:
        from core.step1_storia_filter import filter_evolution_lines

        evo_raw_clean = filter_evolution_lines(
            [str(x).strip() for x in evo_raw if str(x).strip()],
            max_items=12,
        )
    except Exception:
        evo_raw_clean = [str(x).strip() for x in evo_raw if str(x).strip()]

    evo: List[str] = []
    for s in evo_raw_clean:
        if not _ammissibile_riga_evoluzione(s):
            continue
        evo.append(_normalizza_riga_evoluzione(s))

    inv_keys = {_norm(x) for x in stato}
    novita: List[str] = list(novita_da_inv)
    for raw in att_raw:
        s = str(raw).strip()
        if not s:
            continue
        if _norm(s) in inv_keys or any(_near_duplicate_line(s, i) for i in stato):
            continue
        if any(_near_duplicate_line(s, e) for e in evo):
            continue
        if re.search(r"(?i)(più\s+accentuat|peggior|miglior|più\s+rigida)", s):
            evo.append(_normalizza_riga_evoluzione(s))
            continue
        if re.search(r"(?i)\(cervicale\)|componente maggiore|differenza di dolore", s):
            core = re.sub(r"(?i)^\s*\(cervicale\)\s*:?\s*", "", s).strip()
            if core:
                evo.append(
                    _normalizza_riga_evoluzione(
                        f"dolore cervicale {core}" if "cervic" not in core.lower() else core
                    )
                )
            continue
        if not _riga_leggibile_s(s):
            alt = _riformula_riga_persistenza(s)
            if alt and _riga_leggibile_s(alt):
                s = alt
            else:
                continue
        if not referto_s and not _classifica_riga_subiettiva(s):
            continue
        novita.append(s)

    return stato, evo, novita


def compone_righe_s_evolutiva(
    righe: List[str],
    *,
    motivo_precedente: str = "",
    estr: Optional[Dict[str, Any]] = None,
    tipo_seduta: Optional[str] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Ordine S-EVOL-S-NARR: stato attivo → evoluzione temporale → novità."""
    _ = tipo_seduta
    stato, evo, novita = _build_blocchi_evolutivi(
        righe,
        motivo_precedente=motivo_precedente,
        estr=estr,
        step1_parsed=step1_parsed,
    )
    merged: List[str] = []
    for bucket in (stato, evo, novita):
        for line in bucket:
            if line and not any(_near_dup(line, x) for x in merged):
                merged.append(line)
    try:
        from core.step1_longitudinale import _dedupe_motivo_lines

        return _dedupe_motivo_lines(merged, max_items=22)
    except Exception:
        return merged[:22]


def blocchi_s_evolutiva(
    righe: List[str],
    *,
    motivo_precedente: str = "",
    estr: Optional[Dict[str, Any]] = None,
    tipo_seduta: Optional[str] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> tuple[List[str], List[str], List[str]]:
    """Espone stato / evoluzione / novità per test e debug."""
    _ = tipo_seduta
    return _build_blocchi_evolutivi(
        righe,
        motivo_precedente=motivo_precedente,
        estr=estr,
        step1_parsed=step1_parsed,
    )


def integra_motivo_precedente_in_righe_s(
    righe: List[str],
    motivo_precedente: str,
    *,
    estr: Optional[Dict[str, Any]] = None,
    tipo_seduta: Optional[str] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Alias retro-compatibile → ``compone_righe_s_evolutiva``."""
    return compone_righe_s_evolutiva(
        righe,
        motivo_precedente=motivo_precedente,
        estr=estr,
        tipo_seduta=tipo_seduta,
        step1_parsed=step1_parsed,
    )


def compone_s_evolutiva_integrata(
    righe: List[str],
    *,
    motivo_precedente: str = "",
    estr: Optional[Dict[str, Any]] = None,
    tipo_seduta: Optional[str] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    """Prosa S evolutiva longitudinale (stato + delta + novità), voce paziente."""
    stato, evo, novita = _build_blocchi_evolutivi(
        righe,
        motivo_precedente=motivo_precedente,
        estr=estr,
        step1_parsed=step1_parsed,
    )
    if not (stato or evo or novita):
        return ""
    return _compila_prosa_evolutiva_ordinata(stato, evo, novita)


def prepara_descrizione_sintomi_evolutiva(
    step1_parsed: Dict[str, Any],
    righe: List[str],
    *,
    estr: Optional[Dict[str, Any]] = None,
) -> str:
    """Entry point da ``compila_descrizione_sintomi_da_step1``."""
    tipo_val = None
    try:
        from core.seduta_percorso_clinico import tipo_seduta_da_step1

        ts = tipo_seduta_da_step1(step1_parsed)
        tipo_val = ts.value if ts else None
    except Exception:
        pass
    estr_work = estr if isinstance(estr, dict) else step1_parsed.get("estratto_strutturato")
    motivo_prev = str(
        step1_parsed.get("_motivo_seduta_precedente_archivio")
        or step1_parsed.get("_motivo_precedente_soap")
        or ""
    ).strip()
    coerente = _compila_s_evolutiva_coerente(
        step1_parsed,
        estr_work if isinstance(estr_work, dict) else None,
    )
    out = ""
    if coerente and _s_evolutiva_sufficiente(coerente, estr_work):
        out = coerente
    if not out:
        out = compone_s_evolutiva_integrata(
            righe,
            motivo_precedente=motivo_prev,
            estr=estr_work if isinstance(estr_work, dict) else None,
            tipo_seduta=tipo_val,
            step1_parsed=step1_parsed,
        )
    if out and motivo_prev:
        out = _filtra_accumulo_seduta_precedente(out, motivo_prev)
    out = arricchisci_s_da_cmr_rappresentazione(out, step1_parsed)
    return out.strip()


def _compila_s_evolutiva_coerente(step1_parsed: Dict[str, Any], estr: Optional[Dict[str, Any]]) -> str:
    """Percorso unico S evolutiva (quadro condiviso, prosa compatta)."""
    if isinstance(step1_parsed, dict) and step1_parsed.get("_fin_s_ricompila_guard"):
        return ""
    try:
        from core.narrazione_evolutiva_seduta import compila_descrizione_sintomi_coerente
        from core.step1_evolutivo import build_analisi_evolutiva_from_step1

        evo_block = build_analisi_evolutiva_from_step1(step1_parsed)
        out = compila_descrizione_sintomi_coerente(
            step1_parsed,
            evo_block,
            estr=estr if isinstance(estr, dict) else None,
        )
        if out.strip():
            return out.strip()
    except Exception:
        pass
    return ""
