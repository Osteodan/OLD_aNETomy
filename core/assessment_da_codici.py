# -*- coding: utf-8 -*-
"""
Assessment (A) costruito **dopo** la classificazione ICD/ICF — allineato al golden pipeline.

Gerarchia (``seduta_clinical_bundle``):
  S/O fatti → codici → problemi_clinici + ipotesi → categorizzazione (derivata).

Non duplica ``descrizione_sintomi`` in ``categorizzazione_sintomi.persistenti``.
"""

from __future__ import annotations

import copy
import logging
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple, Union

logger = logging.getLogger(__name__)

_FONTI_O = frozenset({"icf_terapista", "funzionamento_o_a"})
_FONTI_S = frozenset({"sintomi_anamnesi", "icf_paziente", ""})

_RX_PLACEHOLDER_O = re.compile(
    r"(?i)(?:nessun\s+dato\s+clinico\s+esplicito|"
    # «Non sono state documentate specifiche limitazioni di mobilità…»
    r"non\s+(?:sono\s+state\s+)?documentat[aeoi].{0,48}"
    r"(?:repert|(?:specifiche?\s+)?limitazion|risultat\w*\s+di\s+test|"
    r"in\s+questa\s+sezione)|"
    r"non\s+documentat[aeoi]\s+reperti\s+oggettivi|"
    r"reperti\s+oggettivi\s+(?:di\s+)?(?:segni|limitazioni)|"
    r"reperto\s+clinico\s*:\s*$|"
    r"non\s+specificat)"
)
_RX_SINTOMO_IN_IPOTESI = re.compile(
    r"(?i)^(?:dolore\s+cervicale|notturno|distretti\s+attivi|aritmia\s+cardiaca)\b"
)
_RX_EN_COMORB_LABEL = re.compile(
    r"(?i)^(?:"
    r"neck\s+pain|knee\s+pain|hip\s+pain|back\s+pain|heel\s+spur|"
    r"numbness\s+of\s+hand|difficulty\s+in\s+chewing|"
    r"hypertensive\s+disorder|hypercholesterolemia|diabetes\s+mellitus|"
    r"cardiac\s+arrhythmia|gastritis|elevated\s+prostate|history\s+of"
    r")\b"
)


def _enabled() -> bool:
    try:
        from core.config import Config

        v = getattr(Config, "ASSESSMENT_DA_CODICI_ENABLED", True)
        if isinstance(v, str):
            return v.strip().lower() not in ("0", "false", "no", "off")
        return bool(v)
    except Exception:
        return True


def _pn_key(pn: Any) -> Union[int, str]:
    try:
        return int(pn)
    except (TypeError, ValueError):
        return str(pn).strip() or 0


def _norm_fonte(c: Dict[str, Any]) -> str:
    return str(c.get("fonte_codifica") or "").strip().lower()


def _is_fonte_o(c: Dict[str, Any]) -> bool:
    return _norm_fonte(c) in _FONTI_O


def _is_fonte_s(c: Dict[str, Any]) -> bool:
    f = _norm_fonte(c)
    return f in _FONTI_S or f not in _FONTI_O


def _tipo_problema_da_codici(gruppo: List[Dict[str, Any]]) -> str:
    for c in gruppo:
        t = str(c.get("tipo") or "").strip().lower()
        if t in ("pregresso", "baseline", "remoto", "storia"):
            return "pregresso"
        ts = str(
            c.get("temporal_status")
            or c.get("stato_temporale")
            or c.get("temporalita")
            or ""
        ).strip().lower()
        if ts in ("pregresso", "baseline", "remoto", "storia", "cronico baseline"):
            return "pregresso"
    s_rows = [c for c in gruppo if _is_fonte_s(c) and not _is_fonte_o(c)]
    if s_rows and all(
        str(c.get("tipo") or "").strip().lower() in ("pregresso", "baseline", "")
        for c in s_rows
    ):
        return "pregresso"
    return "attuale"


def _stato_evolutivo_da_tipo(
    tipo: str,
    *,
    prima_visita: bool,
    existing: Optional[Dict[str, Any]] = None,
) -> str:
    if isinstance(existing, dict):
        prev = str(existing.get("stato_evolutivo") or "").strip().lower()
        if prev and prev not in ("in_valutazione_iniziale", "iniziale", ""):
            return prev
    if tipo == "pregresso":
        return "stabile"
    if prima_visita:
        return "in_valutazione_iniziale"
    # Follow-up: presunzione di continuità; `continuita_evolutiva` marca «iniziale» solo i filoni davvero nuovi.
    return "stabile"


