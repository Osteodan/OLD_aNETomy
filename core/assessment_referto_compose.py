# -*- coding: utf-8 -*-
"""
Assessment (A) — composizione referto allineata al protocollo ricerca (Fase 2).

A è il ponte S/O → P: sintesi analitica, non elenco sintomi né dump anamnesi.
``problemi_clinici`` resta allineato ai codici (``problema_n`` longitudinale);
questo modulo assegna priorità 1/2/3, pulisce descrizioni baseline e arricchisce
CMR / ipotesi per il referto.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

PRIORITA_MOTIVO_ATTUALE = 1
PRIORITA_PREGRESSO_RILEVANTE = 2
PRIORITA_ANAMNESI_SECONDARIA = 3

_MAX_PROBLEMI_P1 = 6
_MAX_PROBLEMI_P2 = 4
_MAX_PROBLEMI_P3 = 4

# Sintesi interpretativa: usa il CMR per intero fino a questo tetto; oltre, tronca a parola.
_MAX_SINTESI_RAPP_CMR = 900
_MAX_OSSERVAZIONE_CMR = 500

# Label UI / LLM → int priorità referto (1=alta/motivo, 2=media/pregresso, 3=bassa/anamnesi).
_PRIORITA_LABEL_TO_INT = {
    "1": PRIORITA_MOTIVO_ATTUALE,
    "alta": PRIORITA_MOTIVO_ATTUALE,
    "high": PRIORITA_MOTIVO_ATTUALE,
    "urgente": PRIORITA_MOTIVO_ATTUALE,
    "urgent": PRIORITA_MOTIVO_ATTUALE,
    "p1": PRIORITA_MOTIVO_ATTUALE,
    "motivo": PRIORITA_MOTIVO_ATTUALE,
    "2": PRIORITA_PREGRESSO_RILEVANTE,
    "media": PRIORITA_PREGRESSO_RILEVANTE,
    "medium": PRIORITA_PREGRESSO_RILEVANTE,
    "moderata": PRIORITA_PREGRESSO_RILEVANTE,
    "p2": PRIORITA_PREGRESSO_RILEVANTE,
    "3": PRIORITA_ANAMNESI_SECONDARIA,
    "bassa": PRIORITA_ANAMNESI_SECONDARIA,
    "low": PRIORITA_ANAMNESI_SECONDARIA,
    "p3": PRIORITA_ANAMNESI_SECONDARIA,
}


def coerce_priorita_int(
    raw: Any, *, default: int = PRIORITA_ANAMNESI_SECONDARIA
) -> int:
    """Normalizza ``priorita`` a 1/2/3; accetta int, digit string, Alta/Media/Bassa."""
    if raw is None or raw == "":
        return int(default)
    if isinstance(raw, bool):
        return int(default)
    if isinstance(raw, int):
        if raw in (
            PRIORITA_MOTIVO_ATTUALE,
            PRIORITA_PREGRESSO_RILEVANTE,
            PRIORITA_ANAMNESI_SECONDARIA,
        ):
            return raw
        return int(default)
    if isinstance(raw, float):
        try:
            return coerce_priorita_int(int(raw), default=default)
        except Exception:
            return int(default)
    s = str(raw).strip().lower()
    if not s:
        return int(default)
    mapped = _PRIORITA_LABEL_TO_INT.get(s)
    if mapped is not None:
        return mapped
    # Prefissi / frasi: "Alta priorità", "priorità media"
    for key, val in (
        ("urgent", PRIORITA_MOTIVO_ATTUALE),
        ("alta", PRIORITA_MOTIVO_ATTUALE),
        ("high", PRIORITA_MOTIVO_ATTUALE),
        ("media", PRIORITA_PREGRESSO_RILEVANTE),
        ("medium", PRIORITA_PREGRESSO_RILEVANTE),
        ("bassa", PRIORITA_ANAMNESI_SECONDARIA),
        ("low", PRIORITA_ANAMNESI_SECONDARIA),
    ):
        if key in s:
            return val
    try:
        n = int(float(s))
        return coerce_priorita_int(n, default=default)
    except Exception:
        return int(default)


def _tronca_a_parola(s: str, n: int) -> str:
    """Tronca a ``n`` caratteri senza spezzare l'ultima parola."""
    s = str(s or "").strip()
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0].strip(" -–—:;,.")
    return (cut + "…") if cut else s[:n].strip()


