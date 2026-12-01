# -*- coding: utf-8 -*-
"""
Priorita clinico-funzionali (Plan P) - schema, read helpers, confirm!=prescribe.

Phase A/B shipped then **selectively disabled** (Daniele 2026-10-18): auto
generation + UI/PDF dump of priorita / obiettivi / evidenze lunghe are OFF by
default. Schema + JSON recovery + confirm!=prescribe helpers stay.

Safety gates (#25-#29, #27 autocura) live outside this module and remain active.
Future Rehab Evidence = separate on-demand module - not implemented here.

Env overrides (tests / controlled re-enable):
  ANETOMY_PRIORITA_CF_GENERATE=1
  ANETOMY_PRIORITA_CF_DISPLAY=1
"""

from __future__ import annotations

import copy
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

CHIAVE_PRIORITA = "priorita_clinico_funzionali"
CHIAVE_FLAG_VERIFICA = "_flag_verifica_clinica"

# Selective rollback defaults (product): hide + no auto-generate.
# Do NOT wipe ``plan.priorita_clinico_funzionali`` from historical JSON.
_PRIORITA_CF_AUTO_GENERATE_DEFAULT = False
_PRIORITA_CF_AUTO_DISPLAY_DEFAULT = False


def _env_flag(name: str, default: bool) -> bool:
    raw = str(os.environ.get(name, "") or "").strip().lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    return bool(default)


def priorita_cf_auto_generate_enabled() -> bool:
    """True solo se generazione automatica / Rigenera sono riabilitate."""
    return _env_flag("ANETOMY_PRIORITA_CF_GENERATE", _PRIORITA_CF_AUTO_GENERATE_DEFAULT)


def priorita_cf_auto_display_enabled() -> bool:
    """True solo se UI/PDF/revisione possono mostrare priorita CF."""
    return _env_flag("ANETOMY_PRIORITA_CF_DISPLAY", _PRIORITA_CF_AUTO_DISPLAY_DEFAULT)

STATO_PROPOSTA = "proposta_ai_da_validare"
STATO_CONFERMATA = "confermata"
STATO_MODIFICATA = "modificata"
STATO_ESCLUSA = "esclusa"

STATI_VALIDI = frozenset(
    {STATO_PROPOSTA, STATO_CONFERMATA, STATO_MODIFICATA, STATO_ESCLUSA}
)

HEADER_PRIORITA_CF = (
    "Priorità clinico-funzionali – Analisi AI da validare"
)
HEADER_PRIORITA_CF_REVIEW = (
    "Priorità clinico-funzionali (AI da validare — non sono direttive terapeutiche)"
)
LABEL_EVIDENZE = "Evidenze cliniche (fonte)"
EMPTY_PRIORITA_CF_REVIEW = (
    "Nessuna priorità clinico-funzionale da validare — "
    "il blocco Evidenze compare quando esistono priorità"
)
LABEL_INTERVENTI_LEGACY = (
    "Interventi in seduta (storico - provenienza non verificabile come priorita AI)"
)
LABEL_INTERVENTI_DOCUMENTATI = "Interventi in seduta (documentati / storico)"

_RX_TECNICA_VIETATA = re.compile(
    r"(?i)\b("
    r"mobilizzazione|manipolazione|rilascio\s+miofasciale|"
    r"trattamento\s+del|hvla|met\b|stretching\s+guidato|"
    r"esercizi?\s+(?:attivi|passivi)|sedute?\s+di|"
    r"massoterapia|tecarterapia|onde\s+d['\u2019]?\s*urto"
    r")\b"
)

_CAMPI_SNAPSHOT_PRESCRITTIVI = (
    "terapie_prescritte",
    "indicazioni_terapista",
    "note_prescrizione",
    "interventi_in_seduta",
    "raccomandazioni_immediate",
    "esercizi_autocura",
)

_FONTI_ALIAS = {
    "subjective.descrizione_sintomi": "S / sintomi",
    "subjective.storia_clinica": "S / anamnesi",
    "subjective.fattori_aggravanti": "S / aggravanti",
    "subjective.fattori_allevianti": "S / allevianti",
    "subjective": "S",
    "objective.limitazioni_funzionali": "O / limitazioni",
    "objective.disfunzioni_somatiche": "O / DS",
    "objective.segni_clinici": "O / segni",
    "objective.osservazioni_esame": "O / esame",
    "objective.trigger_points": "O / TP",
    "objective.range_of_motion": "O / ROM",
    "objective": "O",
    "assessment": "A",
    "assessment.sintesi_clinica": "A / sintesi",
    "grezzo": "colloquio grezzo",
}


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _new_id() -> str:
    return f"pcf_{uuid.uuid4().hex[:12]}"


