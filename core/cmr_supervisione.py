# -*- coding: utf-8 -*-
"""Supervisione operatore del Clinical Medical Reasoning (CMR) Step 1."""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from core.clinical_extract_step1 import _as_clean_list

FLAG_CMR_SUPERVISIONATO = "cmr_supervisionato_operatore"

CMR_CAMPO_RAPP = "rappresentazione_del_problema"
CMR_CAMPI_LISTA = (
    "timeline_clinica",
    "fattori_contribuenti",
    "ipotesi_o_filoni_da_verificare",
    "incertezze_e_dati_da_verificare",
)
CMR_ETICHETTE = (
    (CMR_CAMPO_RAPP, "Rappresentazione del problema"),
    ("timeline_clinica", "Timeline clinica"),
    ("fattori_contribuenti", "Fattori contribuenti"),
    ("ipotesi_o_filoni_da_verificare", "Filoni clinici da verificare"),
    ("incertezze_e_dati_da_verificare", "Incertezze e dati da verificare"),
)

_RX_OG_CMR = re.compile(
    r"(?i)^("
    r"rappresentazione del problema \(sintesi step 1\):|"
    r"timeline:|"
    r"fattori contributivi:|"
    r"dato da chiarire/verificare:|"
    r"\[quadro clinico — sintesi\]"
    r")"
)