def _label_codice(c: Dict[str, Any]) -> str:
    def _pulisci(v: str) -> str:
        s = str(v or "").strip()
        if not s:
            return ""
        try:
            from core.codici_ui_etichette import _pulisci_testo_disturbo

            return _pulisci_testo_disturbo(s) or s
        except Exception:
            return s

    candidati: List[str] = []
    for k in ("motivazione", "descrizione_breve", "condizione", "condition"):
        v = _pulisci(str(c.get(k) or ""))
        if not v or len(v) < 4:
            continue
        if k in ("condizione", "condition") and _RX_EN_COMORB_LABEL.search(v):
            if not re.search(r"(?i)\b(dolore|limitazione|cervic|ginocchio|anca|lomb)\b", v):
                continue
        candidati.append(v)
    if candidati:
        if len(candidati) == 1:
            return candidati[0][:200]
        try:
            from core.codici_coerenza_clinica import condizione_sottorappresenta_evidenza

            best = candidati[0]
            for alt in candidati[1:]:
                if condizione_sottorappresenta_evidenza(best, alt):
                    best = alt
            return best[:200]
        except Exception:
            return candidati[0][:200]
    icd = str(c.get("codice_icd11") or c.get("codice_icd") or "").strip()
    icf = str(c.get("codice_icf") or c.get("codice") or "").strip()
    code = icf or icd
    if code:
        return code
    return "Condizione clinica"


def _gruppo_escluso_da_problemi(gruppo: List[Dict[str, Any]]) -> bool:
    """Esclude gruppi solo comorbidità cronica WHO (EN) senza filone motivo."""
    if not gruppo:
        return True
    if any(_is_fonte_o(c) for c in gruppo):
        return False
    tipo = _tipo_problema_da_codici(gruppo)
    if tipo == "pregresso":
        return False
    labels = [_label_codice(c) for c in gruppo if _is_fonte_s(c)]
    if not labels:
        return True
    return all(_RX_EN_COMORB_LABEL.search(l) for l in labels)


_RX_PAREN_NODI = re.compile(
    r"\s*\([^()]*(?:capsul|modul|articolar|muscol|legament|tendin|fasci|\bDX\b|\bSN\b|;)[^()]*\)",
    re.IGNORECASE,
)


def _tronca_parola(s: str, n: int) -> str:
    """Tronca a 'n' caratteri SENZA spezzare l'ultima parola (mai a metà)."""
    s = str(s or "").strip()
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0].strip(" -–—:;,.")
    return (cut + "…") if cut else s[:n].strip()


def _pulisci_cond(cond: str, icf: str = "") -> str:
    """Label clinica O senza prefisso-codice ridondante e senza liste di nodi master."""
    out = str(cond or "").strip()
    if icf:
        out = re.sub(rf"(?i)^\s*{re.escape(icf)}\s*[—–-]\s*", "", out).strip()
    prev = None
    while prev != out:
        prev = out
        out = _RX_PAREN_NODI.sub("", out)
    return re.sub(r"\s+", " ", out).strip(" —–-;,.")


def _riepilogo_o(codici_o: List[Dict[str, Any]], *, con_codici: bool = True) -> str:
    parti: List[str] = []
    seen: set[str] = set()
    for c in codici_o:
        icf = str(c.get("codice_icf") or c.get("codice") or "").strip().upper()
        cond = _pulisci_cond(_label_codice(c), icf)
        if not cond:
            continue
        if con_codici and icf:
            chunk = f"{icf} — {cond}".strip(" —")
        else:
            chunk = cond
        k = re.sub(r"[^\w]+", "", chunk.lower())[:100]
        if not k or k in seen:
            continue
        seen.add(k)
        parti.append(chunk)
    return "; ".join(parti[:4])