def lista_priorita_cf(plan: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Read helper: ``[]`` se campo assente; normalizza voci note."""
    plan = plan if isinstance(plan, dict) else {}
    raw = plan.get(CHIAVE_PRIORITA)
    if not isinstance(raw, list):
        return []
    out: List[Dict[str, Any]] = []
    for item in raw:
        norm = normalizza_voce_priorita(item)
        if norm:
            out.append(norm)
    return out


def ensure_priorita_cf(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Garantisce ``plan.priorita_clinico_funzionali`` come lista (anche vuota)."""
    if not isinstance(plan, dict):
        return []
    voci = lista_priorita_cf(plan)
    plan[CHIAVE_PRIORITA] = voci
    return voci


def normalizza_evidenza(item: Any) -> Optional[Dict[str, Any]]:
    """Singola evidenza: testo obbligatorio; fonte identificabile se presente."""
    if isinstance(item, dict):
        testo = str(item.get("testo") or "").strip()
        if not testo:
            return None
        fonte = str(item.get("fonte") or "").strip() or None
        return {
            "testo": testo,
            "fonte": fonte,
            "ref": item.get("ref"),
        }
    t = str(item or "").strip()
    if not t:
        return None
    return {"testo": t, "fonte": None, "ref": None}


def format_fonte_evidenza(fonte: Optional[str]) -> str:
    """Etichetta leggibile della fonte (identificabile per l'operatore)."""
    f = str(fonte or "").strip()
    if not f:
        return "fonte non specificata"
    return _FONTI_ALIAS.get(f, f)


def format_evidenza_riga(evidenza: Dict[str, Any]) -> str:
    """Una riga: testo + fonte identificabile."""
    if not isinstance(evidenza, dict):
        return ""
    testo = str(evidenza.get("testo") or "").strip()
    if not testo:
        return ""
    fonte_lab = format_fonte_evidenza(evidenza.get("fonte"))
    ref = evidenza.get("ref")
    extra = f" ref={ref}" if ref not in (None, "") else ""
    return f"{testo} [{fonte_lab}{extra}]"


def lista_evidenze_formattate(voce: Dict[str, Any], *, max_n: int = 8) -> List[str]:
    """Lista di stringhe evidenza+fonte per UI/PDF (first-class)."""
    out: List[str] = []
    for e in (voce.get("evidenze") or [])[: max(0, int(max_n))]:
        if isinstance(e, dict):
            line = format_evidenza_riga(e)
        else:
            line = format_evidenza_riga({"testo": e, "fonte": None})
        if line:
            out.append(line)
    return out


def normalizza_voce_priorita(item: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(item, dict):
        return None
    distretto = str(item.get("distretto_funzione") or "").strip()
    if not distretto:
        return None
    stato = str(item.get("stato") or STATO_PROPOSTA).strip()
    if stato not in STATI_VALIDI:
        stato = STATO_PROPOSTA
    evidenze: List[Dict[str, Any]] = []
    for e in item.get("evidenze") or []:
        norm_e = normalizza_evidenza(e)
        if norm_e:
            evidenze.append(norm_e)
    aspetti = item.get("aspetti_da_approfondire") or []
    if isinstance(aspetti, str):
        aspetti = [aspetti] if aspetti.strip() else []
    elif not isinstance(aspetti, list):
        aspetti = []
    aspetti = [str(a).strip() for a in aspetti if str(a).strip()]
    relazioni = item.get("relazioni_ipotesi") or []
    if not isinstance(relazioni, list):
        relazioni = []
    knt = item.get("knt") if isinstance(item.get("knt"), dict) else {}
    meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
    lat = item.get("lateralita")
    if lat is not None:
        lat_s = str(lat).strip().lower() or None
        if lat_s in ("", "none", "null"):
            lat_s = None
    else:
        lat_s = None
    return {
        "id": str(item.get("id") or "").strip() or _new_id(),
        "distretto_funzione": distretto,
        "lateralita": lat_s,
        "evidenze": evidenze,
        "rilevanza_funzionale": str(item.get("rilevanza_funzionale") or "").strip(),
        "aspetti_da_approfondire": aspetti,
        "obiettivo_funzionale": str(item.get("obiettivo_funzionale") or "").strip(),
        "relazioni_ipotesi": relazioni,
        "knt": {
            "criteri_usati": list(knt.get("criteri_usati") or []),
            "analisi_eseguite": list(knt.get("analisi_eseguite") or []),
        },
        "stato": stato,
        "flag_verifica": item.get("flag_verifica"),
        "meta": {
            "generato_da": meta.get("generato_da") or "priorita_cf_v1",
            "generato_at": meta.get("generato_at"),
            "confermato_at": meta.get("confermato_at"),
            "confermato_da_user_id": meta.get("confermato_da_user_id"),
            "modificato_at": meta.get("modificato_at"),
            "escluso_at": meta.get("escluso_at"),
        },
    }


def voce_contiene_tecnica_vietata(voce: Dict[str, Any]) -> bool:
    """True se testo priorita contiene lessico tecnico/prescrittivo vietato."""
    blobs: List[str] = [
        str(voce.get("distretto_funzione") or ""),
        str(voce.get("rilevanza_funzionale") or ""),
        str(voce.get("obiettivo_funzionale") or ""),
    ]
    for e in voce.get("evidenze") or []:
        if isinstance(e, dict):
            blobs.append(str(e.get("testo") or ""))
        else:
            blobs.append(str(e or ""))
    for a in voce.get("aspetti_da_approfondire") or []:
        blobs.append(str(a or ""))
    return bool(_RX_TECNICA_VIETATA.search(" ".join(blobs)))


def priorita_visibili_ui(
    plan: Optional[Dict[str, Any]],
    *,
    includi_esclusa: bool = False,
    force: bool = False,
) -> List[Dict[str, Any]]:
    """Voci per UI/PDF. Con display OFF restituisce ``[]`` (JSON resta intatto).

    ``force=True`` bypassa il flag (recovery / test interni).
    """
    if not force and not priorita_cf_auto_display_enabled():
        return []
    voci = lista_priorita_cf(plan)
    if includi_esclusa:
        return voci
    return [v for v in voci if v.get("stato") != STATO_ESCLUSA]


def priorita_confermate(plan: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        v
        for v in lista_priorita_cf(plan)
        if v.get("stato") in (STATO_CONFERMATA, STATO_MODIFICATA)
    ]


def format_voce_priorita_display(voce: Dict[str, Any]) -> str:
    """Riga compatta (distretto / rilevanza / obiettivo / stato). Evidenze a parte."""
    dist = str(voce.get("distretto_funzione") or "").strip()
    lat = voce.get("lateralita")
    if lat:
        dist = f"{dist} ({lat})"
    parts = [dist]
    ril = str(voce.get("rilevanza_funzionale") or "").strip()
    if ril:
        parts.append(ril)
    ob = str(voce.get("obiettivo_funzionale") or "").strip()
    if ob:
        parts.append(f"Obiettivo: {ob}")
    stato = str(voce.get("stato") or STATO_PROPOSTA)
    parts.append(f"Stato: {stato.replace('_', ' ')}")
    return " - ".join(p for p in parts if p)


def format_voce_priorita_multiline(voce: Dict[str, Any]) -> str:
    """Blocco multi-riga con evidenze prominent (SOAP PDF / review)."""
    lines: List[str] = []
    head = format_voce_priorita_display(voce)
    if head:
        lines.append(head)
    evid = lista_evidenze_formattate(voce)
    if evid:
        lines.append(f"{LABEL_EVIDENZE}:")
        for e in evid:
            lines.append(f"  - {e}")
    else:
        lines.append(f"{LABEL_EVIDENZE}: (nessuna evidenza con fonte)")
    aspetti = voce.get("aspetti_da_approfondire") or []
    if aspetti:
        lines.append("Aspetti da approfondire: " + "; ".join(str(a) for a in aspetti))
    flag = voce.get("flag_verifica")
    if flag:
        lines.append(f"Flag verifica: {flag}")
    return "\n".join(lines)


def format_priorita_per_review_print(plan: Optional[Dict[str, Any]]) -> List[str]:
    """Bullet testuali da priorita (mai da interventi_in_seduta); evidenze in chiaro.

    Con display OFF: ``[]`` anche se il JSON storico ha priorita (non wipe).
    """
    if not priorita_cf_auto_display_enabled():
        return []
    out: List[str] = []
    for v in priorita_visibili_ui(plan, includi_esclusa=False, force=True):
        out.append(format_voce_priorita_multiline(v))
    return out


def snapshot_campi_prescrittivi(plan: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Copia deep dei soli campi che confirm non deve mutare."""
    plan = plan if isinstance(plan, dict) else {}
    return {k: copy.deepcopy(plan.get(k)) for k in _CAMPI_SNAPSHOT_PRESCRITTIVI}


def assert_confirm_non_prescribe(
    before: Dict[str, Any], after: Optional[Dict[str, Any]]
) -> None:
    """Raises AssertionError se confirm ha toccato canali prescrittivi."""
    after = after if isinstance(after, dict) else {}
    for k in _CAMPI_SNAPSHOT_PRESCRITTIVI:
        if before.get(k) != after.get(k):
            raise AssertionError(
                f"confirm!=prescribe violato: campo {k!r} mutato"
            )


def _trova_indice(plan: Dict[str, Any], priorita_id: str) -> int:
    ensure_priorita_cf(plan)
    for i, v in enumerate(plan[CHIAVE_PRIORITA]):
        if str(v.get("id") or "") == str(priorita_id):
            return i
    return -1


def conferma_priorita(
    plan: Dict[str, Any],
    priorita_id: str,
    *,
    user_id: Any = None,
) -> bool:
    """
    Valida solo il ragionamento clinico-funzionale (stato->confermata).

    Non scrive terapie / indicazioni / interventi. Non chiama
    ``applica_prescrizione_a_plan``.
    """
    if not isinstance(plan, dict) or not priorita_id:
        return False
    before = snapshot_campi_prescrittivi(plan)
    idx = _trova_indice(plan, priorita_id)
    if idx < 0:
        return False
    voce = dict(plan[CHIAVE_PRIORITA][idx])
    meta = dict(voce.get("meta") or {})
    voce["stato"] = STATO_CONFERMATA
    meta["confermato_at"] = _utcnow_iso()
    if user_id is not None:
        meta["confermato_da_user_id"] = user_id
    voce["meta"] = meta
    plan[CHIAVE_PRIORITA][idx] = voce
    assert_confirm_non_prescribe(before, plan)
    return True


def escludi_priorita(plan: Dict[str, Any], priorita_id: str) -> bool:
    if not isinstance(plan, dict) or not priorita_id:
        return False
    before = snapshot_campi_prescrittivi(plan)
    idx = _trova_indice(plan, priorita_id)
    if idx < 0:
        return False
    voce = dict(plan[CHIAVE_PRIORITA][idx])
    meta = dict(voce.get("meta") or {})
    voce["stato"] = STATO_ESCLUSA
    meta["escluso_at"] = _utcnow_iso()
    voce["meta"] = meta
    plan[CHIAVE_PRIORITA][idx] = voce
    assert_confirm_non_prescribe(before, plan)
    return True


def modifica_priorita(
    plan: Dict[str, Any],
    priorita_id: str,
    *,
    distretto_funzione: Optional[str] = None,
    lateralita: Optional[str] = None,
    rilevanza_funzionale: Optional[str] = None,
    obiettivo_funzionale: Optional[str] = None,
    aspetti_da_approfondire: Optional[Sequence[str]] = None,
) -> bool:
    """Aggiorna campi clinico-funzionali; stato->modificata. Mai prescrittivo."""
    if not isinstance(plan, dict) or not priorita_id:
        return False
    before = snapshot_campi_prescrittivi(plan)
    idx = _trova_indice(plan, priorita_id)
    if idx < 0:
        return False
    voce = dict(plan[CHIAVE_PRIORITA][idx])
    if distretto_funzione is not None:
        d = str(distretto_funzione).strip()
        if d:
            voce["distretto_funzione"] = d
    if lateralita is not None:
        lat = str(lateralita).strip().lower() or None
        voce["lateralita"] = lat if lat not in ("", "none", "null") else None
    if rilevanza_funzionale is not None:
        voce["rilevanza_funzionale"] = str(rilevanza_funzionale).strip()
    if obiettivo_funzionale is not None:
        voce["obiettivo_funzionale"] = str(obiettivo_funzionale).strip()
    if aspetti_da_approfondire is not None:
        voce["aspetti_da_approfondire"] = [
            str(a).strip() for a in aspetti_da_approfondire if str(a).strip()
        ]
    if voce_contiene_tecnica_vietata(voce):
        return False
    meta = dict(voce.get("meta") or {})
    voce["stato"] = STATO_MODIFICATA
    meta["modificato_at"] = _utcnow_iso()
    voce["meta"] = meta
    plan[CHIAVE_PRIORITA][idx] = voce
    assert_confirm_non_prescribe(before, plan)
    return True


def interventi_legacy_label(plan: Optional[Dict[str, Any]]) -> Optional[str]:
    """
    Soft-label per SOAP storiche con sole tecniche in ``interventi_in_seduta``
    e senza priorita CF: non sono priorita AI e non vanno auto-validate.
    """
    plan = plan if isinstance(plan, dict) else {}
    if lista_priorita_cf(plan):
        return None
    raw = plan.get("interventi_in_seduta") or plan.get("raccomandazioni_immediate")
    if isinstance(raw, list) and any(str(x).strip() for x in raw):
        return LABEL_INTERVENTI_LEGACY
    if isinstance(raw, str) and raw.strip():
        return LABEL_INTERVENTI_LEGACY
    return None


def soap_pdf_etichetta_interventi(plan: Optional[Dict[str, Any]]) -> str:
    """Etichetta SOAP PDF: storico non verificabile vs documentati."""
    legacy = interventi_legacy_label(plan)
    if legacy:
        return legacy
    return LABEL_INTERVENTI_DOCUMENTATI


def _as_dict(x: Any) -> Dict[str, Any]:
    return x if isinstance(x, dict) else {}


def _as_text(x: Any) -> str:
    if x is None:
        return ""
    if isinstance(x, list):
        parts = []
        for item in x:
            if isinstance(item, dict):
                parts.append(
                    " ".join(
                        str(item.get(k) or "")
                        for k in (
                            "descrizione",
                            "testo",
                            "note",
                            "distretto_osservazione",
                            "sede",
                        )
                        if item.get(k)
                    )
                )
            else:
                parts.append(str(item))
        return "\n".join(p for p in parts if p.strip())
    return str(x)


# Domini clinico-funzionali (corpus-general). Pattern = sede anatomica; sintomi
# richiesti separatamente per non elevare menzioni educative.
_DOMINI_CF: Sequence[Dict[str, Any]] = (
    {
        "key": "cervicale",
        "label": "Cervicale",
        "funzione": "mobilita e controllo del capo",
        "rx": re.compile(
            r"(?i)\b(cervical\w*|rachide\s+cervical\w*|collo\b|movimenti?\s+del\s+capo|"
            r"estensione\s+del\s+capo|rotazione\s+(?:del\s+)?capo)\b"
        ),
    },
    {
        "key": "cranio_atm",
        "label": "ATM / masticazione",
        "funzione": "masticazione e tolleranza ATM",
        "rx": re.compile(
            r"(?i)\b(atm\b|articolazione\s+temporo\w*|masticaz\w*|trigemin\w*|"
            r"cibi\s+dur\w*|brux\w*|serrat\w*)\b"
        ),
    },
    {
        "key": "dorsale",
        "label": "Dorsale",
        "funzione": "mobilita toracica",
        "rx": re.compile(r"(?i)\b(dorsal\w*|toracic\w*|rachide\s+dorsal\w*)\b"),
    },
    {
        "key": "lombare",
        "label": "Lombare",
        "funzione": "mobilita e carico lombare",
        "rx": re.compile(
            r"(?i)\b(lombar\w*|lombalg\w*|mal\s+di\s+schiena|rachide\s+lombar\w*)\b"
        ),
    },
    {
        "key": "spalla",
        "label": "Spalla",
        "funzione": "mobilita di spalla",
        "rx": re.compile(r"(?i)\b(spall\w*|scapol\w*|acromion\w*)\b"),
    },
    {
        "key": "gomito",
        "label": "Gomito",
        "funzione": "mobilita di gomito",
        "rx": re.compile(r"(?i)\b(gomit\w*|epicondil\w*)\b"),
    },
    {
        "key": "polso_mano",
        "label": "Polso / mano",
        "funzione": "mobilita e sensibilita di polso/mano",
        "rx": re.compile(
            r"(?i)\b(polso\b|mano\b|tunnel\s+carpale|scafoid\w*|"
            r"addormentat\w*|parestes\w*.{0,40}(?:mano|polso|dito))\b"
        ),
    },
    {
        "key": "anca",
        "label": "Anca",
        "funzione": "mobilita e carico dell'anca",
        "rx": re.compile(
            r"(?i)\b(anca\b|coxartros\w*|protesi\s+(?:all['\u2019]?)?anca)\b"
        ),
    },
    {
        "key": "ginocchio",
        "label": "Ginocchio",
        "funzione": "mobilita e carico del ginocchio",
        "rx": re.compile(r"(?i)\b(ginocchi\w*|quadricipit\w*|rotul\w*)\b"),
    },
    {
        "key": "piede",
        "label": "Piede / tallone",
        "funzione": "appoggio e deambulazione",
        "rx": re.compile(
            r"(?i)\b(tallone\b|calcane\w*|sperone\b|piede\b|cavigli\w*|plantare)\b"
        ),
    },
)

_RX_SINTOMO = re.compile(
    r"(?i)\b("
    r"dolor\w*|fastidi\w*|limitaz\w*|rigidit\w*|blocc\w*|"
    r"riduzione\s+(?:della\s+)?mobilit\w*|difficolt\w*|"
    r"peggior\w*|notturn\w*|parestes\w*|addormentat\w*|"
    r"infiammaz\w*|impotenz\w*|intorpid\w*|scend\w*.{0,20}auto|"
    r"masticaz\w*|tart\b|palpaz\w*|tensione\s+muscol"
    r")\b"
)

_RX_EDUCATIVO = re.compile(
    r"(?i)\b("
    r"ti\s+spiego|anatomia|a\s+livello\s+didattico|"
    r"come\s+funziona|per\s+farti\s+capire|schema\s+anatom"
    r")\b"
)

_RX_LAT_DX = re.compile(r"(?i)\b(destra|destro|dx\b|right)\b")
_RX_LAT_SX = re.compile(r"(?i)\b(sinistra|sinistro|sx\b|left)\b")
_RX_LAT_BIL = re.compile(r"(?i)\b(bilateral\w*|entrambe|entrambi|ai\s+due\s+lati)\b")
_RX_LAT_AMBIGUA = re.compile(
    r"(?i)\b(lato\s*\?|lato\s+incerto|non\s+chiaro|\(\s*lato\s*\?)"
)


def _snippet_around(text: str, match: re.Match, *, radius: int = 90) -> str:
    a = max(0, match.start() - radius)
    b = min(len(text), match.end() + radius)
    snip = text[a:b].strip()
    snip = re.sub(r"\s+", " ", snip)
    return snip[:220]


def _infer_lateralita_near_match(
    text: str, match: re.Match, *, radius: int = 40
) -> tuple[Optional[str], Optional[str]]:
    """Lateralita solo in finestra stretta sul match di dominio (no inventare)."""
    if not text or match is None:
        return None, None
    a = max(0, match.start() - radius)
    b = min(len(text), match.end() + radius)
    blob = text[a:b]
    if _RX_LAT_AMBIGUA.search(blob):
        return None, "dato_ambiguo"
    has_dx = bool(_RX_LAT_DX.search(blob))
    has_sx = bool(_RX_LAT_SX.search(blob))
    has_bil = bool(_RX_LAT_BIL.search(blob))
    if has_bil and not (has_dx ^ has_sx):
        return "bilaterale", None
    if has_dx and has_sx:
        return None, "lateralita_contraddittoria"
    if has_dx:
        return "dx", None
    if has_sx:
        return "sx", None
    return None, None


def _tart_summary(tart: Any) -> str:
    if not isinstance(tart, dict):
        return ""
    bits = []
    for k in ("T", "A", "R", "Tenderness", "tenderness"):
        if k in tart and tart[k] not in (None, "", 0, "0"):
            lab = "Tenderness" if k.lower() == "tenderness" else k
            bits.append(f"{lab}={tart[k]}")
    return ", ".join(bits)


def _collect_source_blobs(soap: Dict[str, Any], grezzo: str = "") -> Dict[str, str]:
    sub = _as_dict(soap.get("subjective"))
    obj = _as_dict(soap.get("objective"))
    ass = _as_dict(soap.get("assessment"))
    blobs = {
        "subjective.descrizione_sintomi": _as_text(sub.get("descrizione_sintomi")),
        "subjective.storia_clinica": _as_text(sub.get("storia_clinica")),
        "subjective.fattori_aggravanti": _as_text(sub.get("fattori_aggravanti")),
        "subjective.fattori_allevianti": _as_text(sub.get("fattori_allevianti")),
        "objective.limitazioni_funzionali": _as_text(obj.get("limitazioni_funzionali")),
        "objective.segni_clinici": _as_text(obj.get("segni_clinici")),
        "objective.osservazioni_esame": _as_text(obj.get("osservazioni_esame")),
        "objective.range_of_motion": _as_text(obj.get("range_of_motion")),
        "assessment.sintesi_clinica": _as_text(
            ass.get("sintesi_clinica") or ass.get("assessment") or ass.get("sintesi")
        ),
        "grezzo": (grezzo or "").strip(),
    }
    ds = obj.get("disfunzioni_somatiche")
    if isinstance(ds, list):
        lines = []
        for d in ds:
            if not isinstance(d, dict):
                lines.append(str(d))
                continue
            sede = str(
                d.get("distretto_osservazione")
                or d.get("sede")
                or d.get("distretto")
                or ""
            ).strip()
            note = str(d.get("note") or d.get("descrizione") or "").strip()
            tart = _tart_summary(d.get("tart"))
            line = " ".join(
                x for x in (sede, note, f"TART {tart}" if tart else "") if x
            )
            if line.strip():
                lines.append(line.strip())
        blobs["objective.disfunzioni_somatiche"] = "\n".join(lines)
    else:
        blobs["objective.disfunzioni_somatiche"] = _as_text(ds)
    pc = ass.get("problemi_clinici")
    if isinstance(pc, list):
        blobs["assessment"] = "\n".join(
            str(p.get("descrizione") or "")
            for p in pc
            if isinstance(p, dict) and p.get("descrizione")
        )
    else:
        blobs["assessment"] = blobs["assessment.sintesi_clinica"]
    return blobs


def _match_dominio_in_text(rx: re.Pattern, text: str) -> List[re.Match]:
    if not text:
        return []
    return list(rx.finditer(text))


def _evidenza_affidabile(fonte: str, testo: str, *, educativo: bool) -> bool:
    if not testo or not testo.strip():
        return False
    if educativo and fonte == "grezzo":
        return False
    if fonte == "subjective.storia_clinica":
        return bool(_RX_SINTOMO.search(testo))
    if fonte.startswith("subjective") or fonte.startswith("objective"):
        return True
    if fonte.startswith("assessment") or fonte == "assessment":
        return False
    if fonte == "grezzo":
        return bool(_RX_SINTOMO.search(testo))
    return False


def _obiettivo_funzionale(
    label: str, funzione: str, lateralita: Optional[str]
) -> str:
    lat = f" ({lateralita})" if lateralita else ""
    return (
        f"Migliorare {funzione} a livello {label.lower()}{lat} "
        f"(senza tecnica prescritta)"
    )


def _rilevanza_da_evidenze(evidenze: List[Dict[str, Any]], label: str) -> str:
    for e in evidenze:
        t = str(e.get("testo") or "")
        if _RX_SINTOMO.search(t):
            snip = t.strip()
            if len(snip) > 160:
                snip = snip[:157] + "..."
            return snip
    return f"Quadro clinico-funzionale rilevante su {label}"


def _knt_da_soap(soap: Dict[str, Any]) -> Dict[str, List[Any]]:
    """Solo analisi realmente presenti nel payload; mai inventare FindPath/PTF."""
    criteri: List[Any] = []
    eseguite: List[Any] = []
    candidates = []
    plan = _as_dict(soap.get("plan"))
    for key in (
        "_knt",
        "knt",
        "knt_analisi",
        "_knt_analisi",
        "analisi_knt",
        "network_analisi",
        "_network_analisi",
    ):
        val = soap.get(key)
        if val:
            candidates.append((key, val))
        if plan.get(key):
            candidates.append((f"plan.{key}", plan.get(key)))
    for key, val in candidates:
        if isinstance(val, dict):
            for sub in ("criteri_usati", "criteri", "criteria"):
                raw = val.get(sub)
                if isinstance(raw, list):
                    criteri.extend(raw)
            for sub in (
                "analisi_eseguite",
                "runs",
                "findpath",
                "ptf",
                "centralita",
                "diffusione_tensile",
            ):
                if val.get(sub) not in (None, "", [], {}):
                    eseguite.append({"tipo": sub, "fonte": key})
        elif isinstance(val, list) and val:
            eseguite.append({"tipo": key, "fonte": key, "n": len(val)})
    return {"criteri_usati": criteri, "analisi_eseguite": eseguite}


def _relazioni_ipotesi(
    keys_emessi: List[str],
    evidenze_by_key: Dict[str, List[Dict[str, Any]]],
) -> Dict[str, List[Dict[str, Any]]]:
    """Ipotesi qualitative tra domini co-presenti; senza metriche inventate."""
    _ = evidenze_by_key
    out: Dict[str, List[Dict[str, Any]]] = {k: [] for k in keys_emessi}
    pairs = (
        ("cervicale", "cranio_atm", "Possibile relazione cervicale-ATM da verificare"),
        ("cervicale", "spalla", "Possibile relazione cervicale-spalla da verificare"),
        ("lombare", "anca", "Possibile relazione lombare-anca da verificare"),
        ("anca", "ginocchio", "Possibile relazione anca-ginocchio da verificare"),
    )
    present = set(keys_emessi)
    for a, b, nota in pairs:
        if a in present and b in present:
            rel = {
                "da": a,
                "a": b,
                "nota": nota + " (ipotesi)",
                "fonte_analisi": None,
            }
            out[a].append(rel)
            out[b].append({**rel, "da": b, "a": a})
    return out


def genera_priorita_da_soap(
    soap: Optional[Dict[str, Any]],
    *,
    grezzo: str = "",
) -> Dict[str, Any]:
    """
    Generator Phase B: priorita clinico-funzionali evidence-gated.

    Read-only su S/O/A/grezzo. Non emette tecniche. Skip se evidenze
    insufficienti; ambiguita -> flag_verifica senza inventare fatti.
    """
    soap = soap if isinstance(soap, dict) else {}
    soa_before = {
        "subjective": copy.deepcopy(soap.get("subjective")),
        "objective": copy.deepcopy(soap.get("objective")),
        "assessment": copy.deepcopy(soap.get("assessment")),
    }
    blobs = _collect_source_blobs(soap, grezzo=grezzo)
    educativo_grezzo = bool(_RX_EDUCATIVO.search(blobs.get("grezzo") or ""))

    candidati: List[Dict[str, Any]] = []
    flags_globali: List[Dict[str, Any]] = []
    evidenze_by_key: Dict[str, List[Dict[str, Any]]] = {}

    for dom in _DOMINI_CF:
        key = str(dom["key"])
        label = str(dom["label"])
        rx: re.Pattern = dom["rx"]
        evidenze: List[Dict[str, Any]] = []
        lat_votes: List[str] = []
        flag_voce: Optional[str] = None
        has_so = False

        for fonte, text in blobs.items():
            if not text:
                continue
            matches = _match_dominio_in_text(rx, text)
            if not matches:
                continue
            # Una evidenza per fonte (match migliore = primo)
            for m in matches[:1]:
                snip = _snippet_around(text, m)
                if (
                    fonte == "grezzo"
                    and educativo_grezzo
                    and not _RX_SINTOMO.search(snip)
                ):
                    continue
                if fonte in ("grezzo", "subjective.storia_clinica") and not _RX_SINTOMO.search(
                    snip
                ):
                    continue
                if not _evidenza_affidabile(
                    fonte, snip, educativo=educativo_grezzo
                ):
                    if (fonte.startswith("assessment") or fonte == "assessment") and has_so:
                        evidenze.append(
                            {"testo": snip, "fonte": "assessment", "ref": key}
                        )
                    continue
                evidenze.append({"testo": snip, "fonte": fonte, "ref": key})
                if fonte.startswith("subjective") or fonte.startswith("objective"):
                    has_so = True
                lat, fl = _infer_lateralita_near_match(text, m, radius=40)
                if lat:
                    lat_votes.append(lat)
                if fl and not flag_voce:
                    flag_voce = fl

        seen_t = set()
        evidenze_u: List[Dict[str, Any]] = []
        for e in evidenze:
            t = str(e.get("testo") or "").strip().lower()
            if not t or t in seen_t:
                continue
            seen_t.add(t)
            evidenze_u.append(e)
        evidenze = evidenze_u

        if not has_so or len(evidenze) < 1:
            if any(_match_dominio_in_text(rx, blobs.get("grezzo") or "")):
                flags_globali.append(
                    {
                        "tipo": "evidenze_insufficienti",
                        "distretto": label,
                        "nota": (
                            f"Menzione {label} senza reperti S/O affidabili: "
                            "priorita non generata"
                        ),
                    }
                )
            continue

        lateralita = None
        uniq_lat = sorted(set(lat_votes))
        if flag_voce in ("lateralita_contraddittoria", "dato_ambiguo"):
            lateralita = None
            if len(uniq_lat) > 1:
                flag_voce = "lateralita_contraddittoria"
        elif len(uniq_lat) == 1:
            lateralita = uniq_lat[0]
        elif len(uniq_lat) > 1:
            flag_voce = flag_voce or "lateralita_contraddittoria"
            lateralita = None

        obiettivo = _obiettivo_funzionale(label, str(dom["funzione"]), lateralita)
        rilevanza = _rilevanza_da_evidenze(evidenze, label)
        aspetti: List[str] = []
        if flag_voce:
            aspetti.append(
                f"Chiarire dato segnalato: {flag_voce.replace('_', ' ')}"
            )

        voce = {
            "id": _new_id(),
            "distretto_funzione": f"{label} / {dom['funzione']}",
            "lateralita": lateralita,
            "evidenze": evidenze[:8],
            "rilevanza_funzionale": rilevanza,
            "aspetti_da_approfondire": aspetti,
            "obiettivo_funzionale": obiettivo,
            "relazioni_ipotesi": [],
            "knt": {"criteri_usati": [], "analisi_eseguite": []},
            "stato": STATO_PROPOSTA,
            "flag_verifica": flag_voce,
            "meta": {
                "generato_da": "priorita_cf_v1",
                "generato_at": _utcnow_iso(),
                "confermato_at": None,
                "confermato_da_user_id": None,
            },
            "_key": key,
        }
        if voce_contiene_tecnica_vietata(voce):
            flags_globali.append(
                {
                    "tipo": "tecnica_rifiutata",
                    "distretto": label,
                    "nota": "Candidate scartata: lessico tecnico/prescrittivo",
                }
            )
            continue
        candidati.append(voce)
        evidenze_by_key[key] = evidenze

    keys = [str(v.get("_key")) for v in candidati]
    rel_map = _relazioni_ipotesi(keys, evidenze_by_key)
    knt = _knt_da_soap(soap)
    out_voci: List[Dict[str, Any]] = []
    for v in candidati:
        key = str(v.pop("_key", "") or "")
        v["relazioni_ipotesi"] = rel_map.get(key) or []
        if v["relazioni_ipotesi"] and not any(
            "relazione" in str(a).lower()
            for a in v.get("aspetti_da_approfondire") or []
        ):
            v.setdefault("aspetti_da_approfondire", []).append(
                str(
                    v["relazioni_ipotesi"][0].get("nota")
                    or "Ipotesi di relazione da verificare"
                )
            )
        v["knt"] = {
            "criteri_usati": list(knt.get("criteri_usati") or []),
            "analisi_eseguite": list(knt.get("analisi_eseguite") or []),
        }
        norm = normalizza_voce_priorita(v)
        if norm and norm.get("evidenze"):
            out_voci.append(norm)
        elif norm and not norm.get("evidenze"):
            flags_globali.append(
                {
                    "tipo": "evidenze_insufficienti",
                    "distretto": norm.get("distretto_funzione"),
                    "nota": "Priorita senza evidenze: non emessa",
                }
            )

    assert soap.get("subjective") == soa_before["subjective"]
    assert soap.get("objective") == soa_before["objective"]
    assert soap.get("assessment") == soa_before["assessment"]

    return {
        "priorita": out_voci,
        "flags": flags_globali,
        "generato_at": _utcnow_iso(),
        "generato_da": "priorita_cf_v1",
    }


def applica_priorita_generate(
    plan: Dict[str, Any],
    soap: Optional[Dict[str, Any]] = None,
    *,
    grezzo: str = "",
    preserve_confermate: bool = True,
    replace_proposte: bool = True,
) -> Dict[str, Any]:
    """
    Scrive solo ``plan.priorita_clinico_funzionali`` e ``plan._flag_verifica_clinica``.
    Non tocca S/O/A ne canali prescrittivi.

    Con generate OFF: no-op (non cancella JSON storico).
    """
    if not isinstance(plan, dict):
        return {"ok": False, "reason": "plan_non_dict"}
    if not priorita_cf_auto_generate_enabled():
        return {
            "ok": True,
            "skipped": True,
            "reason": "priorita_cf_auto_generate_disabled",
            "phase": "disabled",
            "n_generate": 0,
            "n_scritte": len(lista_priorita_cf(plan)),
        }
    before_presc = snapshot_campi_prescrittivi(plan)
    soap = soap if isinstance(soap, dict) else {"plan": plan}
    if soap.get("plan") is not plan:
        soap = dict(soap)
        soap["plan"] = plan

    gen = genera_priorita_da_soap(soap, grezzo=grezzo)
    nuove = list(gen.get("priorita") or [])
    flags = list(gen.get("flags") or [])

    ensure_priorita_cf(plan)
    preserved: List[Dict[str, Any]] = []
    if preserve_confermate:
        for v in plan[CHIAVE_PRIORITA]:
            if v.get("stato") in (STATO_CONFERMATA, STATO_MODIFICATA):
                preserved.append(v)

    preserved_ids = {str(v.get("id")) for v in preserved}
    preserved_distretti = {
        str(v.get("distretto_funzione") or "").strip().lower() for v in preserved
    }

    if replace_proposte:
        merged: List[Dict[str, Any]] = list(preserved)
        for nv in nuove:
            dist = str(nv.get("distretto_funzione") or "").strip().lower()
            if dist and dist in preserved_distretti:
                continue
            if str(nv.get("id")) in preserved_ids:
                continue
            merged.append(nv)
        plan[CHIAVE_PRIORITA] = merged
    else:
        if not plan[CHIAVE_PRIORITA]:
            plan[CHIAVE_PRIORITA] = nuove

    if flags:
        existing_flags = plan.get(CHIAVE_FLAG_VERIFICA)
        if not isinstance(existing_flags, list):
            existing_flags = []
        plan[CHIAVE_FLAG_VERIFICA] = existing_flags + flags

    assert_confirm_non_prescribe(before_presc, plan)
    return {
        "ok": True,
        "phase": "B",
        "n_generate": len(nuove),
        "n_scritte": len(plan[CHIAVE_PRIORITA]),
        "preserved_ids": [v.get("id") for v in preserved],
        "flags": flags,
        "generato_at": gen.get("generato_at"),
    }


def rigenera_priorita(
    plan: Dict[str, Any],
    *,
    soap: Optional[Dict[str, Any]] = None,
    grezzo: str = "",
    preserve_confermate: bool = True,
) -> Dict[str, Any]:
    """
    Rigenera priorita senza toccare S/O/A.
    Non sovrascrive silenziosamente priorita confermate o modificate dal terapista.

    Con generate OFF: no-op (UI non offre Rigenera).
    """
    if not isinstance(plan, dict):
        return {"ok": False, "reason": "plan_non_dict", "phase": "B"}
    if not priorita_cf_auto_generate_enabled():
        return {
            "ok": True,
            "skipped": True,
            "reason": "priorita_cf_auto_generate_disabled",
            "phase": "disabled",
            "message": "Generazione priorita CF disabilitata (rollback selettivo).",
        }
    soap = soap if isinstance(soap, dict) else {}
    soa_before = {
        "subjective": copy.deepcopy(soap.get("subjective")),
        "objective": copy.deepcopy(soap.get("objective")),
        "assessment": copy.deepcopy(soap.get("assessment")),
    }
    out = applica_priorita_generate(
        plan,
        soap=soap if soap else {"plan": plan},
        grezzo=grezzo,
        preserve_confermate=preserve_confermate,
        replace_proposte=True,
    )
    if soap:
        if soap.get("subjective") != soa_before["subjective"]:
            raise AssertionError("Rigenera ha mutato Subjective")
        if soap.get("objective") != soa_before["objective"]:
            raise AssertionError("Rigenera ha mutato Objective")
        if soap.get("assessment") != soa_before["assessment"]:
            raise AssertionError("Rigenera ha mutato Assessment")
    out["message"] = (
        "Priorita rigenerate (evidence-gated). "
        "Confermate/modificate preservate; S/O/A invariati; "
        "nessuna terapia/indicazione/intervento auto-creato."
    )
    out["phase"] = "B"
    return out


def rigenera_priorita_stub(
    plan: Dict[str, Any],
    *,
    soap: Optional[Dict[str, Any]] = None,
    preserve_confermate: bool = True,
) -> Dict[str, Any]:
    """Deprecated alias: delega a ``rigenera_priorita`` (Phase B)."""
    return rigenera_priorita(
        plan, soap=soap, preserve_confermate=preserve_confermate
    )


def template_revisione_clinico_funzionale_disponibile() -> bool:
    """Phase C: template PDF dedicato distinto da Prescrizione collega."""
    return False