def _norm_key(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").lower())[:180]


_RX_BULLET = re.compile(r"^[-*•]\s+")
_RX_IPOTESI_PREFISSO = re.compile(
    r"^\[(?:ipotesi di lavoro|osservazione strutturata)[^\]]*\]\s*",
    re.I,
)
_RX_RAPP_OG = re.compile(
    r"(?i)^rappresentazione del problema(?:\s*\(sintesi step 1\))?\s*:\s*"
)


def _strip_list_bullet(s: str) -> str:
    return _RX_BULLET.sub("", str(s or "").strip()).strip()


def _norm_key_clinico(s: str) -> str:
    core = _strip_list_bullet(s)
    core = _RX_IPOTESI_PREFISSO.sub("", core).strip()
    return _norm_key(core)


def is_voce_osservazione_generica_cmr(s: str) -> bool:
    """True se la riga è una nota generica derivata dal merge CMR (con o senza bullet)."""
    return bool(_RX_OG_CMR.search(_strip_list_bullet(s)))


def merge_liste_cliniche_senza_duplicati(*liste: Any) -> List[str]:
    """Unisce liste di stringhe cliniche preservando l'ordine e senza duplicati normalizzati."""
    out: List[str] = []
    seen: set[str] = set()
    for lista in liste:
        if isinstance(lista, str):
            lista = [lista] if lista.strip() else []
        if not isinstance(lista, list):
            continue
        for x in lista:
            s = str(x or "").strip()
            if not s:
                continue
            k = _norm_key_clinico(s)
            if not k or k in seen:
                continue
            seen.add(k)
            out.append(s)
    return out


_LEGACY_CMR_IPOTESI = ("ipotesi_cliniche", "ipotesi_cliniche_step1")
_LEGACY_CMR_OSS = ("osservazioni_generiche_cmr",)


def _dedup_list(items: List[str], *, max_n: int = 0) -> List[str]:
    out: List[str] = []
    seen: set[str] = set()
    for x in items:
        s = str(x or "").strip()
        if not s:
            continue
        k = _norm_key(s)
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
        if max_n and len(out) >= max_n:
            break
    return out


def _cmr_sembr_legacy(src: Dict[str, Any]) -> bool:
    """True se il blob CMR usa chiavi pre-schema (es. bridge Copia operatore)."""
    if any(_as_clean_list(src.get(k)) for k in _LEGACY_CMR_IPOTESI):
        return True
    canon = bool(str(src.get(CMR_CAMPO_RAPP) or "").strip())
    canon = canon or any(_as_clean_list(src.get(k)) for k in CMR_CAMPI_LISTA)
    legacy_og = _as_clean_list(src.get("osservazioni_generiche"))
    return bool(legacy_og) and not canon


def _rappresentazione_da_legacy_cmr(src: Dict[str, Any]) -> str:
    """Sintesi apertura da ipotesi/valutazione legacy (VALUTAZIONE EVOLUTIVA Copia)."""
    candidati: List[str] = []
    for key in _LEGACY_CMR_IPOTESI + ("osservazioni_generiche",):
        candidati.extend(_as_clean_list(src.get(key)))
    candidati = _dedup_list(candidati, max_n=4)
    if not candidati:
        return ""
    if len(candidati) == 1:
        return candidati[0][:420]
    try:
        from core.clinical_narrative_flow import compose_motivo_lines_to_prose

        return compose_motivo_lines_to_prose(candidati[:3]).strip()[:420]
    except Exception:
        return ". ".join(candidati[:2])[:420]


def _espandi_cmr_legacy(src: Dict[str, Any]) -> Dict[str, Any]:
    """Mappa schema legacy → 5 campi canonici (in-place logico, non muta l'input)."""
    if not isinstance(src, dict) or not src:
        return {}
    out = dict(src)
    legacy_ip: List[str] = []
    for key in _LEGACY_CMR_IPOTESI:
        legacy_ip.extend(_as_clean_list(src.get(key)))
    legacy_og = _as_clean_list(src.get("osservazioni_generiche"))
    legacy_og_extra = _as_clean_list(src.get("osservazioni_generiche_cmr"))

    ipotesi = _dedup_list(
        _as_clean_list(out.get("ipotesi_o_filoni_da_verificare")) + legacy_ip
    )
    if ipotesi:
        out["ipotesi_o_filoni_da_verificare"] = ipotesi[:10]

    rapp = str(out.get(CMR_CAMPO_RAPP) or "").strip()
    if not rapp and (_cmr_sembr_legacy(src) or legacy_ip or legacy_og):
        rapp = _rappresentazione_da_legacy_cmr(src)
        if rapp:
            out[CMR_CAMPO_RAPP] = rapp

    if _cmr_sembr_legacy(src) or legacy_og_extra:
        fattori = _dedup_list(
            _as_clean_list(out.get("fattori_contribuenti"))
            + legacy_og
            + legacy_og_extra
        )
        if fattori:
            out["fattori_contribuenti"] = fattori[:10]

    for legacy_key, canon_key in (
        ("timeline", "timeline_clinica"),
        ("fattori_contributivi", "fattori_contribuenti"),
        ("incertezze", "incertezze_e_dati_da_verificare"),
    ):
        extra = _as_clean_list(src.get(legacy_key))
        if not extra:
            continue
        merged = _dedup_list(_as_clean_list(out.get(canon_key)) + extra)
        if merged:
            out[canon_key] = merged[:12]

    return out


def normalizza_cmr(raw: Any) -> Dict[str, Any]:
    """Normalizza il dict CMR ai 5 campi attesi (include migrazione schema legacy)."""
    src = raw if isinstance(raw, dict) else {}
    if src:
        src = _espandi_cmr_legacy(src)
    out: Dict[str, Any] = {}
    rapp = str(src.get(CMR_CAMPO_RAPP) or "").strip()
    if rapp:
        out[CMR_CAMPO_RAPP] = rapp
    for key in CMR_CAMPI_LISTA:
        items = _as_clean_list(src.get(key))
        if items:
            out[key] = items
    return out


def cmr_ha_contenuto(cmr: Any) -> bool:
    n = normalizza_cmr(cmr)
    return bool(n)


def cmr_a_campi_testo(cmr: Any) -> Dict[str, str]:
    """Serializza CMR per widget Streamlit (liste → una riga per voce)."""
    n = normalizza_cmr(cmr)
    return {
        CMR_CAMPO_RAPP: str(n.get(CMR_CAMPO_RAPP) or ""),
        "timeline_clinica": "\n".join(n.get("timeline_clinica") or []),
        "fattori_contribuenti": "\n".join(n.get("fattori_contribuenti") or []),
        "ipotesi_o_filoni_da_verificare": "\n".join(n.get("ipotesi_o_filoni_da_verificare") or []),
        "incertezze_e_dati_da_verificare": "\n".join(n.get("incertezze_e_dati_da_verificare") or []),
    }


def cmr_da_campi_testo(
    rappresentazione: str,
    timeline: str,
    fattori: str,
    ipotesi: str,
    incertezze: str,
) -> Dict[str, Any]:
    """Costruisce CMR da campi form (stringhe / textarea)."""

    def _lines(txt: str) -> List[str]:
        return [ln.strip() for ln in str(txt or "").replace("\r\n", "\n").split("\n") if ln.strip()]

    return normalizza_cmr(
        {
            CMR_CAMPO_RAPP: str(rappresentazione or "").strip(),
            "timeline_clinica": _lines(timeline),
            "fattori_contribuenti": _lines(fattori),
            "ipotesi_o_filoni_da_verificare": _lines(ipotesi),
            "incertezze_e_dati_da_verificare": _lines(incertezze),
        }
    )


def step1_stub_da_cmr(cmr: Dict[str, Any]) -> Dict[str, Any]:
    return {"clinical_medical_reasoning": normalizza_cmr(cmr)}


def estrai_cmr_da_clinical_source(clinical_source_json: Any) -> Tuple[Dict[str, Any], bool]:
    """Ritorna (cmr, supervisionato) da `clinical_source_json` analisi."""
    if not isinstance(clinical_source_json, dict):
        return {}, False
    cmr = normalizza_cmr(clinical_source_json.get("clinical_medical_reasoning"))
    sup = bool(clinical_source_json.get(FLAG_CMR_SUPERVISIONATO))
    return cmr, sup


def estrai_cmr_da_step1_snapshot(step1_snapshot: Any) -> Dict[str, Any]:
    if not isinstance(step1_snapshot, dict):
        return {}
    parsed = step1_snapshot.get("parsed")
    if isinstance(parsed, dict):
        cmr = normalizza_cmr(parsed.get("clinical_medical_reasoning"))
        if cmr_ha_contenuto(cmr):
            return cmr
        narr = str(step1_snapshot.get("narrativa") or parsed.get("narrativa_clinica_estratta") or "")
        cmr_n = cmr_da_narrativa_step1(narr)
        if cmr_ha_contenuto(cmr_n):
            return cmr_n
        return sintetizza_cmr_da_step1_parsed(parsed)
    return normalizza_cmr(step1_snapshot.get("clinical_medical_reasoning"))


_CMR_NARRATIVA_LABELS = {
    "rappresentazione del problema": CMR_CAMPO_RAPP,
    "timeline clinica": "timeline_clinica",
    "fattori contribuenti": "fattori_contribuenti",
    "ipotesi / filoni da verificare": "ipotesi_o_filoni_da_verificare",
    "ipotesi o filoni da verificare": "ipotesi_o_filoni_da_verificare",
    "incertezze e dati da verificare": "incertezze_e_dati_da_verificare",
}


def cmr_da_narrativa_step1(narrativa: str) -> Dict[str, Any]:
    """Estrae CMR dalla sezione narrativa Step 1 (### Clinical Medical Reasoning)."""
    text = str(narrativa or "").replace("\r\n", "\n")
    if not text.strip():
        return {}
    m = re.search(
        r"(?is)###\s*Clinical\s+Medical\s+Reasoning\s*\n(.*)(?=###\s|\Z)",
        text,
    )
    if not m:
        return {}
    block = m.group(1).strip()
    if not block:
        return {}
    raw: Dict[str, Any] = {}
    current_key: Optional[str] = None
    for line in block.split("\n"):
        ln = line.strip()
        if not ln:
            continue
        lm = re.match(r"^\*\*(.+?)\*\*\s*$", ln)
        if lm:
            label = lm.group(1).strip().lower()
            current_key = _CMR_NARRATIVA_LABELS.get(label)
            continue
        if not current_key:
            continue
        item = re.sub(r"^[-*•]\s*", "", ln).strip()
        if not item:
            continue
        if current_key == CMR_CAMPO_RAPP:
            raw[CMR_CAMPO_RAPP] = item if not raw.get(CMR_CAMPO_RAPP) else f"{raw[CMR_CAMPO_RAPP]} {item}"
        else:
            raw.setdefault(current_key, [])
            if isinstance(raw[current_key], list):
                raw[current_key].append(item)
    return normalizza_cmr(raw)


def sintetizza_cmr_da_step1_parsed(step1_parsed: Any) -> Dict[str, Any]:
    """
    Ricostruisce un CMR minimo da ``estratto_strutturato`` / narrativa quando
    ``clinical_medical_reasoning`` non è stato persistito (analisi legacy).
    """
    if not isinstance(step1_parsed, dict):
        return {}
    raw_cmr = step1_parsed.get("clinical_medical_reasoning")
    cmr = normalizza_cmr(raw_cmr)
    if cmr_ha_contenuto(cmr):
        if isinstance(raw_cmr, dict) and raw_cmr is not cmr:
            step1_parsed["clinical_medical_reasoning"] = cmr
        return cmr
    cmr_n = cmr_da_narrativa_step1(str(step1_parsed.get("narrativa_clinica_estratta") or ""))
    if cmr_ha_contenuto(cmr_n):
        return cmr_n

    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return {}
    sintomi = _as_clean_list(estr.get("sintomi_attuali"))
    storia = _as_clean_list(estr.get("storia_recente_problema_attuale"))
    evo = _as_clean_list(estr.get("evoluzione_rispetto_seduta_precedente"))
    farmaci = _as_clean_list(estr.get("farmaci_comorbidita_fattori_rischio"))
    reperti = _as_clean_list(estr.get("reperti_obiettivi_terapista"))
    incert = _as_clean_list(step1_parsed.get("uncertain_items") or [])

    rapp = ""
    if sintomi:
        try:
            from core.clinical_narrative_flow import compose_motivo_lines_to_prose

            rapp = compose_motivo_lines_to_prose(sintomi[:6]).strip()
        except Exception:
            rapp = str(sintomi[0]).strip()
    if not rapp and storia:
        rapp = str(storia[0]).strip()[:320]

    timeline: List[str] = []
    try:
        from core.step1_estratto_reorganize import _is_contenuto_o_in_anamnesi
    except Exception:
        _is_contenuto_o_in_anamnesi = None  # type: ignore
    anam_bucket = _as_clean_list(estr.get("anamnesi_patologica_remota"))
    for source, bucket in (
        ("other", evo),
        ("other", storia),
        ("anamnesi", anam_bucket),
    ):
        for x in bucket[:4]:
            if not x or x in timeline:
                continue
            if (
                source == "anamnesi"
                and _is_contenuto_o_in_anamnesi
                and _is_contenuto_o_in_anamnesi(str(x))
            ):
                continue
            timeline.append(x)
    timeline = timeline[:10]

    fattori = farmaci[:6]
    for x in reperti[:3]:
        if re.search(r"(?i)\b(postur|biomecc|carico|lavoro|stress)\b", x):
            fattori.append(x)
    fattori = list(dict.fromkeys(fattori))[:8]

    incertezze: List[str] = []
    for u in incert:
        if isinstance(u, dict):
            t = str(u.get("testo") or u.get("motivo") or "").strip()
        else:
            t = str(u or "").strip()
        if t:
            incertezze.append(t)
    incertezze = incertezze[:8]

    return normalizza_cmr(
        {
            CMR_CAMPO_RAPP: rapp,
            "timeline_clinica": timeline,
            "fattori_contribuenti": fattori,
            "incertezze_e_dati_da_verificare": incertezze,
        }
    )


_STEP1_CAMPI_OVERLAY_EXTRACT = (
    "uncertain_items",
    "chiarimenti_lateralita",
    "chiarimenti_motivazione_intervento",
    "dubbi_risolti",
    "clinical_medical_reasoning",
    "estratto_strutturato",
)


def carica_step1_parsed_unificato(
    *,
    clinical_source_json: Any = None,
    step1_snapshot: Any = None,
    step1_clinical_extract_json: Any = None,
) -> Optional[Dict[str, Any]]:
    """Unifica le sorgenti Step 1 disponibili per CMR e motivo seduta."""
    candidati: List[Dict[str, Any]] = []

    def _push(raw: Any) -> None:
        if isinstance(raw, dict) and raw:
            candidati.append(raw)

    if isinstance(step1_snapshot, dict):
        parsed = step1_snapshot.get("parsed")
        if isinstance(parsed, dict):
            _push(parsed)
        narr = str(step1_snapshot.get("narrativa") or "").strip()
        if narr and candidati:
            candidati[0].setdefault("narrativa_clinica_estratta", narr)
        elif narr:
            _push({"narrativa_clinica_estratta": narr})

    if isinstance(step1_clinical_extract_json, dict):
        _push(step1_clinical_extract_json)

    if isinstance(clinical_source_json, dict):
        if clinical_source_json.get("clinical_medical_reasoning") or clinical_source_json.get(
            "estratto_strutturato"
        ):
            _push(clinical_source_json)
        elif clinical_source_json.get("facts"):
            _push(clinical_source_json)

    if not candidati:
        return None

    out: Dict[str, Any] = {}
    for c in candidati:
        for k, v in c.items():
            if v is None:
                continue
            if k not in out or not out.get(k):
                out[k] = v
            elif k == "clinical_medical_reasoning" and isinstance(v, dict):
                merged = normalizza_cmr(out.get(k))
                extra = normalizza_cmr(v)
                if not merged and extra:
                    out[k] = extra
    if not out.get("clinical_medical_reasoning") and not out.get("estratto_strutturato"):
        synth = sintetizza_cmr_da_step1_parsed(out)
        if cmr_ha_contenuto(synth):
            out["clinical_medical_reasoning"] = synth
    # L'estratto colloquio (post-dubbi operatore) ha priorità sullo snapshot congelato.
    if isinstance(step1_clinical_extract_json, dict):
        for key in _STEP1_CAMPI_OVERLAY_EXTRACT:
            if key in step1_clinical_extract_json:
                out[key] = step1_clinical_extract_json[key]
    return out or None


def risolvi_cmr_per_analisi(
    *,
    clinical_source_json: Any = None,
    step1_snapshot: Any = None,
    step1_clinical_extract_json: Any = None,
    step1_parsed: Any = None,
) -> Tuple[Dict[str, Any], bool, str]:
    """
    Carica CMR per UI/salvataggio.
    Ritorna (cmr, supervisionato, fonte).
    """
    cmr_cs, sup = estrai_cmr_da_clinical_source(clinical_source_json)
    if cmr_cs:
        return cmr_cs, sup, "clinical_source"

    if isinstance(step1_parsed, dict):
        cmr = sintetizza_cmr_da_step1_parsed(step1_parsed)
        if cmr_ha_contenuto(cmr):
            return cmr, False, "step1_unificato"

    cmr_s1 = estrai_cmr_da_step1_snapshot(step1_snapshot)
    if cmr_s1:
        return cmr_s1, False, "step1_snapshot"

    if isinstance(step1_clinical_extract_json, dict):
        cmr = sintetizza_cmr_da_step1_parsed(step1_clinical_extract_json)
        if cmr_ha_contenuto(cmr):
            return cmr, False, "step1_extract"

    return {}, False, "assente"


def aggiorna_clinical_source_con_cmr(
    clinical_source: Optional[Dict[str, Any]],
    cmr: Dict[str, Any],
    *,
    supervisionato: bool = True,
) -> Dict[str, Any]:
    """Merge CMR supervisionato nel blob `clinical_source_json`."""
    base = copy.deepcopy(clinical_source) if isinstance(clinical_source, dict) else {}
    base["clinical_medical_reasoning"] = normalizza_cmr(cmr)
    if supervisionato:
        base[FLAG_CMR_SUPERVISIONATO] = True
    return base


def merge_clinical_source_preservando_cmr_supervisionato(
    nuovo: Optional[Dict[str, Any]],
    precedente: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Alla rianalisi Step 1: mantieni CMR supervisionato dall'operatore se presente.
    """
    out = copy.deepcopy(nuovo) if isinstance(nuovo, dict) else {}
    if not isinstance(precedente, dict) or not precedente.get(FLAG_CMR_SUPERVISIONATO):
        return out
    cmr_prev = normalizza_cmr(precedente.get("clinical_medical_reasoning"))
    if not cmr_prev:
        return out
    out["clinical_medical_reasoning"] = cmr_prev
    out[FLAG_CMR_SUPERVISIONATO] = True
    return out


def _ipotesi_da_cmr(cmr: Any) -> set[str]:
    n = normalizza_cmr(cmr)
    return {_norm_key_clinico(x) for x in (n.get("ipotesi_o_filoni_da_verificare") or [])}


def _incertezze_da_cmr(cmr: Any) -> set[str]:
    n = normalizza_cmr(cmr)
    return {_norm_key_clinico(x) for x in (n.get("incertezze_e_dati_da_verificare") or [])}


def _chiavi_rappresentazione_cmr(rapp: str) -> set[str]:
    rapp = str(rapp or "").strip()
    if not rapp:
        return set()
    keys = {_norm_key_clinico(rapp)}
    keys.add(
        _norm_key_clinico(f"Rappresentazione del problema (sintesi Step 1): {rapp}")
    )
    return keys


def _linea_duplica_rappresentazione_cmr(line: str, rapp_keys: set[str]) -> bool:
    if not rapp_keys:
        return False
    core = _strip_list_bullet(line)
    if _norm_key_clinico(core) in rapp_keys:
        return True
    body = _RX_RAPP_OG.sub("", core).strip()
    return bool(body) and _norm_key_clinico(body) in rapp_keys


def rimuovi_rappresentazione_cmr_duplicata_in_og(
    assessment: Dict[str, Any],
    cmr: Any,
) -> None:
    """Toglie note generiche che ripetono la rappresentazione CMR (con o senza prefisso Step 1)."""
    if not isinstance(assessment, dict):
        return
    rapp = str(normalizza_cmr(cmr).get(CMR_CAMPO_RAPP) or "").strip()
    rapp_keys = _chiavi_rappresentazione_cmr(rapp)
    if not rapp_keys:
        return
    og = assessment.get("osservazioni_generiche")
    if isinstance(og, str):
        og = [og] if og.strip() else []
    elif not isinstance(og, list):
        og = []
    assessment["osservazioni_generiche"] = [
        x
        for x in og
        if x and not _linea_duplica_rappresentazione_cmr(str(x), rapp_keys)
    ]


def rimuovi_tracce_cmr_da_assessment(
    assessment: Dict[str, Any],
    cmr_precedente: Optional[Dict[str, Any]] = None,
) -> None:
    """Rimuove voci Assessment derivate da un merge CMR precedente (in-place)."""
    if not isinstance(assessment, dict):
        return

    og = assessment.get("osservazioni_generiche")
    if isinstance(og, str):
        og = [og] if og.strip() else []
    elif not isinstance(og, list):
        og = []
    assessment["osservazioni_generiche"] = [
        x for x in og if x and not is_voce_osservazione_generica_cmr(str(x))
    ]

    ip_prev = _ipotesi_da_cmr(cmr_precedente)
    if ip_prev:
        ip = assessment.get("ipotesi_diagnostiche")
        if isinstance(ip, str):
            ip = [ip] if ip.strip() else []
        elif not isinstance(ip, list):
            ip = []
        assessment["ipotesi_diagnostiche"] = [
            x for x in ip if _norm_key_clinico(x) not in ip_prev
        ]


def rimuovi_tracce_cmr_da_plan(
    plan: Dict[str, Any],
    cmr_precedente: Optional[Dict[str, Any]] = None,
) -> None:
    """Rimuove follow-up derivati da incertezze CMR precedenti (in-place)."""
    if not isinstance(plan, dict):
        return
    inc_prev = _incertezze_da_cmr(cmr_precedente)
    if not inc_prev:
        return
    sug = plan.get("suggerimenti_terapeutici")
    if isinstance(sug, str):
        sug = [sug] if sug.strip() else []
    elif not isinstance(sug, list):
        sug = []

    def _keep(item: Any) -> bool:
        s = str(item or "").strip()
        if not s.lower().startswith("verifica/follow-up:"):
            return True
        core = re.sub(r"(?i)^verifica/follow-up:\s*", "", s).strip()
        return _norm_key_clinico(core) not in inc_prev

    plan["suggerimenti_terapeutici"] = [x for x in sug if _keep(x)]


def compacta_voci_assessment_da_cmr(
    assessment: Dict[str, Any],
    cmr: Optional[Dict[str, Any]] = None,
) -> None:
    """
    Ripulisce ipotesi e note generiche da duplicati CMR (in-place, senza reinserire).
    Utile in modifica Assessment su dati già salvati con merge ripetuti.
    """
    if not isinstance(assessment, dict):
        return
    rimuovi_tracce_cmr_da_assessment(assessment, cmr)
    if cmr:
        rimuovi_rappresentazione_cmr_duplicata_in_og(assessment, cmr)
    for key in ("osservazioni_generiche", "ipotesi_diagnostiche"):
        val = assessment.get(key)
        if val:
            assessment[key] = merge_liste_cliniche_senza_duplicati(val)


def propaga_cmr_in_assessment_plan(
    assessment: Dict[str, Any],
    plan: Dict[str, Any],
    cmr: Dict[str, Any],
) -> None:
    """
    Propaga CMR verso ipotesi, note generiche e follow-up in P.
    Idempotente: rimuove le tracce CMR esistenti prima di reinserire (no accumulo).
    """
    if not isinstance(assessment, dict) or not isinstance(plan, dict):
        return
    cmr_norm = normalizza_cmr(cmr)
    if not cmr_ha_contenuto(cmr_norm):
        return

    rimuovi_tracce_cmr_da_assessment(assessment, cmr_norm)
    rimuovi_rappresentazione_cmr_duplicata_in_og(assessment, cmr_norm)
    rimuovi_tracce_cmr_da_plan(plan, cmr_norm)

    rapp = str(cmr_norm.get(CMR_CAMPO_RAPP) or "").strip()
    timeline = _as_clean_list(cmr_norm.get("timeline_clinica"))
    fatt = _as_clean_list(cmr_norm.get("fattori_contribuenti"))
    ipotesi_cmr = _as_clean_list(cmr_norm.get("ipotesi_o_filoni_da_verificare"))
    incert = _as_clean_list(cmr_norm.get("incertezze_e_dati_da_verificare"))

    extra_og: List[str] = []
    if rapp:
        extra_og.append(f"Rappresentazione del problema (sintesi Step 1): {rapp}")
    extra_og.extend(f"Timeline: {t}" for t in timeline[:12])
    extra_og.extend(f"Fattori contributivi: {t}" for t in fatt[:10])
    extra_og.extend(f"Dato da chiarire/verificare: {t}" for t in incert[:8])

    def _as_list(val: Any) -> List[Any]:
        if isinstance(val, str):
            return [val] if val.strip() else []
        if isinstance(val, list):
            return val
        return []

    if extra_og:
        assessment["osservazioni_generiche"] = merge_liste_cliniche_senza_duplicati(
            _as_list(assessment.get("osservazioni_generiche")),
            extra_og,
        )

    if ipotesi_cmr:
        assessment["ipotesi_diagnostiche"] = merge_liste_cliniche_senza_duplicati(
            _as_list(assessment.get("ipotesi_diagnostiche")),
            ipotesi_cmr,
        )
    # Binario A: incertezze CMR restano in Assessment («Dato da chiarire/verificare»),
    # non in Plan.suggerimenti_terapeutici.


def applica_cmr_supervisione_a_soap(
    soap: Dict[str, Any],
    cmr: Dict[str, Any],
    codici: Optional[List[Dict[str, Any]]] = None,
    *,
    cmr_precedente: Optional[Dict[str, Any]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
    master: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Propaga CMR supervisionato verso Assessment (e note P) e rigenera
    ``valutazione_interpretativa``.
    """
    if not isinstance(soap, dict):
        return soap or {}
    out = copy.deepcopy(soap)
    ass = out.get("assessment")
    if not isinstance(ass, dict):
        ass = {}
        out["assessment"] = ass
    plan = out.get("plan")
    if not isinstance(plan, dict):
        plan = {}
        out["plan"] = plan

    cmr_norm = normalizza_cmr(cmr)
    try:
        from core.lateralita_chiarimenti_anamnesi import patch_cmr_lateralita_confermata

        cmr_norm = patch_cmr_lateralita_confermata(
            cmr_norm, step1_parsed, master=master
        )
    except Exception:
        pass
    step1 = step1_parsed if isinstance(step1_parsed, dict) else step1_stub_da_cmr(cmr_norm)

    rimuovi_tracce_cmr_da_assessment(ass, cmr_precedente)
    rimuovi_tracce_cmr_da_plan(plan, cmr_precedente)

    propaga_cmr_in_assessment_plan(ass, plan, cmr_norm)

    try:
        from core.assessment_referto_compose import build_valutazione_interpretativa
        from core.lateralita_chiarimenti_anamnesi import patch_assessment_lateralita_confermata

        problemi = ass.get("problemi_clinici") if isinstance(ass.get("problemi_clinici"), list) else []
        ass["valutazione_interpretativa"] = build_valutazione_interpretativa(
            out,
            codici=codici,
            step1_parsed=step1,
            problemi=problemi,
            master=master,
        )
        ass = patch_assessment_lateralita_confermata(ass, step1, master=master)
    except Exception:
        pass

    out["assessment"] = ass
    out["plan"] = plan
    return out
