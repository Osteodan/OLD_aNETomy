# -*- coding: utf-8 -*-
"""
Narrazione evolutiva coerente per **S** e **O** a ogni seduta di follow-up.

Problema risolto: S e O venivano composti da pipeline separate (filtri voce paziente vs
copia SOAP precedente + reperti), senza un filo narrativo comune. A aveva già
``analisi_evolutiva.confronto_sintomi``; S/O no.

Regole **S-O-EVOL** (fonte unica = ``build_quadro_evolutivo_seduta``):

  S-O-EVOL-01  Ogni seduta evolutiva esplicita il **riferimento temporale**
               (seduta precedente / percorso in corso).

  S-O-EVOL-02  **Ordine narrativo S** (follow-up): delta vs seduta precedente →
               persistenze del quadro noto → novità emerse oggi.

  S-O-EVOL-03  **Ordine narrativo O**: confronto obiettivo-sintomatologico vs seduta
               precedente → reperti rilevati in seduta corrente → coerenza col trend.

  S-O-EVOL-04  S = voce paziente; O = linguaggio obiettivo/terapista; stesso
               ``trend_evolutivo`` e stessi filoni (migliorati/peggiorati/persistenze).

  S-O-EVOL-05  Fonti: ``analisi_evolutiva``, estratto Step 1, CMR, motivo seduta N-1.

  S-O-EVOL-06  Manutenzione / nuova valutazione: ordine adattato al ``TipoSedutaPercorso``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

_RX_MIGLIOR = re.compile(r"(?i)\b(miglior\w*|beneficio|progress\w*|più\s+liber\w*)\b")
_RX_PEGGIOR = re.compile(r"(?i)\b(peggior\w*|più\s+accentuat\w*|più\s+intens\w*)\b")
_RX_EVO_MARCATORE = re.compile(
    r"(?i)\b("
    r"rispetto\s+(?:alla\s+)?(?:scorsa|ultima|precedente)\s+seduta|"
    r"seduta\s+precedente|"
    r"dopo\s+(?:la\s+)?(?:precedente\s+)?seduta|"
    r"miglior\w+|peggior\w+|beneficio|persist\w+|invari\w+"
    r")\b"
)
_RX_REPERTO_OBIETTIVO = re.compile(
    r"(?i)\b("
    r"palpaz|esame|test|rom\b|mobilit|rigid|in\s+seduta|valutazione|dolorabilit|"
    r"tensione|disfunz|postura|ispez|apertura\s+della\s+bocca"
    r")\b"
)


@dataclass
class QuadroEvolutivoSeduta:
    """Schema condiviso S/O per la seduta corrente."""

    trend: str = "stabile"
    tipo_seduta: str = "follow_up_stesso_motivo"
    natura: str = "continuita_trattamento"
    aggancio_temporale: str = ""
    migliorati: List[str] = field(default_factory=list)
    peggiorati: List[str] = field(default_factory=list)
    persistenze: List[str] = field(default_factory=list)
    novita: List[str] = field(default_factory=list)
    reperti_seduta: List[str] = field(default_factory=list)
    efficacia_terapia: str = ""


def _norm_key(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())[:140]


def _near_dup(a: str, b: str) -> bool:
    try:
        from core.sintomi_riferiti_evolutiva import _near_dup as _nd

        return _nd(a, b)
    except Exception:
        ka, kb = _norm_key(a), _norm_key(b)
        return bool(ka and kb and (ka in kb or kb in ka))


def _ensure_dot(s: str) -> str:
    s = re.sub(r"\s+", " ", str(s or "").strip())
    if not s:
        return ""
    return s if s.endswith((".", "!", "?")) else f"{s}."


def _voce_paziente_delta(line: str) -> str:
    try:
        from core.sintomi_riferiti_evolutiva import (
            _applica_linguaggio_professionale_s,
            _normalizza_riga_evoluzione,
            _normalizza_voce_paziente_s,
        )

        s = _normalizza_voce_paziente_s(line)
        s = _applica_linguaggio_professionale_s(s)
        if not s:
            return ""
        if not _RX_EVO_MARCATORE.search(s):
            s = _normalizza_riga_evoluzione(s)
        return _ensure_dot(s.rstrip("."))
    except Exception:
        s = re.sub(r"(?i)^il\s+paziente\s+riferisce\s+", "Riferisce ", str(line or "").strip())
        if s and not _RX_EVO_MARCATORE.search(s):
            s = f"Rispetto alla seduta precedente, {s[0].lower()}{s[1:]}" if len(s) > 1 else s
        return _ensure_dot(s)


def _voce_obiettiva_delta(line: str, bucket: str) -> str:
    s = re.sub(r"\s+", " ", str(line or "").strip()).rstrip(".")
    if not s:
        return ""
    low = s.lower()
    if bucket == "migliorati" or _RX_MIGLIOR.search(s):
        if "miglior" in low or "beneficio" in low:
            return _ensure_dot(s)
        return _ensure_dot(f"Miglioramento di {s[0].lower()}{s[1:]} rispetto alla seduta precedente")
    if bucket == "peggiorati" or _RX_PEGGIOR.search(s):
        if "peggior" in low:
            return _ensure_dot(s)
        return _ensure_dot(f"Peggioramento di {s[0].lower()}{s[1:]} rispetto alla seduta precedente")
    if bucket == "persistenze":
        return _ensure_dot(f"Persiste {s[0].lower()}{s[1:]}" if len(s) > 1 else s)
    return _ensure_dot(s)


_RX_FUORI_VOCE_S = re.compile(
    r"(?i)\b("
    r"follow-up\s+per\s+problematiche|problematiche\s+muscoloscheletriche\s+diffuse|"
    r"grotta\s+di\s+sale|sinusite\s+in\s+passato|terapia\s+in\s+passato|"
    r"obiettivo\s+attuale\s+del\s+percorso|stabilizzazione\s+delle\s+condizioni|"
    r"percorso\s+terapeutico\s+è|paziente\s+in\s+follow-up"
    r")\b"
)
_RX_META_TRAUMA_PREFIX = re.compile(
    r"(?is)^\(?\s*contesto\s+(?:traumatico\s+)?.*?anamnesi.*?di\s+seguito\s+i\s+sintomi\s+riferiti.*?\)\s*"
)
_RX_META_TRAUMA_CLAUSOLA = re.compile(
    r"(?i)\b(contesto\s+(?:traumatico\s+)?|di\s+seguito\s+i\s+sintomi\s+riferiti)\b"
)
_ORTO_RIFINITURA_S = (
    (re.compile(r"(?i)\bsegnala\s+inoltre\b"), ""),
    (re.compile(r"(?i)\briferisce\s+inoltre\b"), "riferisce"),
    (re.compile(r"(?i)\bdolore\s+lomba\b"), "dolore lombare"),
    (re.compile(r"(?i)\bmiglioramento\s+di\s+miglioramento\b"), "miglioramento"),
    (re.compile(r"(?i)\bcon\s+persistenza\s+di\b"), ""),
    (
        re.compile(r"(?i)\bdolore\s+cervicale\s+maggiore\s+fastidio\b"),
        "dolore cervicale con maggiore fastidio",
    ),
    (
        re.compile(
            r"(?i)^riferisce\s+paziente\s+in\s+follow-up\s+per\s+problematiche\s+muscoloscheletriche\s+diffuse,?\s*"
        ),
        "Riferisce ",
    ),
)


_RX_ASR_DUMP_S = re.compile(
    r"(?i)\[paziente\]|buonasera|simulazione\s+vedi|spingi\s+e\s+distend"
)
_RX_DOMINIO_LABEL_S = re.compile(
    r"(?i)^(?:lombare|ginocchio|piede|cervicale|spalla|anca|coscia)\s*:"
)
_RX_BASELINE_PRIMA_VISITA = re.compile(
    r"(?i)la\s+prima\s+visita\s*\(|componente\s+cervico-cranio|"
    r"(?:lombalgia|rigidit[aà]\s+lombare).*massaggio|"
    r"massaggio\s+intenso.*limitazione\s+funzionale|"
    r"limitazione\s+funzionale\s+all.?arto\s+inferiore"
)


def _riga_sintomo_attuale_ammissibile(line: str) -> bool:
    """Esclude dump ASR, stub baseline e righe etichetta-dominio da ``sintomi_attuali``."""
    s = str(line or "").strip()
    if len(s) < 8 or len(s) > 280:
        return False
    if _RX_ASR_DUMP_S.search(s):
        return False
    if _RX_DOMINIO_LABEL_S.search(s):
        return False
    if _RX_BASELINE_PRIMA_VISITA.search(s):
        return False
    return True


def _sanifica_riga_quadro(line: str) -> str:
    """Voce paziente ammissibile nel quadro evolutivo (no piano/anamnesi/admin)."""
    s = _pulisci_nucleo_clinico(line)
    if len(s) < 6:
        return ""
    try:
        from core.sintomi_riferiti_evolutiva import _RX_EVO_JUNK_S, _voce_e_sintomo_attuale

        if _RX_EVO_JUNK_S.search(s) or _RX_FUORI_VOCE_S.search(s):
            return ""
        if not _voce_e_sintomo_attuale(s):
            return ""
    except Exception:
        if _RX_FUORI_VOCE_S.search(s) or _RX_META_TRAUMA_CLAUSOLA.search(s):
            return ""
        if re.search(r"(?i)paziente\s+con\s+anamnesi|interventi\s+chirurgic", s):
            return ""
    if _RX_META_TRAUMA_CLAUSOLA.search(s):
        return ""
    if len(s) > 140:
        s = _compatta_aggancio_breve(s, max_len=120)
    return s


def _dedupe_push(pool: List[str], line: str) -> None:
    s = _sanifica_riga_quadro(line)
    if len(s) < 6:
        return
    if any(_subsumed_by_text(s, x) for x in pool):
        return
    pool[:] = [x for x in pool if not _subsumed_by_text(x, s)]
    pool.append(s)


_MAX_PERSISTENZE_S = 4
_MAX_DELTA_S = 3


def _estrai_aggancio_globale(
    evo_block: Optional[Dict[str, Any]],
    step1_parsed: Optional[Dict[str, Any]],
    estr: Optional[Dict[str, Any]],
) -> str:
    try:
        from core.sintomi_riferiti_evolutiva import _estrai_sintesi_globale_evo_voce_paziente

        s = _estrai_sintesi_globale_evo_voce_paziente(
            step1_parsed,
            estr if isinstance(estr, dict) else None,
            [],
        )
        if s:
            return _sanifica_riga_quadro(_voce_paziente_delta(s).rstrip("."))
    except Exception:
        pass
    if isinstance(evo_block, dict):
        ag = str(evo_block.get("andamento_globale") or "").strip()
        if ag and _RX_EVO_MARCATORE.search(ag) and ";" not in ag[:160]:
            return _voce_paziente_delta(ag)
        eff = str(evo_block.get("efficacia_interventi") or "").strip()
        if eff:
            return _voce_paziente_delta(eff)
    return ""


def _persistenza_discussa_oggi(line: str, estr: Optional[Dict[str, Any]]) -> bool:
    """Invariato in S solo se lessico specifico del filo compare nel colloquio odierno."""
    if not isinstance(estr, dict):
        return False
    try:
        from core.seduta_percorso_clinico import _pool_citazioni_paziente_oggi

        pool = _pool_citazioni_paziente_oggi(estr).lower()
    except Exception:
        pool = ""
    if not pool.strip():
        return False
    nucleus = _pulisci_nucleo_clinico(line).lower()
    if len(nucleus) < 8:
        return False
    if nucleus in pool:
        return True
    generic = frozenset(
        {
            "gamba", "gambe", "collo", "spalla", "anca", "ginocchio", "cervicale",
            "lombare", "destra", "sinistra", "durante", "movimento", "persistenza",
            "limitazione", "fastidio", "dolore",
        }
    )
    for token in re.findall(r"\w{5,}", nucleus):
        if token in generic:
            continue
        if token in pool:
            return True
    for size in (22, 16):
        if len(nucleus) < size:
            continue
        for i in range(0, len(nucleus) - size + 1):
            chunk = nucleus[i : i + size].strip()
            if len(chunk) < 12:
                continue
            if any(g in chunk.split() for g in generic if len(g) > 5):
                continue
            if chunk in pool:
                return True
    return False


def build_quadro_evolutivo_seduta(
    step1_parsed: Optional[Dict[str, Any]],
    evo_block: Optional[Dict[str, Any]] = None,
    *,
    previous_soap: Optional[Dict[str, Any]] = None,
    estr: Optional[Dict[str, Any]] = None,
    assessment: Optional[Dict[str, Any]] = None,
) -> QuadroEvolutivoSeduta:
    """Costruisce il quadro condiviso S/O per la seduta corrente."""
    quadro = QuadroEvolutivoSeduta()

    if isinstance(step1_parsed, dict):
        if estr is None:
            estr = step1_parsed.get("estratto_strutturato")
        try:
            from core.seduta_percorso_clinico import (
                classifica_natura_presentazione,
                classifica_tipo_seduta_percorso,
                natura_presentazione_effettiva,
                tipo_seduta_da_step1,
            )

            tipo = tipo_seduta_da_step1(step1_parsed)
            quadro.tipo_seduta = tipo.value if tipo else "follow_up_stesso_motivo"
            natura = classifica_natura_presentazione(
                str(step1_parsed.get("_testo_colloquio_per_tipo") or ""),
                tipo=tipo or classifica_tipo_seduta_percorso(ha_sedute_precedenti=True),
                step1_parsed=step1_parsed,
                motivo_baseline=step1_parsed.get("_motivo_baseline_percorso"),
            )
            quadro.natura = natura_presentazione_effettiva(
                natura=natura,
                tipo=tipo or classifica_tipo_seduta_percorso(ha_sedute_precedenti=True),
                estr=estr if isinstance(estr, dict) else None,
                motivo_baseline=step1_parsed.get("_motivo_baseline_percorso"),
                step1_parsed=step1_parsed,
            ).value
        except Exception:
            pass

    if not evo_block and isinstance(step1_parsed, dict):
        try:
            from core.step1_evolutivo import build_analisi_evolutiva_from_step1

            baseline = None
            if isinstance(previous_soap, dict):
                baseline = previous_soap
            evo_block = build_analisi_evolutiva_from_step1(step1_parsed, baseline)
        except Exception:
            evo_block = {}

    if isinstance(evo_block, dict):
        quadro.trend = str(evo_block.get("trend_evolutivo") or "stabile").strip().lower() or "stabile"
        quadro.efficacia_terapia = str(evo_block.get("efficacia_interventi") or "").strip()
        cs = evo_block.get("confronto_sintomi") or {}
        if isinstance(cs, dict):
            estr_cs = estr if isinstance(estr, dict) else None
            for line in cs.get("migliorati") or []:
                _dedupe_push(quadro.migliorati, str(line))
            for line in cs.get("peggiorati") or []:
                _dedupe_push(quadro.peggiorati, str(line))
            for line in cs.get("invariati") or []:
                s = str(line).strip()
                if not s:
                    continue
                raw_inv = [
                    str(x).strip()
                    for x in (estr.get("sintomi_invariati_rispetto_baseline") or [])
                    if str(x).strip()
                ]
                if any(_near_dup(s, r) for r in raw_inv):
                    if _persistenza_discussa_oggi(
                        next(r for r in raw_inv if _near_dup(s, r)),
                        estr_cs,
                    ):
                        _dedupe_push(quadro.persistenze, s)
                elif _persistenza_discussa_oggi(s, estr_cs):
                    _dedupe_push(quadro.persistenze, s)
            for line in cs.get("nuovi_emersi") or []:
                _dedupe_push(quadro.novita, str(line))

    if isinstance(estr, dict):
        try:
            from core.seduta_percorso_clinico import invariati_esplicitamente_citati_oggi

            inv_citati = invariati_esplicitamente_citati_oggi(
                [str(x).strip() for x in (estr.get("sintomi_invariati_rispetto_baseline") or []) if str(x).strip()],
                estr,
                motivo_baseline=step1_parsed.get("_motivo_baseline_percorso") if isinstance(step1_parsed, dict) else None,
                step1_parsed=step1_parsed,
            )
        except Exception:
            inv_citati = [
                str(x).strip()
                for x in (estr.get("sintomi_invariati_rispetto_baseline") or [])
                if str(x).strip()
            ]

        for line in estr.get("evoluzione_rispetto_seduta_precedente") or []:
            s = str(line).strip()
            if not s:
                continue
            if _RX_PEGGIOR.search(s):
                _dedupe_push(quadro.peggiorati, s)
            elif _RX_MIGLIOR.search(s):
                _dedupe_push(quadro.migliorati, s)
            elif re.search(r"(?i)\bpersist", s):
                _dedupe_push(quadro.persistenze, s)
        for line in inv_citati:
            if _persistenza_discussa_oggi(str(line), estr):
                _dedupe_push(quadro.persistenze, str(line))
        evo_ha_novita = bool(
            isinstance(evo_block, dict)
            and isinstance((evo_block.get("confronto_sintomi") or {}), dict)
            and any(
                (evo_block.get("confronto_sintomi") or {}).get(k)
                for k in ("nuovi_emersi", "migliorati", "peggiorati", "invariati")
            )
        )
        if not evo_ha_novita:
            for line in estr.get("sintomi_attuali") or []:
                s = str(line).strip()
                if not s or not _riga_sintomo_attuale_ammissibile(s):
                    continue
                if not any(
                    _near_dup(s, x)
                    for x in quadro.persistenze + quadro.migliorati + quadro.peggiorati + quadro.novita
                ):
                    _dedupe_push(quadro.novita, s)
        for line in estr.get("reperti_obiettivi_terapista") or []:
            s = str(line).strip()
            if s and (_RX_REPERTO_OBIETTIVO.search(s) or len(s) > 12):
                _dedupe_push(quadro.reperti_seduta, s)

    quadro.aggancio_temporale = _estrai_aggancio_globale(evo_block, step1_parsed, estr)

    if isinstance(assessment, dict):
        for og in assessment.get("osservazioni_generiche") or []:
            s = str(og or "").strip()
            if not s or len(s) < 20:
                continue
            if _RX_PEGGIOR.search(s):
                _dedupe_push(quadro.peggiorati, s)
            elif _RX_MIGLIOR.search(s):
                _dedupe_push(quadro.migliorati, s)
            if not quadro.aggancio_temporale and _RX_EVO_MARCATORE.search(s):
                quadro.aggancio_temporale = _voce_paziente_delta(s)

    if not quadro.aggancio_temporale and quadro.trend not in ("stabile", ""):
        trend_it = {
            "miglioramento": "un miglioramento rispetto alla seduta precedente",
            "peggioramento": "un peggioramento rispetto alla seduta precedente",
            "misto": "un andamento misto rispetto alla seduta precedente",
        }.get(quadro.trend, "")
        if trend_it:
            quadro.aggancio_temporale = _ensure_dot(f"Riferisce {trend_it}")

    return quadro


def _subsumed_by_text(nucleo: str, container: str) -> bool:
    n = _norm_key(nucleo)
    c = _norm_key(container)
    if not n or not c:
        return False
    if n in c or c in n:
        return True
    try:
        from core.sintomi_riferiti_evolutiva import _near_dup

        return _near_dup(nucleo, container)
    except Exception:
        return False


def _pulisci_nucleo_clinico(line: str) -> str:
    s = re.sub(r"\s+", " ", str(line or "").strip()).rstrip(".")
    s = re.sub(r"(?i)^(?:riferisce|il\s+paziente\s+riferisce)\s+", "", s)
    s = re.sub(
        r"(?i)^(?:rispetto\s+(?:alla\s+)?(?:scorsa|ultima|precedente)\s+seduta,?\s*)+",
        "",
        s,
    )
    s = re.sub(r"(?i)^(?:rispetto\s+(?:alla\s+)?seduta\s+precedente,?\s*)+", "", s)
    s = re.sub(r"(?i)^(?:nella\s+seduta\s+attuale,?\s*)+", "", s)
    s = re.sub(r"(?i)\brispetto\s+(?:alla\s+)?seduta\s+precedente\.?$", "", s).strip()
    s = re.sub(r"(?i)^persistenza\s+di\s+", "", s)
    s = re.sub(r"(?i)^persistono?\s+", "", s)
    s = re.sub(r"(?i)^riferisce\s+", "", s)
    return s.strip().rstrip(".")


def _dedupe_nuclei(lines: List[str]) -> List[str]:
    out: List[str] = []
    for raw in lines or []:
        s = _pulisci_nucleo_clinico(raw)
        if len(s) < 4:
            continue
        if any(_subsumed_by_text(s, x) for x in out):
            continue
        out = [x for x in out if not _subsumed_by_text(x, s)]
        out.append(s)
    return out


def _format_lista_italiana(items: List[str], *, ultima_con: str = "e") -> str:
    clean: List[str] = []
    for raw in items:
        s = _pulisci_nucleo_clinico(str(raw or ""))
        if not s:
            continue
        if s[0].isupper():
            s = s[0].lower() + s[1:]
        clean.append(s.rstrip("."))
    if not clean:
        return ""
    if len(clean) == 1:
        return clean[0]
    if len(clean) == 2:
        return f"{clean[0]} {ultima_con} {clean[1]}"
    return f"{', '.join(clean[:-1])} {ultima_con} {clean[-1]}"


def _prosa_da_nuclei_sintomo(items: List[str]) -> str:
    """Trasforma nuclei sintomatici in prosa scorrevole (no elenco meccanico)."""
    cleaned = [_pulisci_nucleo_clinico(x) for x in (items or [])]
    cleaned = [x for x in cleaned if x and len(x) >= 4]
    if not cleaned:
        return ""
    try:
        from core.sintomi_riferiti_evolutiva import _voce_e_sintomo_attuale

        cleaned = [x for x in cleaned if _voce_e_sintomo_attuale(x)]
    except Exception:
        pass
    if not cleaned:
        return ""
    try:
        from core.clinical_narrative_flow import (
            compose_motivo_lines_to_prose,
            normalizza_chiarezza_motivo,
        )

        prose = compose_motivo_lines_to_prose(cleaned)
        if not prose.strip():
            return _format_lista_italiana(cleaned)
        s = prose.rstrip(".")
        s = re.sub(r"(?i)^riferisce\s+(?:inoltre\s+)?", "", s).strip()
        s = normalizza_chiarezza_motivo(s) or s
        return s
    except Exception:
        return _format_lista_italiana(cleaned)


def _compone_testo_s_evolutivo(
    *,
    aggancio: str,
    migliora: List[str],
    peggiora: List[str],
    persist: List[str],
    nov: List[str],
    trend: str,
) -> str:
    """Narrazione S in follow-up: 1–2 frasi scorrevoli (delta + persistenze + novità)."""
    mig_n = _prosa_da_nuclei_sintomo(migliora)
    peg_n = _prosa_da_nuclei_sintomo(peggiora)
    pers_n = _prosa_da_nuclei_sintomo(persist)
    nov_n = _prosa_da_nuclei_sintomo(nov)

    frase = ""
    agg = (aggancio or "").strip().rstrip(".")
    if agg:
        if re.match(r"(?i)^riferisce\b", agg):
            frase = agg
        elif not _RX_FUORI_VOCE_S.search(agg):
            frase = f"Riferisce {agg[0].lower()}{agg[1:]}" if len(agg) > 1 else f"Riferisce {agg}"
    elif trend == "miglioramento" and (mig_n or not peg_n) and not nov_n and not peg_n:
        frase = "Riferisce un miglioramento rispetto alla seduta precedente"
    elif trend == "peggioramento" and (peg_n or not mig_n) and not nov_n:
        frase = "Riferisce un peggioramento rispetto alla seduta precedente"
    elif trend == "misto":
        frase = "Riferisce un andamento misto rispetto alla seduta precedente"

    delta_parts: List[str] = []
    if mig_n and mig_n.lower() not in frase.lower():
        delta_parts.append(mig_n if re.search(r"(?i)miglior", mig_n) else f"miglioramento di {mig_n}")
    if peg_n and peg_n.lower() not in frase.lower():
        delta_parts.append(peg_n if re.search(r"(?i)peggior", peg_n) else f"peggioramento di {peg_n}")

    if delta_parts:
        delta_txt = _format_lista_italiana(delta_parts, ultima_con=" e ")
        if frase:
            if re.search(r"(?i)(miglioramento|peggioramento|andamento|rispetto)", frase):
                if delta_txt.lower() not in frase.lower():
                    frase = f"{frase}, in particolare {delta_txt}"
            else:
                frase = f"{frase}, con {delta_txt}"
        else:
            frase = f"Rispetto alla seduta precedente, {delta_txt}"

    if pers_n and pers_n.lower() not in frase.lower():
        if not frase:
            frase = f"Riferisce ancora {pers_n}"
        elif re.search(r"(?i)(miglioramento|miglior)", frase):
            frase = f"{frase}, pur persistendo {pers_n}"
        elif re.search(r"(?i)(peggioramento|peggior)", frase):
            frase = f"{frase}, con {pers_n} ancora presente"
        elif trend == "stabile":
            frase = f"{frase}; restano {pers_n}"
        else:
            frase = f"{frase}, con persistenza di {pers_n}"

    if nov_n and nov_n.lower() not in frase.lower():
        if frase:
            frase = f"{frase}; segnala inoltre {nov_n}"
        else:
            frase = f"Riferisce {nov_n[0].lower()}{nov_n[1:]}" if nov_n else ""

    if not frase:
        return ""

    if not re.match(r"(?i)^(riferisce|rispetto)", frase.strip()):
        frase = f"Riferisce {frase[0].lower()}{frase[1:]}" if frase else frase

    try:
        from core.clinical_narrative_flow import normalizza_chiarezza_motivo, smooth_continuous_prose

        frase = normalizza_chiarezza_motivo(frase)
        frase = smooth_continuous_prose(frase)
    except Exception:
        pass

    return _rifinisci_italiano_clinico(frase)


def _frase_delta_evolutivo(tipo: str, items: List[str]) -> str:
    """Evita «miglioramento di miglioramento…» e frasi piano/anamnesi."""
    clean: List[str] = []
    for raw in items:
        s = _sanifica_riga_quadro(raw)
        if not s:
            continue
        if tipo == "migliorati" and re.match(r"(?i)^miglior", s):
            clean.append(s)
        elif tipo == "peggiorati" and re.match(r"(?i)^peggior", s):
            clean.append(s)
        elif tipo == "migliorati":
            clean.append(f"miglioramento di {s}")
        elif tipo == "peggiorati":
            clean.append(f"peggioramento di {s}")
    if not clean:
        return ""
    if len(clean) == 1:
        return clean[0]
    return _format_lista_italiana(clean)


def _rifinisci_italiano_clinico(testo: str) -> str:
    s = re.sub(r"\s+", " ", str(testo or "").strip())
    if not s:
        return ""
    s = re.sub(r"(?i)\briferisce\s+riferisce\b", "riferisce", s)
    try:
        from core.assessment_motivo_seduta import (
            normalizza_prosa_s_motivo_vs_followup,
            risistema_esposizione_motivo_consulto,
        )

        s = normalizza_prosa_s_motivo_vs_followup(s)
        s = risistema_esposizione_motivo_consulto(s)
    except Exception:
        pass
    s = re.sub(r"(?i)\bsegnala\s+inoltre\s+", "", s)
    s = re.sub(r"(?i)\briferisce\s+inoltre\s+", "", s)
    s = re.sub(r"(?i)\bpermangono\s+permangono\b", "permangono", s)
    s = re.sub(r"(?i)\bsegnala\s+inoltre\s+segnala\b", "segnala inoltre", s)
    s = re.sub(r"(?i)(rispetto\s+(?:alla\s+)?seduta\s+precedente,?\s*){2,}", "Rispetto alla seduta precedente, ", s)
    for rx, repl in _ORTO_RIFINITURA_S:
        s = rx.sub(repl, s)
    s = re.sub(r"\s+,", ",", s)
    s = re.sub(r",\s*,", ", ", s)
    s = re.sub(r"\.\s*\.", ".", s)
    s = re.sub(r";\s*;", ";", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    s = re.sub(r"^\)\s*", "", s)
    if s and s[0].islower():
        s = s[0].upper() + s[1:]
    try:
        from core.sintomi_riferiti_evolutiva import _applica_linguaggio_professionale_s

        s = _applica_linguaggio_professionale_s(s)
    except Exception:
        pass
    return _ensure_dot(s.rstrip("."))


def _clausola_clinica_ammissibile(clause: str) -> str:
    c = _pulisci_nucleo_clinico(clause)
    c = re.sub(r"(?i)^(?:con\s+)?persistenza\s+di\s+", "", c)
    c = re.sub(r"(?i)^con\s+", "", c)
    if len(c) < 8:
        return ""
    if _RX_FUORI_VOCE_S.search(c):
        return ""
    if _RX_META_TRAUMA_CLAUSOLA.search(c):
        return ""
    try:
        from core.sintomi_riferiti_evolutiva import _RX_EVO_JUNK_S

        if _RX_EVO_JUNK_S.search(c):
            return ""
    except Exception:
        pass
    return c


def _estrai_clausole_cliniche(testo: str) -> List[str]:
    out: List[str] = []
    for chunk in re.split(r"[;.!?]\s+", str(testo or "")):
        chunk = chunk.strip().lstrip("(").rstrip(")")
        if not chunk:
            continue
        if _RX_META_TRAUMA_PREFIX.search(chunk):
            continue
        subclauses = re.split(r",\s+", chunk) if "," in chunk else [chunk]
        for clause in subclauses:
            c = _clausola_clinica_ammissibile(clause)
            if c:
                out.append(c)
    return _dedupe_nuclei(out)


def _compatta_aggancio_breve(testo: str, *, max_len: int = 120) -> str:
    # Non richiamare _sanifica_riga_quadro sul testo intero: ricorsione infinita su dump lunghi.
    s = _pulisci_nucleo_clinico(testo)
    if not s:
        return ""
    if len(s) <= max_len and ";" not in s and not _RX_FUORI_VOCE_S.search(s):
        return s
    clausole = _estrai_clausole_cliniche(s)
    if clausole:
        return clausole[0][:max_len]
    for chunk in re.split(
        r"[;.!?]\s+|,\s+(?=con\s+(?:persistenza|miglioramento|peggioramento|l['\u2019]obiettivo))",
        s,
    ):
        c = _pulisci_nucleo_clinico(chunk)
        if len(c) >= 12 and not _RX_FUORI_VOCE_S.search(c):
            return c[:max_len]
    return s[:max_len]


def depura_prosa_s_finale(testo: str) -> str:
    """
    Pulizia finale di ``descrizione_sintomi`` (meta-incipit, piano, ortografia).
    """
    s = _RX_META_TRAUMA_PREFIX.sub("", str(testo or "").strip())
    try:
        from core.soap_prosa_referto import ripara_prosa_descrizione_sintomi

        s = ripara_prosa_descrizione_sintomi(s)
    except Exception:
        pass
    try:
        from core.sintomi_riferiti_narrativa import depura_meta_incipit_sintomi

        s = depura_meta_incipit_sintomi(s)
    except Exception:
        pass
    s = re.sub(r"^\)\s*", "", s).strip()
    s = re.sub(r"(?is)^(?:;\s*)?di\s+seguito\s+i\s+sintomi\s+riferiti[^.]*\)\s*", "", s).strip()
    if not s:
        return ""

    frasi: List[str] = []
    for sent in re.split(r"(?<=[.!?])\s+", s):
        chunk = sent.strip().lstrip("(").rstrip(")")
        if len(chunk) < 10:
            continue
        if re.match(r"(?i)^permangono\s+paziente\s+con\s+anamnesi", chunk):
            continue
        if _RX_META_TRAUMA_PREFIX.search(chunk):
            continue

        if _RX_FUORI_VOCE_S.search(chunk) or re.search(
            r"(?i)^riferisce\s+paziente\s+in\s+follow-up",
            chunk,
        ):
            clausole = _estrai_clausole_cliniche(chunk)
            if clausole:
                frasi.append(_format_lista_italiana(clausole, ultima_con="e"))
            continue

        try:
            from core.sintomi_riferiti_evolutiva import _RX_EVO_JUNK_S

            if _RX_EVO_JUNK_S.search(chunk):
                clausole = _estrai_clausole_cliniche(chunk)
                if clausole:
                    frasi.append(_format_lista_italiana(clausole, ultima_con="e"))
                continue
        except Exception:
            pass
        frasi.append(chunk)

    if not frasi:
        clausole = _estrai_clausole_cliniche(s)
        if clausole:
            frasi = [_format_lista_italiana(clausole, ultima_con="e")]

    if not frasi:
        return ""

    if len(frasi) == 1:
        out = frasi[0]
    else:
        joined = ". ".join(f.rstrip(".") for f in frasi if f)
        try:
            from core.clinical_narrative_flow import smooth_continuous_prose

            out = smooth_continuous_prose(joined)
        except Exception:
            out = joined

    out = _rifinisci_italiano_clinico(out)
    out = re.sub(r"(?i)^riferisce\s*,\s*", "Riferisce ", out)
    try:
        from core.assessment_motivo_seduta import normalizza_prosa_s_motivo_vs_followup

        out = normalizza_prosa_s_motivo_vs_followup(out)
    except Exception:
        pass
    return out.strip()


def compila_narrazione_s_compatta(
    quadro: QuadroEvolutivoSeduta,
    stato: List[str],
    evo: List[str],
    novita: List[str],
) -> str:
    """
    Prosa S senza ripetizioni: un aggancio temporale, persistenze e novità distinte.
    Fonte primaria: ``quadro`` (non i blocchi grezzi del motore legacy).
    """
    aggancio = _compatta_aggancio_breve(quadro.aggancio_temporale)
    migliora = _dedupe_nuclei(quadro.migliorati)[:_MAX_DELTA_S]
    peggiora = _dedupe_nuclei(quadro.peggiorati)[:_MAX_DELTA_S]
    persist = _dedupe_nuclei(quadro.persistenze)[:_MAX_PERSISTENZE_S]
    try:
        from core.sintomi_riferiti_evolutiva import _voce_e_sintomo_attuale

        persist = [p for p in persist if _voce_e_sintomo_attuale(p)]
    except Exception:
        pass
    nov = _dedupe_nuclei(quadro.novita)[:_MAX_DELTA_S]

    if not (aggancio or migliora or peggiora or persist or nov):
        persist = _dedupe_nuclei(stato)[:_MAX_PERSISTENZE_S]
        nov = _dedupe_nuclei(novita)[:_MAX_DELTA_S]
        for raw in evo[:2]:
            s = _pulisci_nucleo_clinico(raw)
            if not s:
                continue
            if _RX_MIGLIOR.search(s):
                migliora.append(s)
            elif _RX_PEGGIOR.search(s):
                peggiora.append(s)
            elif not aggancio:
                aggancio = s

    blob_agg = aggancio.lower()
    migliora = [m for m in migliora if not _subsumed_by_text(m, blob_agg)][: _MAX_DELTA_S]
    peggiora = [p for p in peggiora if not _subsumed_by_text(p, blob_agg)][: _MAX_DELTA_S]
    persist = [
        p
        for p in persist
        if not _subsumed_by_text(p, blob_agg + " " + " ".join(migliora + peggiora))
    ][: _MAX_PERSISTENZE_S]

    if quadro.tipo_seduta == "manutenzione_preventiva":
        blocchi = _dedupe_nuclei([aggancio] + migliora + peggiora + persist + nov)
        if blocchi:
            prosa = _prosa_da_nuclei_sintomo(blocchi[:6])
            if prosa:
                testo = f"Riferisce {prosa[0].lower()}{prosa[1:]}" if not re.match(r"(?i)^riferisce", prosa) else prosa
            else:
                testo = f"Riferisce {_format_lista_italiana(blocchi[:6], ultima_con='e')}"
            testo = depura_prosa_s_finale(_rifinisci_italiano_clinico(testo))
            if len(testo) >= 80:
                return testo
        # Manutenzione con delta/novità ricchi: usa la stessa prosa evolutiva del follow-up.
        testo = _compone_testo_s_evolutivo(
            aggancio=aggancio,
            migliora=migliora,
            peggiora=peggiora,
            persist=persist,
            nov=nov,
            trend=str(quadro.trend or "stabile"),
        )
        if testo.strip():
            return depura_prosa_s_finale(testo)
        return testo

    testo = _compone_testo_s_evolutivo(
        aggancio=aggancio,
        migliora=migliora,
        peggiora=peggiora,
        persist=persist,
        nov=nov,
        trend=str(quadro.trend or "stabile"),
    )
    if not testo:
        return ""
    return depura_prosa_s_finale(testo)


def compila_narrazione_o_evolutiva(
    quadro: QuadroEvolutivoSeduta,
    *,
    nuovi_reperti: Optional[List[str]] = None,
) -> tuple[str, str]:
    """
    Ritorna (confronto_evolutivo, reperti_seduta) in italiano clinico corretto.
    """
    trend_frasi = {
        "miglioramento": "andamento obiettivo-sintomatologico in miglioramento",
        "peggioramento": "andamento obiettivo-sintomatologico in peggioramento",
        "misto": "andamento misto",
        "stabile": "andamento sostanzialmente stabile",
    }
    evo_parts: List[str] = []
    base = trend_frasi.get(quadro.trend or "stabile", trend_frasi["stabile"])
    if quadro.migliorati or quadro.peggiorati or quadro.trend != "stabile":
        evo_parts.append(base)

    mig = _dedupe_nuclei(quadro.migliorati)[:3]
    peg = _dedupe_nuclei(quadro.peggiorati)[:3]
    if mig:
        evo_parts.append(f"miglioramento di {_format_lista_italiana(mig)}")
    if peg:
        evo_parts.append(f"peggioramento di {_format_lista_italiana(peg)}")
    if quadro.efficacia_terapia:
        eff = _pulisci_nucleo_clinico(quadro.efficacia_terapia)
        if eff and eff.lower() not in " ".join(evo_parts).lower():
            evo_parts.append(eff)

    confronto = ""
    if evo_parts:
        confronto = _rifinisci_italiano_clinico(
            "Rispetto alla seduta precedente si registra " + "; ".join(evo_parts)
        )

    reperti = _dedupe_nuclei(list(nuovi_reperti or []) + list(quadro.reperti_seduta or []))[:6]
    reperti_txt = ""
    if reperti:
        reperti_txt = _rifinisci_italiano_clinico(
            f"All'esame odierno: {_format_lista_italiana(reperti, ultima_con='e')}"
        )

    return confronto, reperti_txt


def _integra_evolutivo_in_objective(
    obj: Dict[str, Any],
    *,
    confronto: str,
    reperti: str,
) -> None:
    """Scrive il confronto evolutivo in segni_clinici e, se utile, in cima alle note d'esame."""
    if confronto.strip():
        obj["segni_clinici"] = confronto.strip()
    if reperti.strip():
        prev_sc = str(obj.get("segni_clinici") or "").strip()
        if prev_sc and reperti.lower() not in prev_sc.lower():
            obj["segni_clinici"] = f"{prev_sc.rstrip('.')}. {reperti}".strip()
        elif not prev_sc:
            obj["segni_clinici"] = reperti.strip()

    if not confronto.strip():
        return

    obs_raw = obj.get("osservazioni_esame")
    if isinstance(obs_raw, str):
        obs_list = [x.strip() for x in obs_raw.replace("\r\n", "\n").split("\n") if x.strip()]
    elif isinstance(obs_raw, list):
        obs_list = [str(x).strip() for x in obs_raw if str(x).strip()]
    else:
        obs_list = []

    evo_key = confronto.lower()[:50]
    if not any(evo_key in str(x).lower() for x in obs_list):
        obs_list.insert(0, confronto.rstrip("."))
    obj["osservazioni_esame"] = obs_list