def _descrizione_problema(
    codici_s: List[Dict[str, Any]],
    codici_o: List[Dict[str, Any]],
) -> str:
    s_labels = [_label_codice(c) for c in codici_s if _label_codice(c)]
    if s_labels:
        desc = s_labels[0]
        # Evita etichette narrative lunghe («Il paziente X, 41 anni, si presenta…»)
        # come titolo P1: preferisci coda clinica / distretto se riconoscibile.
        if re.match(r"(?i)^(?:il\s+)?paziente\b", desc) and len(desc) > 80:
            try:
                from core.codici_problema_n_geo import region_labels_da_testo

                regs = sorted(region_labels_da_testo(desc))
            except Exception:
                regs = []
            if regs:
                # etichetta compatta da distretto + sintomo chiave
                syn = ""
                if re.search(r"(?i)colpo\s+di\s+frusta|whiplash", desc):
                    syn = "colpo di frusta"
                elif re.search(r"(?i)cervic|collo|mal\s+di\s+collo", desc):
                    syn = "cervicalgia / mal di collo"
                elif re.search(r"(?i)incidente", desc):
                    syn = "esiti trauma"
                desc = f"{regs[0].replace('_', ' ')} — {syn}".strip(" —") if syn else regs[0].replace("_", " ")
            else:
                # taglia alla prima proposizione clinica dopo «si presenta per»
                m = re.search(r"(?i)si\s+presenta\s+per\s+(.+)$", desc)
                if m:
                    desc = _tronca_parola(m.group(1).strip(), 120)
        if len(s_labels) > 1:
            extra = ", ".join(s_labels[1:2])
            if extra and extra.lower() not in desc.lower():
                if not re.match(r"(?i)^(?:il\s+)?paziente\b", extra):
                    desc = f"{desc.rstrip('.')}; {extra}"
    elif codici_o:
        # Fallback: etichetta clinica leggibile, SENZA codici (i codici vanno solo nella coda «| O:»).
        o_clean = _tronca_parola(_riepilogo_o(codici_o, con_codici=False), 120)
        desc = f"Limitazione funzionale in seduta — {o_clean}" if o_clean else "Limitazione funzionale in seduta"
    else:
        return ""
    o_sum = _riepilogo_o(codici_o)
    if o_sum and o_sum.lower() not in desc.lower():
        desc = f"{desc.rstrip('.')} | O: {o_sum}"
    return _tronca_parola(desc, 720)


def _group_codici(codici: List[Dict[str, Any]]) -> Dict[Union[int, str], List[Dict[str, Any]]]:
    groups: Dict[Union[int, str], List[Dict[str, Any]]] = defaultdict(list)
    orphan: List[Dict[str, Any]] = []
    for c in codici or []:
        if not isinstance(c, dict):
            continue
        if str(c.get("stato_clinico_voce") or "").strip().lower() == "risolto":
            continue
        pn = c.get("problema_n")
        if pn is None or str(pn).strip() == "":
            orphan.append(c)
            continue
        groups[_pn_key(pn)].append(c)
    max_int = max((k for k in groups if isinstance(k, int)), default=0)
    for c in orphan:
        max_int += 1
        c = dict(c)
        c["problema_n"] = max_int
        groups[max_int].append(c)
    return dict(groups)