def _lead_sintesi_da_rapp(rapp: str) -> str:
    """Testo di apertura sintesi da ``rappresentazione_del_problema`` (CMR)."""
    s = str(rapp or "").strip()
    if not s:
        return ""
    lead = _tronca_a_parola(s, _MAX_SINTESI_RAPP_CMR)
    if lead and not lead.endswith((".", "!", "?", "…")):
        lead += "."
    return lead


_RX_BASELINE_AUTO = re.compile(
    r"(?i)(?:"
    r"riporto\s+deterministico\s+da\s+anamnesi|"
    r"prima\s+documentazione\s+in\s+seduta"
    r")"
)
_RX_P2_IMPATTO = re.compile(
    r"(?i)(?:"
    r"coxartros|protesi\s+(?:d[''])?anca|artroplast|"
    r"trauma\s+cran|commozion|ematoma\s+intr|frattura.*(?:omero|polso|scafoide|naso)|"
    r"epicondilit|distacco\s+tendin|masticator|trigemin|atm\b|"
    r"incidente\s+(?:in\s+)?moto|cranio.?facci"
    r")"
)
_RX_ANAMNESI_IN_IPOTESI = re.compile(
    r"(?i)(?:"
    r"ipertension|colesterol|diabete|psa\b|cardioaspir|statine|"
    r"assume\s+farmaci|anamnesi\s+patologica"
    r")"
)

_FONTI_BASELINE_AUTO = frozenset(
    {
        "baseline_master",
        "prima_seduta_anamnesi",
        "core_anamnesi_primo_colloquio",
    }
)

_SISTEMI_ORDINE = (
    "Cefalico-cervicale / ATM",
    "Assiale (dorsale-lombare-sacrale)",
    "Pelvico-coxofemorale",
    "Periferico superiore",
    "Periferico inferiore",
    "Comorbidità / sistemico",
)

_RX_SISTEMA = (
    ("Cefalico-cervicale / ATM", re.compile(
        r"(?i)cervic|collo|atm|mandib|mastic|trigemin|cranio|occipit|faccial"
    )),
    ("Assiale (dorsale-lombare-sacrale)", re.compile(
        r"(?i)lomb|dors|rachide|sacro|torac|costo.?torac"
    )),
    ("Pelvico-coxofemorale", re.compile(
        r"(?i)anca|pelv|coxo.?fem|addomino.?pelvi"
    )),
    ("Periferico superiore", re.compile(
        r"(?i)spalla|gomito|polso|scapolo|palmare|omero"
    )),
    ("Periferico inferiore", re.compile(
        r"(?i)ginocchio|caviglia|podalico|crurale|tibio|gamba"
    )),
)


def _norm_fonte(c: Dict[str, Any]) -> str:
    return str(c.get("fonte_codifica") or "").strip().lower()


def _codici_per_problema_n(
    codici: List[Dict[str, Any]],
) -> Dict[Any, List[Dict[str, Any]]]:
    out: Dict[Any, List[Dict[str, Any]]] = {}
    for c in codici or []:
        if not isinstance(c, dict):
            continue
        pn = c.get("problema_n")
        if pn is None:
            continue
        out.setdefault(pn, []).append(c)
    return out


def _label_breve_da_codici(gruppo: List[Dict[str, Any]]) -> str:
    for c in gruppo or []:
        if not isinstance(c, dict):
            continue
        for k in ("condizione", "descrizione_codice", "condition"):
            v = str(c.get(k) or "").strip()
            if v and not _RX_BASELINE_AUTO.search(v):
                return v[:160]
    return ""