def arricchisci_blocchi_s_da_quadro(
    stato: List[str],
    evo: List[str],
    novita: List[str],
    quadro: QuadroEvolutivoSeduta,
) -> tuple[List[str], List[str], List[str]]:
    """Non duplica il quadro nei blocchi: il quadro guida la prosa compatta."""
    return list(stato or []), list(evo or []), list(novita or [])


def compila_prosa_s_da_quadro(
    quadro: QuadroEvolutivoSeduta,
    stato: List[str],
    evo: List[str],
    novita: List[str],
) -> str:
    """
    Prosa S con ordine clinico evolutivo (S-O-EVOL-02 / 06).
    Follow-up: delta → persistenze → novità.
    """
    try:
        from core.sintomi_riferiti_evolutiva import (
            _applica_linguaggio_professionale_s,
            _compila_prosa_evolutiva_ordinata,
            _ensure_dot as _ed,
            _normalizza_riga_prosa,
            _unifica_aggancio_evoluzione,
        )
    except Exception:
        return _compila_prosa_s_fallback(quadro, stato, evo, novita)

    def norm_pool(pool: List[str]) -> List[str]:
        return [_ed(_normalizza_riga_prosa(x)) for x in pool if _normalizza_riga_prosa(x)]

    stato_n = norm_pool(stato)
    evo_n = norm_pool(evo)
    nov_n = norm_pool(novita)

    paragrafi: List[str] = []

    if quadro.tipo_seduta == "nuova_valutazione" and nov_n:
        paragrafi.extend(nov_n[:2])
        if evo_n:
            blob = _unifica_aggancio_evoluzione(evo_n)
            if blob:
                paragrafi.append(blob)
        if stato_n:
            paragrafi.append(_frase_stato_persistente(stato_n))
        return _applica_linguaggio_professionale_s(" ".join(paragrafi))

    if quadro.tipo_seduta == "manutenzione_preventiva":
        for block in (evo_n, stato_n, nov_n):
            paragrafi.extend(block)
        blob = " ".join(paragrafi)
        return _applica_linguaggio_professionale_s(re.sub(r"\s{2,}", " ", blob).strip())

    # Follow-up / default: delta → persistenze → novità
    if evo_n:
        blob = _unifica_aggancio_evoluzione(evo_n)
        if blob:
            paragrafi.append(blob)
    if stato_n:
        try:
            from core.sintomi_riferiti_evolutiva import _frase_stato_persistente

            paragrafi.append(_frase_stato_persistente(stato_n))
        except Exception:
            corpo = "; ".join(s.rstrip(".") for s in stato_n)
            paragrafi.append(_ed(f"Riferisce ancora {corpo}"))
    if nov_n:
        if len(nov_n) == 1:
            paragrafi.append(nov_n[0])
        else:
            paragrafi.append(_ed("; ".join(s.rstrip(".") for s in nov_n)))

    if not paragrafi:
        return _compila_prosa_evolutiva_ordinata(stato, evo, novita)

    blob = re.sub(r"\s{2,}", " ", " ".join(paragrafi)).strip()
    blob = re.sub(r"\.\s*\.", ".", blob)
    return _applica_linguaggio_professionale_s(blob)