def _problemi_da_gruppi(
    groups: Dict[Union[int, str], List[Dict[str, Any]]],
    *,
    prima_visita: bool,
    existing_problemi: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    by_pn: Dict[Union[int, str], Dict[str, Any]] = {}
    for p in existing_problemi or []:
        if isinstance(p, dict) and p.get("problema_n") is not None:
            by_pn[_pn_key(p["problema_n"])] = p

    out: List[Dict[str, Any]] = []
    for pn in sorted(groups.keys(), key=lambda x: (0, x) if isinstance(x, int) else (1, str(x))):
        grp = groups[pn]
        if _gruppo_escluso_da_problemi(grp):
            continue
        codici_s = [c for c in grp if _is_fonte_s(c)]
        codici_o = [c for c in grp if _is_fonte_o(c)]
        if not codici_s and not codici_o:
            continue
        solo_o = bool(codici_o) and not codici_s
        tipo = _tipo_problema_da_codici(grp)
        desc = _descrizione_problema(codici_s, codici_o)
        if not desc.strip():
            continue
        desc_clean = desc.split("| O:")[0].strip()
        risolto_txt = False
        try:
            from core.sintomi_negazione_risoluzione import descrive_sintomo_risolto_o_negato

            risolto_txt = descrive_sintomo_risolto_o_negato(desc_clean)
        except Exception:
            pass
        ex = by_pn.get(pn)
        if risolto_txt:
            tipo = "pregresso"
            stato = "risolto"
        else:
            stato = _stato_evolutivo_da_tipo(tipo, prima_visita=prima_visita, existing=ex)
        try:
            pn_int = int(pn)
        except (TypeError, ValueError):
            pn_int = len(out) + 1
        out.append(
            {
                "problema_n": pn_int,
                "descrizione": desc,
                "tipo": tipo,
                "gravita": str((ex or {}).get("gravita") or "da_valutare"),
                "stato_evolutivo": stato,
                "evoluzione_sintomi": False if solo_o else True,
            }
        )
    return out


def _ipotesi_da_cmr(step1_parsed: Optional[Dict[str, Any]]) -> List[str]:
    if not isinstance(step1_parsed, dict):
        return []
    try:
        from core.cmr_supervisione import sintetizza_cmr_da_step1_parsed

        cmr = sintetizza_cmr_da_step1_parsed(step1_parsed)
    except Exception:
        cmr = step1_parsed.get("clinical_medical_reasoning")
        if not isinstance(cmr, dict):
            return []
    out: List[str] = []
    try:
        from core.prima_visita_pipeline import CONFIDENZA_BASSA, CONFIDENZA_MEDIA

        for filo in cmr.get("ipotesi_o_filoni_da_verificare") or []:
            t = str(filo or "").strip()
            if not t or _RX_SINTOMO_IN_IPOTESI.search(t):
                continue
            conf = CONFIDENZA_MEDIA
            if re.search(r"(?i)\b(possibil|sospett|da\s+confermare|ipotizz)\b", t):
                conf = CONFIDENZA_BASSA
            out.append(f"[Ipotesi di lavoro — confidenza {conf}] {t}")
    except Exception:
        for filo in cmr.get("ipotesi_o_filoni_da_verificare") or []:
            t = str(filo or "").strip()
            if t and not _RX_SINTOMO_IN_IPOTESI.search(t):
                out.append(f"[Ipotesi di lavoro] {t}")
    try:
        from core.soap_fedele_colloquio import dedupe_assessment_ipotesi

        return dedupe_assessment_ipotesi(out)[:4]
    except Exception:
        return out[:4]


def _ipotesi_strutturate_da_objective(soap: Dict[str, Any]) -> List[str]:
    obj = soap.get("objective")
    if not isinstance(obj, dict):
        return []
    n_tc = 0
    for d in obj.get("disfunzioni_somatiche") or []:
        if not isinstance(d, dict):
            continue
        tart = d.get("tart") if isinstance(d.get("tart"), dict) else {}
        try:
            t = int(tart.get("T") or tart.get("Tc") or 0)
        except (TypeError, ValueError):
            t = 0
        if t >= 1:
            n_tc += 1
    if n_tc >= 4:
        return [
            f"[Osservazione strutturata] {n_tc} nodi con Tc≥1 in rete anatomica — "
            "pattern di rigidità multi-distrettuale"
        ]
    return []


def _ipotesi_euristiche(
    problemi: List[Dict[str, Any]],
    soap: Dict[str, Any],
) -> List[str]:
    """Ipotesi sintetiche quando CMR + codici suggeriscono pattern noti (prima visita)."""
    out: List[str] = []
    desc_all = " ".join(
        str(p.get("descrizione") or "") for p in problemi if isinstance(p, dict)
    ).lower()
    has_cerv = "cervic" in desc_all or "collo" in desc_all
    has_atm = "mastic" in desc_all or "atm" in desc_all or "trigemin" in desc_all
    has_anca = "anca" in desc_all or "coxo" in desc_all
    storia = str((soap.get("subjective") or {}).get("storia_clinica") or "").lower()
    has_trauma_cranio = "commozione" in storia or "trauma" in storia and "naso" in storia
    if has_cerv and (has_atm or has_trauma_cranio):
        out.append(
            "[Ipotesi di lavoro — confidenza media] Componente cervico-cranio-mandibolare "
            "(traumi pregressi + sintomi ATM/masticazione + reperti cervicali in O)"
        )
    if has_anca and ("lomb" in desc_all or "rachide" in desc_all or "spalla" in desc_all):
        out.append(
            "[Ipotesi di lavoro — confidenza bassa] Sollecitazione biomeccanica cronica "
            "su stazioni coxo-femorali e catena assiale"
        )
    return out


def _merge_ipotesi(
    prior: List[str],
    nuove: List[str],
    *,
    max_n: int = 5,
) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for src in (prior, nuove):
        for item in src:
            s = str(item or "").strip()
            if not s or len(s) < 12:
                continue
            if _RX_SINTOMO_IN_IPOTESI.search(s):
                continue
            k = re.sub(r"\s+", " ", s.lower())[:140]
            if k in seen:
                continue
            seen.add(k)
            out.append(s)
    return out[:max_n]


def _finalize_categorizzazione_prima_visita(
    ass: Dict[str, Any],
    problemi: List[Dict[str, Any]],
) -> None:
    """Nuovi = solo filoni attuali in italiano (max 5), no comorbidità WHO in inglese."""
    nuovi: List[str] = []
    seen: set[str] = set()
    for p in problemi:
        if not isinstance(p, dict) or str(p.get("tipo") or "").lower() != "attuale":
            continue
        d = str(p.get("descrizione") or "").strip()
        if not d or len(d) < 8:
            continue
        if _RX_EN_COMORB_LABEL.search(d.split("|")[0].strip()):
            continue
        k = re.sub(r"\s+", " ", d.lower())[:100]
        if k in seen:
            continue
        seen.add(k)
        nuovi.append(d.split("| O:")[0].strip()[:160])
    ass["categorizzazione_sintomi"] = {
        "risolti": [],
        "persistenti": [],
        "nuovi": nuovi[:5],
    }


def scrub_objective_placeholders(soap: Dict[str, Any]) -> Dict[str, Any]:
    """Rimuove righe O placeholder («Nessun dato…», «Non documentati reperti…»)."""
    if not isinstance(soap, dict):
        return soap or {}
    out = copy.deepcopy(soap)
    obj = out.get("objective")
    if not isinstance(obj, dict):
        return out

    def _is_placeholder(s: str) -> bool:
        t = str(s or "").strip()
        if not t:
            return True
        if _RX_PLACEHOLDER_O.search(t):
            return True
        if re.match(r"(?i)^reperto\s+clinico\s*:\s*$", t):
            return True
        return False

    def _clean_list(key: str) -> None:
        raw = obj.get(key)
        if not isinstance(raw, list):
            return
        kept = [str(item).strip() for item in raw if not _is_placeholder(str(item or ""))]
        obj[key] = kept

    for k in ("osservazioni_esame", "segni_clinici", "limitazioni_funzionali"):
        raw = obj.get(k)
        if isinstance(raw, list):
            _clean_list(k)
        elif isinstance(raw, str):
            if _is_placeholder(raw):
                obj[k] = "" if k != "osservazioni_esame" else []
    out["objective"] = obj
    return out


def _is_prima_visita(soap: Dict[str, Any], step1_parsed: Optional[Dict[str, Any]]) -> bool:
    if soap.get("_prima_visita_compose"):
        return True
    if isinstance(step1_parsed, dict):
        try:
            from core.prima_visita_pipeline import is_prima_visita_step1

            return is_prima_visita_step1(step1_parsed)
        except Exception:
            pass
    return False


def apply_assessment_da_codici(
    soap: Dict[str, Any],
    codici: List[Dict[str, Any]],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    prima_visita: Optional[bool] = None,
    sync_codici_problema_n: bool = True,
    master: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Ricostruisce ``assessment`` da ``codici`` (dopo classificazione ICD/ICF).

    Mantiene ``vah`` / metriche già presenti; aggiorna problemi, ipotesi, categorizzazione.
    """
    if not _enabled():
        return soap or {}
    if not isinstance(soap, dict):
        return soap or {}
    if not codici or not isinstance(codici, list):
        return scrub_objective_placeholders(soap)

    out = copy.deepcopy(soap)
    out = scrub_objective_placeholders(out)

    pv = _is_prima_visita(out, step1_parsed) if prima_visita is None else bool(prima_visita)
    ass = dict(out.get("assessment") or {})
    existing_pc = ass.get("problemi_clinici") if isinstance(ass.get("problemi_clinici"), list) else []

    codici_work = codici
    lat_ctx = None
    if isinstance(step1_parsed, dict):
        try:
            from core.lateralita_chiarimenti_anamnesi import (
                build_lateralita_ctx,
                depura_lateralita_in_codici,
                patch_codici_lateralita_confermata,
            )

            lat_ctx = build_lateralita_ctx(step1_parsed, master=master)
            codici_work = depura_lateralita_in_codici(
                list(codici), step1_parsed, master=master, ctx=lat_ctx
            )
            codici_work = patch_codici_lateralita_confermata(
                codici_work, step1_parsed, master=master
            )
            codici[:] = codici_work
        except Exception:
            codici_work = codici
            lat_ctx = None

    groups = _group_codici(codici_work)
    problemi = _problemi_da_gruppi(
        groups,
        prima_visita=pv,
        existing_problemi=None if pv else existing_pc,
    )

    prior_ip = [
        str(x).strip()
        for x in (ass.get("ipotesi_diagnostiche") or [])
        if str(x).strip()
    ]
    ipotesi = _merge_ipotesi(
        prior_ip,
        _ipotesi_da_cmr(step1_parsed)
        + _ipotesi_strutturate_da_objective(out)
        + _ipotesi_euristiche(problemi, out),
    )

    ass["problemi_clinici"] = problemi
    try:
        from core.assessment_problemi_blob import (
            compact_problemi_frammenti_narrativi,
            split_problemi_blob,
        )

        ass["problemi_clinici"] = split_problemi_blob(ass.get("problemi_clinici") or [])
        ass["problemi_clinici"] = compact_problemi_frammenti_narrativi(
            ass.get("problemi_clinici") or []
        )
        problemi = ass["problemi_clinici"]
    except Exception:
        pass
    ass["ipotesi_diagnostiche"] = ipotesi
    ass["categorizzazione_sintomi"] = {
        "risolti": [],
        "persistenti": [],
        "nuovi": [],
    }
    if pv:
        ass["trend_evolutivo"] = ass.get("trend_evolutivo") or "Prima visita — percorso clinico da avviare"
        ass["livello_certezza_globale"] = ass.get("livello_certezza_globale") or "basso"
    else:
        ass.setdefault("trend_evolutivo", "In valutazione evolutiva")

    og = ass.get("osservazioni_generiche")
    if isinstance(og, list):
        ass["osservazioni_generiche"] = [
            x
            for x in og
            if str(x).strip()
            and not _RX_SINTOMO_IN_IPOTESI.search(str(x))
        ]
    elif isinstance(og, str) and _RX_SINTOMO_IN_IPOTESI.search(og):
        ass["osservazioni_generiche"] = []

    out["assessment"] = ass

    if sync_codici_problema_n:
        _sync_problema_n_su_codici(codici_work, problemi)

    try:
        from core.soap_evolution_assessment import harmonize_assessment_evolution

        out = harmonize_assessment_evolution(out, overwrite_categorizzazione=True)
    except Exception:
        pass

    if isinstance(step1_parsed, dict):
        try:
            from core.lateralita_chiarimenti_anamnesi import (
                depura_lateralita_in_soap,
                patch_assessment_lateralita_confermata,
                patch_plan_lateralita_confermata,
            )

            out = depura_lateralita_in_soap(
                out, step1_parsed, master=master, ctx=lat_ctx
            )
            ass_lat = out.get("assessment")
            if isinstance(ass_lat, dict):
                out["assessment"] = patch_assessment_lateralita_confermata(
                    ass_lat, step1_parsed, master=master
                )
            plan_lat = out.get("plan")
            if isinstance(plan_lat, dict):
                out["plan"] = patch_plan_lateralita_confermata(
                    plan_lat, step1_parsed, master=master
                )
        except Exception:
            pass

    if pv and isinstance(out.get("assessment"), dict):
        _finalize_categorizzazione_prima_visita(
            out["assessment"],
            out["assessment"].get("problemi_clinici") or [],
        )

    out["_assessment_da_codici"] = True
    try:
        from core.privacy_llm_output_scrub import scrub_soap_privacy_inplace

        out = scrub_soap_privacy_inplace(out) or out
    except Exception:
        pass
    return out


def _sync_problema_n_su_codici(
    codici: List[Dict[str, Any]],
    problemi: List[Dict[str, Any]],
) -> None:
    """Allinea problema_n su righe codici senza numero, usando descrizioni problema."""
    if not problemi:
        return
    valid_pn = {p.get("problema_n") for p in problemi if isinstance(p, dict)}
    for c in codici:
        if not isinstance(c, dict):
            continue
        if c.get("problema_n") in valid_pn:
            continue
        cond = _label_codice(c).lower()
        for p in problemi:
            if not isinstance(p, dict):
                continue
            if cond and cond[:40] in str(p.get("descrizione") or "").lower():
                c["problema_n"] = p.get("problema_n")
                break


def apply_assessment_da_codici_inplace(
    soap: Dict[str, Any],
    codici: List[Dict[str, Any]],
    **kwargs: Any,
) -> Dict[str, Any]:
    """Variante in-place su ``soap`` (ritorna la stessa dict aggiornata)."""
    merged = apply_assessment_da_codici(soap, codici, **kwargs)
    if isinstance(soap, dict) and isinstance(merged, dict):
        soap.clear()
        soap.update(merged)
    return soap