def pulisci_descrizione_problema(
    descrizione: str,
    codici_gruppo: Optional[List[Dict[str, Any]]] = None,
) -> str:
    d = str(descrizione or "").strip()
    if not d:
        return ""
    try:
        from core.codici_ui_etichette import motivo_consultazione_it

        for c in codici_gruppo or []:
            if isinstance(c, dict):
                pulito = motivo_consultazione_it(c)
                if pulito and len(pulito) >= 6:
                    d = pulito
                    break
        if not any(isinstance(c, dict) for c in (codici_gruppo or [])):
            from core.codici_ui_etichette import _pulisci_testo_disturbo

            d = _pulisci_testo_disturbo(d) or d
    except Exception:
        pass
    if _RX_BASELINE_AUTO.search(d):
        breve = _label_breve_da_codici(codici_gruppo or [])
        if breve:
            return breve
        d = re.sub(
            r"(?is)^(?:riporto\s+deterministico\s+da\s+anamnesi\s+remota|"
            r"prima\s+documentazione\s+in\s+seduta)[^:]*:\s*",
            "",
            d,
        ).strip()
    if "| O:" in d:
        head = d.split("| O:")[0].strip()
        if len(head) >= 12:
            try:
                from core.clinical_text_truncation import tronca_a_parola

                d = tronca_a_parola(head, 220, ellipsis=False)
            except Exception:
                d = head[:220].rsplit(" ", 1)[0].strip()
    try:
        from core.codici_ui_etichette import _pulisci_testo_disturbo

        d = _pulisci_testo_disturbo(d) or d
    except Exception:
        pass
    try:
        from core.clinical_text_truncation import tronca_a_parola

        return tronca_a_parola(d, 280, ellipsis=False)
    except Exception:
        return d[:280].rsplit(" ", 1)[0].strip() if len(d) > 280 else d


def assegna_priorita_clinica(
    problema: Dict[str, Any],
    codici_gruppo: Optional[List[Dict[str, Any]]] = None,
) -> int:
    """Priorità 1 = motivo attuale; 2 = pregresso rilevante; 3 = anamnesi secondaria."""
    if not isinstance(problema, dict):
        return PRIORITA_ANAMNESI_SECONDARIA
    if str(problema.get("tipo") or "").strip().lower() == "attuale":
        return PRIORITA_MOTIVO_ATTUALE

    desc = str(problema.get("descrizione") or "")
    blob = desc.lower()
    for c in codici_gruppo or []:
        if not isinstance(c, dict):
            continue
        blob += " " + str(c.get("condizione") or c.get("motivazione") or "").lower()
        if _norm_fonte(c) in _FONTI_BASELINE_AUTO and not _RX_P2_IMPATTO.search(blob):
            return PRIORITA_ANAMNESI_SECONDARIA

    if _RX_P2_IMPATTO.search(blob):
        return PRIORITA_PREGRESSO_RILEVANTE
    if _RX_BASELINE_AUTO.search(desc):
        return PRIORITA_ANAMNESI_SECONDARIA
    return PRIORITA_PREGRESSO_RILEVANTE


_RX_FILONE_SOLO_ANAMNESI = re.compile(
    r"(?i)\b("
    r"storia\s+di\s+intervento|da\s+anamnesi\s+patologica|"
    r"intervento\s+chirurgico\s+al|post[\s-]?chirurgic|"
    r"tiroidectom|carcinoma\s+tiroideo"
    r")\b"
)