def _compila_prosa_s_fallback(
    quadro: QuadroEvolutivoSeduta,
    stato: List[str],
    evo: List[str],
    novita: List[str],
) -> str:
    parts: List[str] = []
    if quadro.aggancio_temporale:
        parts.append(quadro.aggancio_temporale)
    parts.extend(_voce_paziente_delta(x) for x in quadro.migliorati + quadro.peggiorati)
    if stato:
        parts.append(_ensure_dot(f"Riferisce persistenza di: {'; '.join(stato)}"))
    parts.extend(novita)
    return " ".join(p for p in parts if p).strip()


def compila_segni_clinici_da_quadro(
    quadro: QuadroEvolutivoSeduta,
    *,
    nuovi_reperti: Optional[List[str]] = None,
) -> str:
    """Prosa O: confronto evolutivo + reperti odierni."""
    confronto, reperti = compila_narrazione_o_evolutiva(quadro, nuovi_reperti=nuovi_reperti)
    if confronto and reperti:
        return f"{confronto.rstrip('.')}. {reperti}"
    return confronto or reperti or ""


def _applica_narrazione_evolutiva_objective(
    soap: Dict[str, Any],
    quadro: QuadroEvolutivoSeduta,
    estr: Dict[str, Any],
) -> None:
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    obj = dict(obj or {})
    nuovi: List[str] = []
    try:
        from core.soap_compila_da_step1 import _reperti_to_osservazioni_list
        from core.step1_soap_bozza_evolutiva import _bullet_list_to_text

        nuovi = _reperti_to_osservazioni_list(
            _bullet_list_to_text(estr.get("reperti_obiettivi_terapista") or [])
        )
    except Exception:
        pass

    confronto, reperti = compila_narrazione_o_evolutiva(quadro, nuovi_reperti=nuovi)
    if confronto or reperti:
        _integra_evolutivo_in_objective(obj, confronto=confronto, reperti=reperti)
    soap["objective"] = obj