def _demota_filoni_anamnesi_non_in_sintomi_oggi(
    problemi: List[Dict[str, Any]],
    step1_parsed: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Follow-up: filone «attuale» che è solo anamnesi/intervento e il cui distretto
    non compare nei sintomi di oggi → ``tipo=pregresso`` (non motivo P1).
    """
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return problemi
    sint_lines = [
        str(x).strip()
        for x in (estr.get("sintomi_attuali") or [])
        if str(x).strip()
    ]
    if not sint_lines:
        return problemi
    try:
        from core.step1_subjective_smistamento import filtra_righe_sintomi_no_dump

        sint_lines = filtra_righe_sintomi_no_dump(sint_lines)
    except Exception:
        pass
    dist_oggi: set[str] = set()
    try:
        from core.lateralita_chiarimenti_anamnesi import _distretti_nella_riga

        for ln in sint_lines:
            dist_oggi |= set(_distretti_nella_riga(ln))
    except Exception:
        return problemi
    if not dist_oggi:
        return problemi

    out: List[Dict[str, Any]] = []
    for p in problemi:
        if not isinstance(p, dict):
            continue
        row = dict(p)
        if str(row.get("tipo") or "").strip().lower() != "attuale":
            out.append(row)
            continue
        desc = str(row.get("descrizione") or "")
        if not _RX_FILONE_SOLO_ANAMNESI.search(desc):
            out.append(row)
            continue
        try:
            from core.lateralita_chiarimenti_anamnesi import _distretti_nella_riga

            dist_p = set(_distretti_nella_riga(desc))
        except Exception:
            dist_p = set()
        # Se il filone anamnestico non ha distretti nei sintomi odierni → pregresso.
        if dist_p and not (dist_p & dist_oggi):
            row["tipo"] = "pregresso"
            row["stato_evolutivo"] = "stabile"
        out.append(row)
    return out


def _arricchisci_da_cmr(assessment: Dict[str, Any], step1_parsed: Optional[Dict[str, Any]]) -> None:
    if not isinstance(assessment, dict) or not isinstance(step1_parsed, dict):
        return
    try:
        from core.cmr_supervisione import sintetizza_cmr_da_step1_parsed
        from core.soap_compila_da_step1 import _merge_cmr_in_assessment_plan

        step1_work = dict(step1_parsed)
        step1_work["clinical_medical_reasoning"] = sintetizza_cmr_da_step1_parsed(step1_parsed)
        plan_stub: Dict[str, Any] = {}
        _merge_cmr_in_assessment_plan(assessment, plan_stub, step1_work)
        cmr = step1_work.get("clinical_medical_reasoning")
    except Exception:
        cmr = step1_parsed.get("clinical_medical_reasoning")
    if not isinstance(cmr, dict):
        return
    rapp = str(cmr.get("rappresentazione_del_problema") or "").strip()
    if rapp:
        og = assessment.get("osservazioni_generiche") or []
        if isinstance(og, str):
            og = [og] if og.strip() else []
        elif not isinstance(og, list):
            og = []
        # Non etichettare come «Quadro clinico»: quello vive in valutazione_interpretativa.
        lead = _tronca_a_parola(rapp, _MAX_OSSERVAZIONE_CMR)
        if not any(rapp[:80].lower() in str(x).lower() for x in og):
            assessment["osservazioni_generiche"] = [lead] + list(og)[:6]


def _consolida_eccesso_priorita(
    problemi: List[Dict[str, Any]],
    assessment: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Limita P3 ripetitivi; sposta eccesso in osservazioni generiche (non in elenco numerato)."""
    by_p: Dict[int, List[Dict[str, Any]]] = {1: [], 2: [], 3: []}
    for p in problemi:
        if not isinstance(p, dict):
            continue
        pr = coerce_priorita_int(
            p.get("priorita"), default=PRIORITA_ANAMNESI_SECONDARIA
        )
        if pr not in by_p:
            pr = PRIORITA_ANAMNESI_SECONDARIA
        by_p[pr].append(p)

    overflow: List[str] = []
    if len(by_p[PRIORITA_ANAMNESI_SECONDARIA]) > _MAX_PROBLEMI_P3:
        extra = by_p[PRIORITA_ANAMNESI_SECONDARIA][_MAX_PROBLEMI_P3 :]
        by_p[PRIORITA_ANAMNESI_SECONDARIA] = by_p[PRIORITA_ANAMNESI_SECONDARIA][:_MAX_PROBLEMI_P3]
        for p in extra:
            d = str(p.get("descrizione") or "").strip()
            if d:
                overflow.append(d[:120])

    if overflow:
        og = assessment.get("osservazioni_generiche") or []
        if isinstance(og, str):
            og = [og] if og.strip() else []
        elif not isinstance(og, list):
            og = []
        note = "Altre condizioni baseline documentate (priorità 3): " + "; ".join(overflow[:8])
        if note not in og:
            assessment["osservazioni_generiche"] = og + [note]

    out: List[Dict[str, Any]] = []
    for pr in (PRIORITA_MOTIVO_ATTUALE, PRIORITA_PREGRESSO_RILEVANTE, PRIORITA_ANAMNESI_SECONDARIA):
        cap = (_MAX_PROBLEMI_P1, _MAX_PROBLEMI_P2, _MAX_PROBLEMI_P3)[pr - 1]
        out.extend(by_p[pr][:cap])
    return out


def _filtra_ipotesi_anamnesi(ipotesi: List[str]) -> List[str]:
    out: List[str] = []
    for item in ipotesi or []:
        s = str(item or "").strip()
        if not s or len(s) < 12:
            continue
        if _RX_ANAMNESI_IN_IPOTESI.search(s) and "ipotesi di lavoro" not in s.lower():
            continue
        out.append(s)
    return out


def _classifica_sistema_testo(testo: str, *, priorita: int = 2) -> str:
    blob = str(testo or "").lower()
    if priorita >= PRIORITA_ANAMNESI_SECONDARIA:
        if _RX_ANAMNESI_IN_IPOTESI.search(blob) or _RX_BASELINE_AUTO.search(blob):
            return "Comorbidità / sistemico"
    for nome, rx in _RX_SISTEMA:
        if rx.search(blob):
            return nome
    return "Comorbidità / sistemico" if priorita >= PRIORITA_ANAMNESI_SECONDARIA else "Assiale (dorsale-lombare-sacrale)"


def _conta_nodi_tc(soap: Dict[str, Any]) -> Tuple[int, List[str], Dict[str, int]]:
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    moduli: Dict[str, int] = {}
    nodi = 0
    for d in obj.get("disfunzioni_somatiche") or []:
        if not isinstance(d, dict):
            continue
        tart = d.get("tart") if isinstance(d.get("tart"), dict) else {}

        def _f(k: str) -> int:
            try:
                return max(0, min(3, int(tart.get(k) or 0)))
            except (TypeError, ValueError):
                return 0

        # Tc di sintesi = fattore TART più severo (coerente con la vista DS in O).
        tc = max(_f("T"), _f("A"), _f("R"), _f("Tenderness"), _f("Tc"))
        if tc < 1:
            continue
        nodi += 1
        mod = str(d.get("modulo") or d.get("regione") or d.get("regione_anatomica") or "").strip()
        if mod:
            moduli[mod] = moduli.get(mod, 0) + 1
    top_mod = sorted(moduli.keys(), key=lambda m: -moduli[m])[:4]
    return nodi, top_mod, moduli


def _pattern_prevalente(n_tc: int, moduli: List[str]) -> str:
    if n_tc <= 0:
        return "Nessun nodo con Tc≥1 in rete anatomica strutturata"
    if n_tc >= 8:
        base = "Rigidità multi-distrettuale"
    elif n_tc >= 4:
        base = "Pattern di rigidità segmentaria"
    else:
        base = "Alterazioni somatiche focali"
    if moduli:
        focus = ", ".join(moduli[:2])
        return f"{base} con focus su {focus}"
    return base


def _blob_storia_traumi(soap: Dict[str, Any]) -> str:
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    return " ".join(
        str(sub.get(k) or "")
        for k in ("storia_clinica", "descrizione_sintomi")
    ).lower()


def _build_sintesi_interpretativa(
    soap: Dict[str, Any],
    *,
    step1_parsed: Optional[Dict[str, Any]],
    n_tc: int,
    pattern: str,
    problemi: List[Dict[str, Any]],
) -> str:
    cmr: Dict[str, Any] = {}
    if isinstance(step1_parsed, dict):
        try:
            from core.cmr_supervisione import sintetizza_cmr_da_step1_parsed

            cmr = sintetizza_cmr_da_step1_parsed(step1_parsed)
        except Exception:
            raw = step1_parsed.get("clinical_medical_reasoning")
            if isinstance(raw, dict):
                cmr = raw
    rapp = str(cmr.get("rappresentazione_del_problema") or "").strip()
    if rapp and len(rapp) >= 40:
        lead = _lead_sintesi_da_rapp(rapp)
    else:
        attuali = [
            str(p.get("descrizione") or "").split("| O:")[0].strip()
            for p in problemi
            if isinstance(p, dict)
            and coerce_priorita_int(p.get("priorita"), default=0) == PRIORITA_MOTIVO_ATTUALE
        ]
        attuali = [a for a in attuali if a][:3]
        lead = (
            "Il quadro attuale "
            + ("riguarda " + "; ".join(attuali) + ".")
            if attuali
            else "resta in valutazione iniziale sui distretti emersi in seduta."
        )

    storia = _blob_storia_traumi(soap)
    bridges: List[str] = []
    if re.search(r"(?i)commozion|trauma\s+cran|frattura.*naso|ematoma", storia):
        if re.search(r"(?i)cervic|collo|scalen|atm|trigemin|mastic", storia + " " + pattern.lower()):
            bridges.append(
                "contesto di traumi cranio-facciali pregressi coerente con il distretto cervico-mandibolare attuale"
            )
    if re.search(r"(?i)protesi\s+anca|coxartros", storia):
        if re.search(r"(?i)pelv|sacro|lomb|ginocchio|rigid", pattern.lower() + storia):
            bridges.append(
                "sollecitazione biomeccanica cronica su stazioni coxo-femorali e catena assiale"
            )
    if n_tc >= 4:
        bridges.append(f"rete somatica con {n_tc} nodi Tc≥1 ({pattern.lower()})")

    if bridges:
        return f"{lead} In sintesi interpretativa: {'; '.join(bridges[:2])}."
    return lead


def _build_dinamica_sistemi(problemi: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    try:
        from core.assessment_filoni import problema_e_clinicamente_valido
    except Exception:
        problema_e_clinicamente_valido = None

    buckets: Dict[str, List[str]] = {s: [] for s in _SISTEMI_ORDINE}
    seen: set[str] = set()
    for p in problemi or []:
        if not isinstance(p, dict):
            continue
        desc = str(p.get("descrizione") or "").strip()
        if not desc:
            continue
        # Scarta i frammenti non clinici (es. «bluastro») dai filoni narrativi.
        if problema_e_clinicamente_valido is not None and not problema_e_clinicamente_valido(
            desc.split("| O:")[0].strip()
        ):
            continue
        pr = coerce_priorita_int(
            p.get("priorita"), default=PRIORITA_ANAMNESI_SECONDARIA
        )
        if pr >= PRIORITA_ANAMNESI_SECONDARIA and len(buckets["Comorbidità / sistemico"]) >= 5:
            continue
        sistema = _classifica_sistema_testo(desc, priorita=pr)
        key = re.sub(r"\s+", " ", desc.lower())[:100]
        if key in seen:
            continue
        seen.add(key)
        short = desc.split("| O:")[0].strip()[:140]
        buckets.setdefault(sistema, []).append(short)

    out: List[Dict[str, Any]] = []
    for sistema in _SISTEMI_ORDINE:
        filoni = buckets.get(sistema) or []
        if not filoni:
            continue
        nota = ""
        if sistema == "Comorbidità / sistemico":
            nota = "Baseline e comorbidità documentate (non motivo di consulto primario)."
        out.append({"sistema": sistema, "filoni": filoni[:5], "nota": nota})
    return out


def _build_indicatori(assessment: Dict[str, Any], soap: Dict[str, Any]) -> Dict[str, Any]:
    from core.metriche_vas_scc import estrai_scc_da_assessment

    phs = assessment.get("phs")
    if phs is None:
        phs = assessment.get("vah")
    vm = assessment.get("vas_medio")
    scc = estrai_scc_da_assessment(assessment)
    prior = str(assessment.get("priorita_clinica") or "media").strip()
    urgenza = str(assessment.get("urgenza_valutazione") or "routine").strip()
    cert = str(assessment.get("livello_certezza_globale") or "basso").strip()

    parts: List[str] = []
    if vm is not None:
        parts.append(f"Intensità sintomi (VAS) {vm}/10")
    if scc is not None:
        parts.append(f"Complessità sistemica (SCC) {int(round(float(scc)))}/100")
    if phs is not None:
        parts.append(f"PHS {phs}/10")
    parts.append(f"Priorità {prior}")
    parts.append(f"Urgenza {urgenza}")

    motiv = ""
    if soap.get("_prima_visita_compose") or cert.lower() == "basso":
        motiv = "Prima visita o filoni clinici ancora da confermare al follow-up."
    elif cert.lower() == "medio":
        motiv = "Evidenze S/O e codici concordi; restano elementi da verificare in seduta."
    else:
        motiv = "Quadro clinicamente coerente tra anamnesi, esame e codifica."

    incert: List[str] = []
    if isinstance(soap.get("assessment"), dict):
        for og in (soap["assessment"].get("osservazioni_generiche") or [])[:4]:
            s = str(og or "")
            if "da chiarire" in s.lower() or "da verificare" in s.lower():
                incert.append(s[:100])
    if incert:
        motiv = (motiv + " " + incert[0]).strip()[:220]

    return {
        "riga_rapida": " | ".join(parts),
        "certezza_globale": cert,
        "certezza_motivazione": motiv[:240],
    }


def build_valutazione_interpretativa(
    soap: Dict[str, Any],
    *,
    codici: Optional[List[Dict[str, Any]]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
    problemi: Optional[List[Dict[str, Any]]] = None,
    master: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Quattro blocchi A per referto clinico (PDF/UI); non sostituisce problemi_clinici."""
    ass = soap.get("assessment") if isinstance(soap.get("assessment"), dict) else {}
    pc = problemi if isinstance(problemi, list) else (ass.get("problemi_clinici") or [])

    n_tc, moduli_top, _ = _conta_nodi_tc(soap)
    pattern = _pattern_prevalente(n_tc, moduli_top)
    # Contesto già presente (es. Gemini): non impoverirlo ricomponendolo da S tronca.
    prev_vi = (
        ass.get("valutazione_interpretativa")
        if isinstance(ass.get("valutazione_interpretativa"), dict)
        else {}
    )
    try:
        from core.assessment_sintesi_soap import compose_sintesi_clinica_soap_con_blocchi

        sintesi, sintesi_blocchi = compose_sintesi_clinica_soap_con_blocchi(
            soap,
            step1_parsed=step1_parsed,
            problemi=pc,
            codici=codici,
        )
    except Exception:
        sintesi, sintesi_blocchi = "", []
    try:
        from core.sintomi_da_contesto import preserva_contesto_se_piu_ricco

        sintesi_blocchi, sintesi = preserva_contesto_se_piu_ricco(
            prev_vi, sintesi_blocchi, sintesi
        )
    except Exception:
        pass
    if not str(sintesi or "").strip():
        sintesi = _build_sintesi_interpretativa(
            soap,
            step1_parsed=step1_parsed,
            n_tc=n_tc,
            pattern=pattern,
            problemi=pc,
        )
        sintesi_fonte = "legacy"
        sintesi_blocchi = []
    else:
        sintesi_fonte = "inquadramento"
    ipotesi_brevi = _filtra_ipotesi_anamnesi(
        ass.get("ipotesi_diagnostiche") if isinstance(ass.get("ipotesi_diagnostiche"), list) else []
    )[:5]
    try:
        from core.assessment_discorso_clinico import pulisci_testo_ipotesi

        ipotesi_brevi = [pulisci_testo_ipotesi(x) for x in ipotesi_brevi if pulisci_testo_ipotesi(x)]
    except Exception:
        pass

    vi = {
        "sintesi_interpretativa": sintesi,
        "sintesi_fonte": sintesi_fonte,
        "sintesi_blocchi": sintesi_blocchi if sintesi_fonte == "inquadramento" else [],
        "snapshot_rete": {
            "nodi_tc_positivi": n_tc,
            "pattern_prevalente": pattern,
            "moduli_critici": moduli_top,
        },
        "dinamica_sistemi": _build_dinamica_sistemi(pc),
        "indicatori": _build_indicatori(ass, soap),
        "ipotesi_sintesi": ipotesi_brevi,
    }
    if isinstance(step1_parsed, dict):
        try:
            from core.lateralita_chiarimenti_anamnesi import (
                mappa_lateralita_solo_confermata,
                patch_valutazione_interpretativa_lateralita,
            )

            mappa_lat = mappa_lateralita_solo_confermata(
                step1_parsed, master=master
            )
            if mappa_lat:
                vi = patch_valutazione_interpretativa_lateralita(vi, mappa_lat)
        except Exception:
            pass
    return vi


def compose_assessment_referto(
    soap: Dict[str, Any],
    codici: Optional[List[Dict[str, Any]]] = None,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    master: Optional[Dict[str, Any]] = None,
    db: Any = None,
    paziente_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Post-process Assessment dopo ``apply_assessment_da_codici``:
    priorità 1/2/3, descrizioni referto, CMR, cap liste.
    """
    if not isinstance(soap, dict):
        return soap or {}
    try:
        from core.soap_pipeline_ec.guards import soap_has_ec_or_b_lock
        from core.soap_pipeline_ec.post_sanitize import sanitize_assessment_ec

        if soap_has_ec_or_b_lock(soap):
            return sanitize_assessment_ec(soap)
    except Exception:
        pass
    out = copy.deepcopy(soap)
    ass = out.get("assessment")
    if not isinstance(ass, dict):
        return out

    by_pn = _codici_per_problema_n(codici or [])
    raw_pc = ass.get("problemi_clinici")
    if not isinstance(raw_pc, list):
        raw_pc = []

    problemi: List[Dict[str, Any]] = []
    for p in raw_pc:
        if not isinstance(p, dict):
            continue
        row = dict(p)
        pn = row.get("problema_n")
        grp = by_pn.get(pn, [])
        row["descrizione"] = pulisci_descrizione_problema(
            str(row.get("descrizione") or ""),
            grp,
        )
        if not row["descrizione"]:
            continue
        row["priorita"] = assegna_priorita_clinica(row, grp)
        problemi.append(row)

    problemi = _consolida_eccesso_priorita(problemi, ass)
    ass["problemi_clinici"] = problemi
    out["assessment"] = ass

    if isinstance(step1_parsed, dict):
        try:
            problemi = _demota_filoni_anamnesi_non_in_sintomi_oggi(
                problemi, step1_parsed
            )
            for row in problemi:
                if isinstance(row, dict):
                    pn = row.get("problema_n")
                    grp = by_pn.get(pn, [])
                    row["priorita"] = assegna_priorita_clinica(row, grp)
            problemi = _consolida_eccesso_priorita(problemi, ass)
            ass["problemi_clinici"] = problemi
            out["assessment"] = ass
        except Exception:
            pass

    if isinstance(step1_parsed, dict):
        try:
            from core.lateralita_chiarimenti_anamnesi import (
                patch_assessment_lateralita_confermata,
            )

            ass = patch_assessment_lateralita_confermata(
                ass, step1_parsed, master=master
            )
            problemi = ass.get("problemi_clinici") if isinstance(ass.get("problemi_clinici"), list) else problemi
            out["assessment"] = ass
        except Exception:
            pass

    ip = ass.get("ipotesi_diagnostiche")
    if isinstance(ip, list):
        ass["ipotesi_diagnostiche"] = _filtra_ipotesi_anamnesi(ip)

    _arricchisci_da_cmr(ass, step1_parsed)

    ass.setdefault("livello_certezza_globale", ass.get("livello_certezza_globale") or "basso")
    ass["valutazione_interpretativa"] = build_valutazione_interpretativa(
        out,
        codici=codici,
        step1_parsed=step1_parsed,
        problemi=problemi,
        master=master,
    )
    if isinstance(step1_parsed, dict):
        try:
            from core.lateralita_chiarimenti_anamnesi import (
                patch_assessment_lateralita_confermata,
            )

            ass = patch_assessment_lateralita_confermata(
                ass, step1_parsed, master=master
            )
        except Exception:
            pass
    out["assessment"] = ass
    out["_assessment_referto_compose"] = True
    try:
        from core.sintomi_da_contesto import allinea_descrizione_sintomi_da_contesto

        out = allinea_descrizione_sintomi_da_contesto(out)
    except Exception:
        pass
    # Età anagrafica dopo Contesto→S, così non si reintroduce età inventata.
    try:
        from core.assessment_eta_sync import applica_eta_paziente_a_soap

        out = applica_eta_paziente_a_soap(out, db=db, paziente_id=paziente_id)
        ass = out.get("assessment") if isinstance(out.get("assessment"), dict) else ass
    except Exception:
        pass
    out["assessment"] = ass
    return out


def problemi_per_referto_pdf(
    problemi: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Raggruppa problemi per sezioni PDF (P1, P2, P3).

    Scarta i frammenti non clinici (es. «bluastro»): un problema deve avere valore
    clinico, non essere un aggettivo isolato. Coerente con i filoni della sezione A.
    """
    try:
        from core.assessment_filoni import problema_e_clinicamente_valido
    except Exception:
        problema_e_clinicamente_valido = None

    p1: List[Dict[str, Any]] = []
    p2: List[Dict[str, Any]] = []
    p3: List[Dict[str, Any]] = []
    for p in problemi or []:
        if not isinstance(p, dict):
            continue
        _desc = str(p.get("descrizione") or "").split("| O:")[0].strip()
        if problema_e_clinicamente_valido is not None and not problema_e_clinicamente_valido(_desc):
            continue
        pr = coerce_priorita_int(
            p.get("priorita"), default=PRIORITA_ANAMNESI_SECONDARIA
        )
        if pr == PRIORITA_MOTIVO_ATTUALE:
            p1.append(p)
        elif pr == PRIORITA_PREGRESSO_RILEVANTE:
            p2.append(p)
        else:
            p3.append(p)
    return p1, p2, p3