def riapplica_narrazione_evolutiva_post_polish(
    soap: Dict[str, Any],
    step1_parsed: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Ripristina S/O evolutivi dopo polish/invariants (ultima parola sul testo mostrato)."""
    if not isinstance(soap, dict) or not isinstance(step1_parsed, dict):
        return soap or {}
    if not isinstance(step1_parsed.get("estratto_strutturato"), dict):
        return soap
    try:
        from core.soap_subjective_evolutiva import is_seduta_evolutiva_soap

        if not is_seduta_evolutiva_soap(soap, step1_parsed):
            return soap
    except Exception:
        pass
    evo_block = soap.get("analisi_evolutiva")
    if not isinstance(evo_block, dict):
        try:
            from core.step1_evolutivo import build_analisi_evolutiva_from_step1

            evo_block = build_analisi_evolutiva_from_step1(step1_parsed)
        except Exception:
            evo_block = {}
    return applica_coerenza_evolutiva_s_o(soap, step1_parsed, evo_block, previous_soap=None)


def _depura_etichette_dominio_prosa(testo: str) -> str:
    s = re.sub(r"\s+", " ", str(testo or "").strip())
    if not s:
        return ""
    s = re.sub(
        r"(?i)\b(?:lombare|ginocchio|piede|cervicale|spalla|anca(?:\s+e\s+coscia)?)\s*:\s*",
        "",
        s,
    )
    s = re.sub(r"(?i)\s*;\s*come\s+motivo\s+di\s+consulto\s+riferisce\s+", "; riferisce ", s)
    s = re.sub(r"(?i)^come\s+motivo\s+di\s+consulto\s+riferisce\s+", "Riferisce ", s)
    s = re.sub(
        r"(?i)\bnovit[aà]\s+di\s+questa\s+seduta\s*:\s*",
        "Segnala inoltre ",
        s,
    )
    return re.sub(r"\s{2,}", " ", s).strip()


def _prosa_s_garbled(testo: str) -> bool:
    s = str(testo or "").strip()
    if len(s) < 40:
        return True
    if _RX_DOMINIO_LABEL_S.search(s):
        return True
    if _RX_BASELINE_PRIMA_VISITA.search(s):
        return True
    if re.search(r"(?i)\bsensazione\s+di\s*\.\s*$", s):
        return True
    if re.search(r"(?i)\bcome\s+motivo\s+di\s+consulto\b", s):
        return True
    if re.search(r"(?i)\bnovit[aà]\s+di\s+questa\s+seduta\b", s):
        return True
    return False


def _prosa_s_da_problemi_clinici(assessment: Optional[Dict[str, Any]]) -> str:
    """Fallback: problemi attuali già validati in A (stessa fonte di codici/ipotesi)."""
    if not isinstance(assessment, dict):
        return ""
    righe: List[str] = []
    for p in assessment.get("problemi_clinici") or []:
        if not isinstance(p, dict):
            continue
        if str(p.get("tipo") or "").strip().lower() not in ("attuale", "acute", "acuto"):
            continue
        desc = str(p.get("descrizione") or "").strip()
        if len(desc) < 24 or _prosa_s_garbled(desc):
            continue
        if not _riga_sintomo_attuale_ammissibile(desc):
            continue
        righe.append(desc.rstrip("."))
    if not righe:
        return ""
    try:
        from core.clinical_narrative_flow import compose_motivo_lines_to_prose

        prosa = compose_motivo_lines_to_prose(righe[:4])
        if prosa and len(prosa) >= 40:
            if not re.match(r"(?i)^riferisce", prosa.strip()):
                prosa = f"Riferisce {prosa[0].lower()}{prosa[1:]}" if prosa else prosa
            return prosa.strip()
    except Exception:
        pass
    joined = ". ".join(righe[:3])
    if not re.match(r"(?i)^riferisce", joined):
        joined = f"Riferisce {joined[0].lower()}{joined[1:]}" if joined else joined
    return joined.strip()


def compila_descrizione_sintomi_coerente(
    step1_parsed: Dict[str, Any],
    evo_block: Optional[Dict[str, Any]],
    *,
    righe: Optional[List[str]] = None,
    estr: Optional[Dict[str, Any]] = None,
    motivo_precedente: str = "",
    previous_soap: Optional[Dict[str, Any]] = None,
    assessment: Optional[Dict[str, Any]] = None,
) -> str:
    """Ricompone S dal quadro evolutivo (senza pipeline legacy a blocchi)."""
    if isinstance(step1_parsed, dict) and int(step1_parsed.get("_compila_s_depth") or 0) >= 3:
        return ""
    _ = righe, motivo_precedente
    estr_work = estr if isinstance(estr, dict) else step1_parsed.get("estratto_strutturato")
    if not isinstance(estr_work, dict):
        estr_work = {}

    ass_work = assessment
    if ass_work is None and isinstance(previous_soap, dict):
        ass_work = previous_soap.get("assessment")

    quadro = build_quadro_evolutivo_seduta(
        step1_parsed,
        evo_block,
        previous_soap=previous_soap,
        estr=estr_work,
        assessment=ass_work if isinstance(ass_work, dict) else None,
    )
    out = depura_prosa_s_finale(compila_narrazione_s_compatta(quadro, [], [], []))
    out = _depura_etichette_dominio_prosa(out)
    need_polish = _prosa_s_garbled(out) or len(out) < 80
    if need_polish:
        fallback = _prosa_s_da_problemi_clinici(ass_work if isinstance(ass_work, dict) else None)
        if fallback.strip():
            out = depura_prosa_s_finale(_depura_etichette_dominio_prosa(fallback))
            need_polish = _prosa_s_garbled(out) or len(out) < 80
    try:
        from core.soap_subjective_evolutiva import rimuovi_meta_iter_da_sintomi

        out = rimuovi_meta_iter_da_sintomi(out)
    except Exception:
        pass
    if need_polish:
        try:
            from core.clinical_narrative_flow import finalizza_prosa_descrizione_sintomi

            out = finalizza_prosa_descrizione_sintomi(
                out,
                step1_parsed=step1_parsed,
                allow_ricompila_da_step1=False,
            )
        except Exception:
            pass
        try:
            from core.sintomi_riferiti_evolutiva import arricchisci_s_da_cmr_rappresentazione

            out = arricchisci_s_da_cmr_rappresentazione(out, step1_parsed)
        except Exception:
            pass
    try:
        from core.lateralita_chiarimenti_anamnesi import depura_lateralita_in_prosa_s

        transcript = str(
            step1_parsed.get("_testo_colloquio_per_tipo")
            or step1_parsed.get("testo_sorgente")
            or ""
        )
        out = depura_lateralita_in_prosa_s(out, step1_parsed, transcript=transcript)
    except Exception:
        pass
    if need_polish:
        try:
            from core.assessment_motivo_seduta import ripulisci_abuso_motivo_consulto

            out = ripulisci_abuso_motivo_consulto(out) or out
        except Exception:
            pass
    out = _depura_etichette_dominio_prosa(out)
    if _prosa_s_garbled(out):
        fallback = _prosa_s_da_problemi_clinici(ass_work if isinstance(ass_work, dict) else None)
        if fallback.strip():
            out = depura_prosa_s_finale(_depura_etichette_dominio_prosa(fallback))
    try:
        from core.soap_subjective_evolutiva import rimuovi_meta_iter_da_sintomi

        out = rimuovi_meta_iter_da_sintomi(out)
    except Exception:
        pass
    return out


def applica_coerenza_evolutiva_s_o(
    soap: Dict[str, Any],
    step1_parsed: Dict[str, Any],
    evo_block: Optional[Dict[str, Any]],
    *,
    previous_soap: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Allinea ``subjective.descrizione_sintomi`` e ``objective.segni_clinici``
    al quadro evolutivo condiviso.
    """
    if not isinstance(soap, dict) or not isinstance(step1_parsed, dict):
        return soap or {}

    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return soap

    quadro = build_quadro_evolutivo_seduta(
        step1_parsed,
        evo_block,
        previous_soap=previous_soap,
        estr=estr,
        assessment=soap.get("assessment") if isinstance(soap.get("assessment"), dict) else None,
    )
    if not (
        quadro.trend
        or quadro.migliorati
        or quadro.peggiorati
        or quadro.persistenze
        or quadro.novita
        or quadro.aggancio_temporale
        or quadro.reperti_seduta
    ):
        return soap

    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    sub = dict(sub or {})
    motivo_prev = str(
        step1_parsed.get("_motivo_seduta_precedente_archivio")
        or step1_parsed.get("_motivo_precedente_soap")
        or ""
    ).strip()
    if not motivo_prev and isinstance(previous_soap, dict):
        try:
            from core.seduta_percorso_clinico import archivio_motivo_da_soap_precedente

            motivo_prev = archivio_motivo_da_soap_precedente(previous_soap) or ""
        except Exception:
            pass

    nuova_s = compila_descrizione_sintomi_coerente(
        step1_parsed,
        evo_block,
        estr=estr,
        motivo_precedente=motivo_prev,
        previous_soap=previous_soap,
        assessment=soap.get("assessment") if isinstance(soap.get("assessment"), dict) else None,
    )
    if nuova_s.strip():
        try:
            from core.clinical_narrative_flow import finalizza_prosa_descrizione_sintomi

            sub["descrizione_sintomi"] = finalizza_prosa_descrizione_sintomi(
                nuova_s.strip(),
                step1_parsed=step1_parsed,
                allow_ricompila_da_step1=False,
            )
        except Exception:
            sub["descrizione_sintomi"] = depura_prosa_s_finale(nuova_s.strip())
    soap["subjective"] = sub

    _applica_narrazione_evolutiva_objective(soap, quadro, estr)

    return soap
