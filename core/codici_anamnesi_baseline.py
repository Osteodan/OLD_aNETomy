# -*- coding: utf-8 -*-
"""Riporto codici da anamnesi Core (master paziente) e da ``storia_clinica``.

Se Gemini omette codici per fatti storici gia' nel Core Anamnesis / ``storia_clinica``,
aggiungiamo righe P2:

1. **Catalogo baseline** (concetto clinico concreto, preferito).
2. **Atomi APR attestati** in S senza regola catalogo → P2 ``apr_atom:…``
   (voce clinica IT evidence-gated, non open-rule «Clinical history» / pathological history).

SSOT: P2 è fonte di verità per S Anamnesi; non lasciare APR in S senza P2
corrispondenti. Con **un solo colloquio** le righe catalogo usano
`prima_seduta_anamnesi`; dal **secondo** colloquio restano `baseline_master`.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional

from core.anamnesi_master_core import carica_master_dict
from core.codici_dedup_merge import concetto_clinico_gia_presente


def conta_colloqui_paziente(db: Any, paziente_id: str) -> int:
    """Numero di colloqui registrati per il paziente (per logica prima seduta vs follow-up)."""
    if not db or not (paziente_id or "").strip():
        return 0
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT COUNT(*) FROM colloqui WHERE paziente_id = ?",
                (str(paziente_id).strip(),),
            )
            row = cur.fetchone()
            return int(row[0] or 0) if row else 0
    except Exception:
        return 0


_BASELINE_RULES: tuple[Dict[str, Any], ...] = (
    {
        "name": "frattura_omero",
        "rx": r"omero\s+sinistr|testa\s+dell['’]?\s*omero",
        "condition": "History of fracture of left humerus",
        "description": "Fracture of left humerus (history)",
    },
    {
        "name": "frattura_scafoide_polso",
        "rx": r"scafoide|polso\s+sinistro",
        "condition": "History of left wrist/scaphoid fracture",
        "description": "Fracture of scaphoid/wrist (history)",
    },
    {
        "name": "distacco_epifisario_radio",
        "rx": r"distacco\s+epifisario.*radio|radio.*distacco\s+epifisario",
        "condition": "History of epiphyseal injury of radius",
        "description": "Epiphyseal injury of radius (history)",
    },
    {
        "name": "frattura_radio_ulna",
        "rx": (
            r"frattur\w*.{0,50}(?:radio[\-\s]?ulna|radio\s+e\s+ulna|ulna)|"
            r"(?:radio[\-\s]?ulna|radio\s+e\s+ulna).{0,40}frattur\w*"
        ),
        "condition": "History of radius/ulna fracture",
        "description": "Radius and/or ulna fracture (history)",
    },
    {
        "name": "distorsione_caviglia",
        "rx": r"distorsion\w*.{0,40}cavigli|cavigli\w*.{0,40}distorsion\w*",
        "condition": "History of ankle sprain",
        "description": "Ankle sprain (history)",
    },
    {
        "name": "trauma_contusione_spalla",
        "rx": (
            r"(?:(?:\btrauma\b|\bcontusion\w*).{0,40}\bspalla\b|"
            r"\bspalla\b.{0,40}(?:\btrauma\b|\bcontusion\w*))"
        ),
        "condition": "History of shoulder trauma/contusion",
        "description": "Shoulder trauma or contusion (history)",
    },
    {
        "name": "intervento_nervo_ulnare",
        "rx": (
            r"(?:intervent\w*|chirurg\w*|decompress\w*).{0,50}nervo\s+ulnare|"
            r"nervo\s+ulnare.{0,50}(?:intervent\w*|chirurg\w*|decompress\w*|parestes)"
        ),
        "condition": "History of ulnar nerve surgery",
        "description": "Ulnar nerve surgical intervention (history)",
    },
    {
        "name": "trauma_craniofacciale",
        # IT + EN catalog (face/craniofacial trauma family — bilingual rx).
        "rx": (
            r"trauma\s+cran(?:ico|io)|cranio[-\s]?facciale|commozion[ei]\s+cerebral|"
            r"trauma\s+faccial|faccial\w*\s+trauma|facial\s+trauma|"
            r"craniofacial\s+trauma|history\s+of\s+(?:cranio)?facial"
        ),
        "condition": "History of craniofacial trauma / concussion",
        "description": "Craniofacial trauma or concussion (history)",
    },
    {
        "name": "frattura_naso",
        # IT + EN WHO/catalog («nasal bone», «nasal fracture»).
        "rx": (
            r"frattura\s+(?:del\s+)?naso|naso\s+rotto|"
            r"nasal\s+(?:bone\s+)?fracture|fracture\s+of\s+(?:the\s+)?nasal|"
            r"history\s+of\s+nasal\s+fracture|broken\s+nose"
        ),
        "condition": "History of nasal fracture",
        "description": "Nasal fracture (history)",
    },
    {
        "name": "ematoma_intradurale_extradurale",
        "rx": r"ematoma\s+(?:intra|extra)durale|intradural[ei]|extradural[ei]",
        "condition": "History of intracranial hematoma",
        "description": "Intracranial hematoma (history)",
    },
    {
        "name": "protesi_anca_bilaterale",
        "rx": (
            r"protesi.{0,40}anca.{0,30}bilater"
            r"|protesi\s+anca\s+(?:sinistr\w+|sx\b).{0,50}(?:destr\w+|dx\b)"
            r"|protesi\s+anca\s+(?:destr\w+|dx\b).{0,50}(?:sinistr\w+|sx\b)"
        ),
        "condition": "History of bilateral hip arthroplasty",
        "description": "Bilateral hip arthroplasty (history)",
    },
    {
        "name": "coxartrosi",
        "rx": r"coxartrosi|osteoartrosi.*anca|artrosi.*anca",
        "condition": "Hip osteoarthritis",
        "description": "Osteoarthritis of hip",
    },
    {
        "name": "protesi_anca_sinistra",
        "rx": r"(?:intervento|protesi).{0,80}anca\s+sinistr|anca\s+sinistr.{0,80}(?:intervento|protesi)",
        "condition": "History of left hip arthroplasty/intervention",
        "description": "Left hip intervention / arthroplasty (history)",
    },
    {
        "name": "protesi_anca_destra",
        "rx": r"(?:intervento|protesi).{0,80}anca\s+destr|anca\s+destr.{0,80}(?:intervento|protesi)",
        "condition": "History of right hip arthroplasty/intervention",
        "description": "Right hip intervention / arthroplasty (history)",
    },
    {
        "name": "intervento_spalla_sinistra",
        "rx": r"spalla\s+sinistr.{0,60}(?:chiodo|sintesi|intervento)|chiodo.{0,40}spalla\s+sinistr|intervento\s+spalla\s+sinistr",
        "condition": "History of left shoulder surgery / fixation",
        "description": "Left shoulder surgical fixation (history)",
    },
    {
        "name": "intervento_spalla_destra",
        # IT + EN catalog phrasing (bilingual rx, same rule — no patient-specific hacks).
        "rx": (
            r"spalla\s+destr.{0,60}(?:distacco|tendini|intervento)|"
            r"distacco\s+tendini.{0,40}spalla\s+destr|"
            r"intervento.{0,30}spalla\s+destr|"
            r"(?:right\s+)?shoulder.{0,40}tendon\s+(?:surg|operat)|"
            r"history\s+of\s+right\s+shoulder\s+tendon"
        ),
        "condition": "History of right shoulder tendon surgery",
        "description": "Right shoulder tendon surgery (history)",
    },
    {
        "name": "epicondilite_gomito",
        "rx": r"epicondilit|gomito\s+destro",
        "condition": "History of right elbow epicondylitis/intervention",
        "description": "Right elbow epicondylitis/intervention (history)",
    },
    {
        "name": "interventi_addominali",
        # IT dopo Ripopola («Chirurgia addominale») + EN WHO (abdominal surgery/procedure)
        "rx": (
            r"interventi?\s+(?:chirurgic\w*\s+)?addomin\w*"
            r"|chirurgi[ae]\s+addomin\w*"
            r"|addome.{0,40}(?:chirurg|intervent)"
            r"|(?:chirurg|intervent).{0,40}addom"
            r"|abdominal\s+surgery"
            r"|history\s+of\s+abdominal"
            r"|abdominal\w*(?:\s+\w+){0,6}\s+procedure"
        ),
        "condition": "History of abdominal surgery",
        "description": "Abdominal surgery (history)",
    },
    {
        "name": "psa",
        "rx": r"\bpsa\b|volume\s+prostatico|ipertrofia\s+prostatica",
        "condition": "Raised prostate specific antigen / prostate enlargement",
        "description": "Raised PSA / prostate enlargement",
    },
    {
        "name": "calcificazioni_coronarie",
        "rx": r"calcificazioni?\s+coronaric|arterie\s+cardiache",
        "condition": "Coronary artery calcification",
        "description": "Coronary artery calcification",
    },
    {
        "name": "ipertensione",
        "rx": r"ipertensione(?:\s+arteriosa)?|pressione\s+arteriosa|terapia\s+farmacologica\s+per\s+pressione",
        "condition": "Hypertension",
        "description": "Hypertension",
    },
    {
        "name": "ipercolesterolemia",
        "rx": r"ipercolesterolemia|colesterolo\s+alto|\bcolesterol\w*|\bstatine?\b|terapia\s+farmacologica\s+per\s+colesterol",
        "condition": "Hypercholesterolaemia",
        "description": "Hypercholesterolaemia",
    },
    {
        "name": "diabete",
        "rx": r"\bdiabete\b|metformina|ozempic",
        "condition": "Diabetes mellitus",
        "description": "Diabetes mellitus",
    },
    {
        "name": "aritmia",
        "rx": r"\baritmia\b|ritmo\s+cardiaco\s+(?:irregolare|alterato)|fibrillazione",
        "condition": "Cardiac arrhythmia",
        "description": "Cardiac arrhythmia (history)",
    },
    {
        "name": "terapia_cardioaspirina",
        "rx": r"cardioaspirina|antiaggregant[ei]",
        "condition": "Antiplatelet preventive therapy",
        "description": "Antiplatelet therapy (history)",
    },
    {
        "name": "terapia_dimagrante",
        "rx": r"\bmugiaro\b|liraglutide|semaglutide|terapia\s+dimagri",
        "condition": "Weight-management pharmacotherapy",
        "description": "Weight-management drug therapy (history)",
    },
    {
        # APR concreta (digrignamento / bruxismo / bite) → P2; non open-rule N/D generico.
        # ICD-11 DA0E.7 = Dentofacial parafunctional disorders (include bruxism).
        "name": "bruxismo_bite",
        "rx": (
            r"bruxism\w*|digrign\w*|grignament\w*"
            r"|(?:utilizz\w*|usa|uso|porta|indoss\w*|consigliat\w*|suggerit\w*|"
            r"necessit\w*|tentativ\w*|apparecchi\w*)"
            r".{0,40}\bbite\b"
            r"|\bbite\b.{0,50}(?:brux|digrign|denti|occlus|notturn|lingua|tagl)"
        ),
        "condition": "Bruxism / teeth grinding (history)",
        "description": "Dentofacial parafunctional disorder / bruxism (history)",
        "icd11": "DA0E.7",
    },
)

# Marker clinici APR: solo atomi con questi pattern diventano P2 ``apr_atom``
# (evita sintomi acuti / motivi di consulto spuri).
_RX_MARKER_APR_P2 = re.compile(
    r"(?i)\b(?:"
    r"frattur\w*|distorsion\w*|lussaz\w*|trauma|contusion\w*|commozion\w*|ematom\w*|"
    r"intervent\w*|protesi|chirurg\w*|artroscop\w*|operat\w*|ricostruzion\w*|"
    r"meniscectom\w*|tiroidectom\w*|decompress\w*|"
    r"\bbite\b|bruxism\w*|digrign\w*|"
    r"ipertension\w*|diabet\w*|tiroid\w*|euthyrox|ipercolesterol\w*|aritm\w*|"
    r"\bpsa\b|cardioaspirina|metformina|ozempic|liraglutide|semaglutide|"
    r"pregress\w*|in\s+et[aà]|anni\s+fa|malunion|malunione|"
    r"carcinom\w*|neoplas\w*|infart\w*|calcificaz\w*"
    r")\b"
)


def applica_codici_baseline_da_core_anamnesi(
    db: Any,
    paziente_id: str,
    codici_icd: List[Dict[str, Any]] | None,
) -> List[Dict[str, Any]]:
    codici = list(codici_icd or [])
    master = carica_master_dict(db, paziente_id)
    voci = master.get("voci") if isinstance(master, dict) else []
    if not isinstance(voci, list):
        return codici

    # Esattamente un colloquio in DB = paziente con una sola seduta registrata (no follow-up).
    primo_contatto = conta_colloqui_paziente(db, paziente_id) == 1

    existing = {_dedup_key(c) for c in codici if isinstance(c, dict)}
    for voce in voci:
        text = str((voce or {}).get("t") or "").strip() if isinstance(voce, dict) else ""
        if not text:
            continue
        for rule in _BASELINE_RULES:
            if not re.search(str(rule["rx"]), text, flags=re.IGNORECASE):
                continue
            row = _row_from_rule(rule, text, primo_contatto=primo_contatto)
            key = _dedup_key(row)
            if key in existing:
                continue
            if concetto_clinico_gia_presente(codici, row):
                continue
            try:
                from core.codici_esclusi_operatore import row_e_escluso, stems_esclusi_operatore

                if row_e_escluso(row, stems_esclusi_operatore(db, paziente_id)):
                    continue
            except Exception:
                pass
            codici.append(row)
            existing.add(key)
            break
    return codici


def baseline_condition_en_da_rule(rule_name: str) -> str:
    """Condition EN del catalogo ``_BASELINE_RULES`` da nome regola (es. ``ipertensione``)."""
    rname = str(rule_name or "").strip()
    if not rname:
        return ""
    for rule in _BASELINE_RULES:
        if str(rule.get("name") or "").strip() == rname:
            return str(rule.get("condition") or "").strip()
    return ""


def _row_from_rule(
    rule: Dict[str, Any],
    source_text: str,
    *,
    primo_contatto: bool = False,
) -> Dict[str, Any]:
    condition = str(rule["condition"])
    description = str(rule["description"])
    rname = str(rule.get("name") or "")
    code = str(rule.get("icd11") or "N/D").strip() or "N/D"
    try:
        from core.codici_baseline_tipologia import tipologia_per_nome_regola

        tipologia = tipologia_per_nome_regola(rname)
    except Exception:
        tipologia = "morbidita"
    # Motivazione (IT) = citazione attestata; Termine WHO (EN) = condition catalogo.
    src = str(source_text or "").strip()
    motiv_it = src[:220] if src else ""
    if not motiv_it:
        try:
            from core.storia_clinica_da_codici_apr import _WHO_IT_DA_RULE

            motiv_it = str(_WHO_IT_DA_RULE.get(rname) or "").strip()
        except Exception:
            motiv_it = ""
    if not motiv_it:
        motiv_it = condition  # fallback; seconda passata normalizza lingua
    if primo_contatto:
        return {
            "sezione_ui": "codici_soap",
            "condizione": condition,
            "codice_icd11": code,
            "descrizione_codice": description,
            "baseline_rule_name": rname,
            "baseline_tipologia": tipologia,
            "tipo": "pregresso",
            "fonte_codifica": "prima_seduta_anamnesi",
            "categoria": "Anamnesi (primo colloquio)",
            "confidenza": "media",
            "motivazione": motiv_it,
            "citazione_anamnesi": src[:220],
            "termine_who_operatore": condition,
            "vas_condizione": 0,
            "origine_codifica": "core_anamnesi_primo_colloquio",
            "stato_pipeline": "da_verificare_operatore",
        }
    return {
        "sezione_ui": "codici_soap",
        "condizione": condition,
        "codice_icd11": code,
        "descrizione_codice": description,
        "baseline_rule_name": rname,
        "baseline_tipologia": tipologia,
        "tipo": "pregresso",
        "fonte_codifica": "baseline_master",
        "categoria": "Anamnesi remota",
        "confidenza": "media",
        "motivazione": motiv_it,
        "citazione_anamnesi": src[:220],
        "termine_who_operatore": condition,
        "vas_condizione": 0,
        "origine_codifica": "core_anamnesi_baseline",
        "stato_pipeline": "da_verificare_operatore",
    }


def _dedup_key(code: Dict[str, Any]) -> tuple[str, str, str]:
    condition = str(code.get("condizione") or code.get("condition") or "").lower().strip()
    descr = str(code.get("descrizione_codice") or code.get("description") or "").lower().strip()
    stem = re.sub(r"[^a-z0-9]+", " ", condition or descr).strip()
    tipo = str(code.get("tipo") or "").lower().strip()
    fonte = str(code.get("fonte_codifica") or "").lower().strip()
    return stem, tipo, fonte


_BASELINE_FONTI = frozenset(
    {
        "baseline_master",
        "prima_seduta_anamnesi",
        "core_anamnesi_baseline",
        "core_anamnesi_primo_colloquio",
        "anamnesi_patologica_remota",
    }
)

_RX_SEZIONE_ANAMNESI_PATOLOGICA = re.compile(
    r"(?i)^(?:#{1,3}\s*)?anamnesi\s+patologica(?:\s+remota)?(?:\s*\([^)]*\))?\s*:?\s*$"
)
_RX_SEZIONE_COMORBIDITA = re.compile(
    r"(?i)^(?:#{1,3}\s*)?comorbidit[aà](?:\s+e\s+terapia\s+cronica)?\s*:?\s*$"
)
_RX_SEZIONE_NON_BASELINE = re.compile(
    r"(?i)^(?:#{1,3}\s*)?(?:"
    r"motivazioni?\s+di\s+consulto|esami(?:/referti)?|"
    r"altezza|peso|bmi|parametri\s+antropometrici|"
    r"accertamenti\s+e\s+percorsi\s+pregressi|iter\s+del\s+problema"
    r")\b"
)
_RX_SKIP_VOCE_ANAMNESI = re.compile(
    r"(?i)^(?:"
    r"nessun\s+dato\s+clinico\s+esplicito|"
    r"comorbidit[aà]\s+e\s+terapia\s+cronica\s*:?\s*$|"
    r"anamnesi\s+patologica(?:\s+e\s+comorbidit[aà])?(?:\s+remota)?(?:\s*\([^)]*\))?\s*:?\s*\.?$|"
    r"diagnosticat\w*\s+in\s+precedenza\.?$|"
    r"non\s+specificat\w*\.?$"
    r")"
)

# Meta Ripopola / WHO: mai promuovere a P2 (invento griglia 422).
_RX_WHO_TAG_INLINE = re.compile(r"\s*\[WHO:\s*[^\]]*\]", re.I)
_RX_INSERITO_DA_META = re.compile(
    r"(?i)\s*(?:—|-)?\s*inserito\s+da\s+(?:operatore|ricerca\s+who)\b\.?"
)
_RX_CODE_PAREN = re.compile(
    r"\(\s*([A-Z][A-Z0-9]{0,3}\d{0,4}(?:\.[A-Z0-9]+)?(?:&[A-Z0-9]+)?)\s*\)",
    re.I,
)
_RX_WHO_CODE_IN_TAG = re.compile(
    r"\[WHO:\s*[^\]]*?·\s*([A-Z][A-Z0-9.&]+)\s*\]",
    re.I,
)
_RX_VOCE_SOLO_META_OPERATORE = re.compile(
    r"(?i)^(?:\s*\(\s*[A-Z][A-Z0-9.&]*\s*\)\s*)+"
    r"(?:—|-)?\s*inserito\s+da\s+(?:operatore|ricerca\s+who)\s*\.?$"
)
_RX_VOCE_SOLO_CODICE_PAREN = re.compile(
    r"(?i)^(?:\s*\(\s*[A-Z][A-Z0-9.&]*\s*\)\s*)+\.?$"
)

_BASELINE_RULE_NAME_SET = frozenset(str(r.get("name") or "") for r in _BASELINE_RULES)


def codice_e_regola_baseline_structural(codice: dict) -> bool:
    """True se la riga è ancorata a una regola baseline nota (Core / storia / interventi)."""
    if not isinstance(codice, dict):
        return False
    fc = str(codice.get("fonte_codifica") or "").strip().lower()
    if fc in _BASELINE_FONTI or fc == "anamnesi_remota_intervento":
        return True
    orig = str(codice.get("origine_codifica") or "").strip().lower()
    if orig in (
        "core_anamnesi_baseline",
        "core_anamnesi_primo_colloquio",
        "integrato_da_storia_clinica",
        "intervento_chirurgico_da_anamnesi",
        "integrato_da_anamnesi_patologica",
    ):
        return True
    rname = str(codice.get("baseline_rule_name") or "").strip()
    if rname.startswith("intervento_libero:") or rname.startswith("anamnesi_patologica:"):
        return True
    if rname.startswith("apr_atom:"):
        return True
    return bool(rname and rname in _BASELINE_RULE_NAME_SET)

_ANCA_BASELINE_RULE_NAMES = frozenset(
    {
        "coxartrosi",
        "protesi_anca_sinistra",
        "protesi_anca_destra",
        "protesi_anca_bilaterale",
    }
)


def storia_clinica_da_soap(soap: Any) -> str:
    if not isinstance(soap, dict):
        return ""
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return ""
    sc = sub.get("storia_clinica")
    return str(sc or "").strip()


def interventi_chirurgici_da_soap(soap: Any) -> List[str]:
    """Elenco strutturato interventi (campo ``subjective.interventi_chirurgici``)."""
    if not isinstance(soap, dict):
        return []
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return []
    raw = sub.get("interventi_chirurgici")
    out: List[str] = []
    if isinstance(raw, list):
        for item in raw:
            t = str(item or "").strip().lstrip("-•").strip()
            if t:
                out.append(t)
    elif isinstance(raw, str) and raw.strip():
        for line in re.split(r"[\n;]+", raw):
            t = line.strip().lstrip("-•").strip()
            if t:
                out.append(t)
    return out


def anamnesi_baseline_testo_da_soap(soap: Any) -> str:
    """Testo S usato per regole baseline: storia clinica + elenco interventi."""
    parts: List[str] = []
    sc = storia_clinica_da_soap(soap)
    if sc:
        parts.append(sc)
    parts.extend(interventi_chirurgici_da_soap(soap))
    return "\n".join(parts)


def snapshot_subjective_per_sync_codici(soap: Any) -> tuple[str, str]:
    """Coppia (sintomi attuali, storia clinica) normalizzata per rilevare modifiche S."""
    from core.codici_coerenza_clinica import estratto_sintomi_riferiti_subjective

    sintomi = estratto_sintomi_riferiti_subjective(soap)
    storia = " ".join(anamnesi_baseline_testo_da_soap(soap).split())
    return sintomi, storia


def _frasi_storia(storia: str) -> List[str]:
    raw = str(storia or "").strip()
    if not raw:
        return []
    parts = re.split(r"(?<=[.!?;])\s+|\n+(?:-\s*)?|\s+-\s+(?=[A-Za-zÀ-ÿ])", raw)
    return [p.strip() for p in parts if p.strip()]


def _frase_da_storia_per_regola(storia: str, rule: Dict[str, Any]) -> str:
    rx = str(rule.get("rx") or "")
    if not rx or not storia.strip():
        return ""
    def _safe_cut(s: str, n: int = 220) -> str:
        try:
            from core.clinical_text_truncation import tronca_a_parola

            return tronca_a_parola(s, n, ellipsis=False)
        except Exception:
            return s[:n].rsplit(" ", 1)[0].strip()

    for frase in _frasi_storia(storia):
        if re.search(rx, frase, flags=re.IGNORECASE):
            return _safe_cut(frase, 220)
    m = re.search(rx, storia, flags=re.IGNORECASE)
    if not m:
        return ""
    start = max(0, m.start() - 30)
    end = min(len(storia), m.end() + 120)
    return _safe_cut(storia[start:end].strip(), 220)


def _regola_per_codice_baseline(item: dict) -> Optional[Dict[str, Any]]:
    if not isinstance(item, dict):
        return None
    rname_stored = str(item.get("baseline_rule_name") or "").strip()
    if rname_stored:
        for rule in _BASELINE_RULES:
            if str(rule.get("name") or "") == rname_stored:
                return rule

    # Stem ICD-11 → regola baseline (ricerca WHO per codice, es. BA00.Z)
    code_u = str(item.get("codice_icd11") or item.get("codice") or "").strip().upper()
    if code_u:
        stem_map = (
            ("BA00", "ipertensione"),
            ("5C80", "ipercolesterolemia"),
            ("5A1", "diabete"),
            ("5A10", "diabete"),
            ("5A11", "diabete"),
            ("DA0E.7", "bruxismo_bite"),
            ("DA0E", "bruxismo_bite"),
            ("7A83", "bruxismo_bite"),
            # WHO PK80.3* su riga P2 addome (titolo EN non matcha «Chirurgia addominale»)
            ("PK80.3", "interventi_addominali"),
        )
        for stem, rname in stem_map:
            if code_u == stem or code_u.startswith(stem + ".") or code_u.startswith(stem):
                for rule in _BASELINE_RULES:
                    if str(rule.get("name") or "") == rname:
                        return rule

    cond = str(item.get("condizione") or "")
    desc = str(item.get("descrizione_codice") or "")
    mot = str(item.get("motivazione") or "")
    cit = str(item.get("citazione_anamnesi") or "")
    # Inclusa motivazione/citazione: overlap IT «Operato per tendini…» ↔ regola EN.
    blob = f"{cond} {desc} {mot} {cit}".strip()
    blob_l = blob.lower()
    if blob:
        for rule in _BASELINE_RULES:
            rx = str(rule.get("rx") or "").strip()
            if rx and re.search(rx, blob, re.I):
                return rule
        if re.search(
            r"hip.{0,25}(?:arthroplast|prosthes|replac)|"
            r"(?:arthroplast|prosthes|replac).{0,30}hip|"
            r"protesi.{0,20}anca|anca.{0,20}protesi",
            blob_l,
        ):
            if re.search(r"bilateral|bilater", blob_l):
                for rule in _BASELINE_RULES:
                    if rule.get("name") == "protesi_anca_bilaterale":
                        return rule
            if re.search(r"left|sinistr|\bsx\b", blob_l):
                for rule in _BASELINE_RULES:
                    if rule.get("name") == "protesi_anca_sinistra":
                        return rule
            if re.search(r"right|destr|\bdx\b", blob_l):
                for rule in _BASELINE_RULES:
                    if rule.get("name") == "protesi_anca_destra":
                        return rule

    cond_l = cond.lower()
    desc_l = desc.lower()
    for rule in _BASELINE_RULES:
        rcond = str(rule.get("condition") or "").lower()
        rdesc = str(rule.get("description") or "").lower()
        rname = str(rule.get("name") or "")
        if rcond and cond_l and (rcond in cond_l or cond_l in rcond):
            return rule
        if desc_l and rdesc and (rdesc in desc_l or desc_l in rdesc):
            return rule
        if rname == "coxartrosi" and (
            "hip osteoarthritis" in cond_l or "osteoarthritis of hip" in desc_l
        ):
            return rule
        if rname == "protesi_anca_bilaterale" and "bilateral hip" in cond_l:
            return rule
        if rname == "ipertensione" and "hypertens" in cond_l:
            return rule
        if rname == "ipercolesterolemia" and (
            "hypercholesterol" in cond_l or "hyperlipid" in cond_l
        ):
            return rule
        if rname == "bruxismo_bite" and (
            "bruxism" in cond_l or "teeth grinding" in cond_l or "parafunctional" in desc_l
        ):
            return rule
    return None


def _regole_che_matchano_storia(storia: str) -> List[tuple[Dict[str, Any], str]]:
    out: List[tuple[Dict[str, Any], str]] = []
    if not storia.strip():
        return out
    for rule in _BASELINE_RULES:
        frase = _frase_da_storia_per_regola(storia, rule)
        if frase:
            out.append((rule, frase))
    return out


def _codice_e_baseline_row(item: dict) -> bool:
    if not isinstance(item, dict):
        return False
    fonte = str(item.get("fonte_codifica") or "").lower()
    orig = str(item.get("origine_codifica") or "").lower()
    if fonte in _BASELINE_FONTI:
        return True
    return orig in ("core_anamnesi_baseline", "core_anamnesi_primo_colloquio")


def codice_e_voce_baseline_p2(item: dict, problemi_by_n: Optional[dict] = None) -> bool:
    """True se la voce è P2/baseline (storia clinica, non sintomi attuali)."""
    if not isinstance(item, dict):
        return False
    if _codice_e_baseline_row(item):
        return True
    fc = str(item.get("fonte_codifica") or "").lower()
    orig = str(item.get("origine_codifica") or "").lower()
    if fc in ("anamnesi_remota_intervento", "anamnesi_patologica_remota") or orig in (
        "integrato_da_storia_clinica",
        "intervento_chirurgico_da_anamnesi",
        "integrato_da_anamnesi_patologica",
    ):
        return True
    try:
        from core.codici_ambito_clinico import AMBITO_COSTANTE, classifica_ambito_codice_soap

        if classifica_ambito_codice_soap(item, problemi_by_n or {}) == AMBITO_COSTANTE:
            return True
    except Exception:
        pass
    return False


def _ha_protesi_anca_bilaterale_in_storia(storia: str, hits: List[tuple[Dict[str, Any], str]]) -> bool:
    names = {str(r.get("name") or "") for r, _ in hits}
    if "protesi_anca_bilaterale" in names:
        return True
    has_sx = "protesi_anca_sinistra" in names or re.search(
        r"protesi\s+anca\s+sinistr", storia, flags=re.IGNORECASE
    )
    has_dx = "protesi_anca_destra" in names or re.search(
        r"protesi\s+anca\s+destr", storia, flags=re.IGNORECASE
    )
    return bool(has_sx and has_dx)


def citazione_baseline_da_storia_clinica(
    soap: Any,
    item: dict,
    *,
    problemi_by_n: Optional[dict] = None,
) -> str:
    """Frase da storia clinica (S) per voci baseline P2."""
    if not codice_e_voce_baseline_p2(item, problemi_by_n):
        return ""
    storia = anamnesi_baseline_testo_da_soap(soap)
    if not storia.strip():
        return ""
    cit_stored = str(item.get("citazione_anamnesi") or "").strip()
    if cit_stored and cit_stored.lower() in storia.lower():
        return cit_stored
    rule = _regola_per_codice_baseline(item)
    if rule:
        frase = _frase_da_storia_per_regola(storia, rule)
        if frase:
            return frase
        rname = str(rule.get("name") or "")
        # Fallback protesi bilaterale solo per voci anca della stessa voce, non per altre baseline.
        if rname in _ANCA_BASELINE_RULE_NAMES:
            hits = _regole_che_matchano_storia(storia)
            if _ha_protesi_anca_bilaterale_in_storia(storia, hits):
                for r, frase in hits:
                    if str(r.get("name") or "") == "protesi_anca_bilaterale":
                        return frase
                for r, frase in hits:
                    if str(r.get("name") or "") in _ANCA_BASELINE_RULE_NAMES and "protesi" in frase.lower():
                        return frase
    try:
        from core.codici_coerenza_clinica import citazione_da_storia_per_codice

        cit = citazione_da_storia_per_codice(soap, item, problemi_by_n or {})
        if cit:
            return cit
    except Exception:
        pass
    return ""


def baseline_ha_evidenza_in_storia(
    soap: Any,
    item: dict,
    *,
    problemi_by_n: Optional[dict] = None,
) -> bool:
    """True se la voce baseline ha testo corrispondente in ``storia_clinica`` SOAP."""
    if not codice_e_voce_baseline_p2(item, problemi_by_n):
        return True
    storia = anamnesi_baseline_testo_da_soap(soap)
    if not storia.strip():
        return False
    cit_stored = str(item.get("citazione_anamnesi") or "").strip()
    if cit_stored:
        if cit_stored.lower() in storia.lower():
            return True
        try:
            from core.codici_sync_soap_s_o import _overlap_semantico

            if _overlap_semantico(cit_stored, storia):
                return True
        except Exception:
            pass
    rule = _regola_per_codice_baseline(item)
    if rule:
        return bool(_frase_da_storia_per_regola(storia, rule))
    rname = str(item.get("baseline_rule_name") or "")
    if rname.startswith("anamnesi_patologica:"):
        blob = str(item.get("motivazione") or "")
        return bool(blob and _overlap_semantico_safe(blob, storia))
    return False


def _overlap_semantico_safe(a: str, b: str) -> bool:
    try:
        from core.codici_sync_soap_s_o import _overlap_semantico

        return _overlap_semantico(a, b)
    except Exception:
        return a.lower() in b.lower() or b.lower() in a.lower()


def riallinea_codici_baseline_da_storia_clinica(
    soap: Any,
    codici: Any,
    *,
    db: Any = None,
    paziente_id: Optional[str] = None,
) -> Any:
    """
    Allinea motivazione/condizione delle righe baseline (P2) alla ``storia_clinica`` SOAP.

    Se la storia documenta protesi d'anca bilaterali, sostituisce la sola «coxartrosi»
    con la voce di artroplastica bilaterale (focus clinico coerente con S).
    """
    if not isinstance(codici, list) or not isinstance(soap, dict):
        return codici
    storia = anamnesi_baseline_testo_da_soap(soap)
    if not storia.strip():
        return codici

    hits = _regole_che_matchano_storia(storia)
    by_name = {str(r.get("name") or ""): (r, frase) for r, frase in hits}
    bilaterale = _ha_protesi_anca_bilaterale_in_storia(storia, hits)
    rule_bi = by_name.get("protesi_anca_bilaterale")
    if bilaterale and not rule_bi:
        for name in ("protesi_anca_sinistra", "protesi_anca_destra"):
            if name in by_name:
                rule_bi = by_name[name]
                break

    def _regola_bilaterale_default() -> Dict[str, Any]:
        for r in _BASELINE_RULES:
            if r.get("name") == "protesi_anca_bilaterale":
                return r
        return _BASELINE_RULES[0]

    def _unpack_rule_frase(entry: Any, default_rule: Dict[str, Any]) -> tuple[Dict[str, Any], str]:
        if isinstance(entry, tuple) and len(entry) >= 2:
            return entry[0], str(entry[1] or "")
        if isinstance(entry, dict):
            return entry, _frase_da_storia_per_regola(storia, entry)
        return default_rule, _frase_da_storia_per_regola(storia, default_rule)

    visto_bilaterale = False
    for item in codici:
        if not isinstance(item, dict) or not _codice_e_baseline_row(item):
            continue
        # Non riscrivere / sopprimere voci già confermate dall'operatore.
        if item.get("confermato_umano") or str(item.get("stato_pipeline") or "").strip().lower() == "confermato_umano":
            continue
        try:
            from core.codici_lock_operatore import voce_lock_operatore

            if voce_lock_operatore(item):
                continue
        except Exception:
            pass
        rule = _regola_per_codice_baseline(item)
        if rule is None:
            continue
        rname = str(rule.get("name") or "")

        if bilaterale and rname in _ANCA_BASELINE_RULE_NAMES:
            if visto_bilaterale:
                item["_baseline_soppresso_da_storia"] = True
                continue
            bi_r, bi_f = _unpack_rule_frase(
                by_name.get("protesi_anca_bilaterale") or rule_bi,
                _regola_bilaterale_default(),
            )
            item["condizione"] = str(bi_r.get("condition") or item.get("condizione"))
            item["descrizione_codice"] = str(
                bi_r.get("description") or item.get("descrizione_codice")
            )
            frase = bi_f or _frase_da_storia_per_regola(storia, bi_r)
            # Motivazione IT = citazione; Termine WHO EN = condition catalogo.
            en_cond = str(bi_r.get("condition") or item.get("condizione") or "")
            if frase:
                item["motivazione"] = frase[:220]
                item["citazione_anamnesi"] = frase[:220]
            item["termine_who_operatore"] = en_cond
            item["baseline_riallineato_da_storia"] = True
            visto_bilaterale = True
            continue

        if re.search(str(rule.get("rx") or ""), storia, flags=re.IGNORECASE):
            frase = _frase_da_storia_per_regola(storia, rule)
            en_cond = str(rule.get("condition") or item.get("condizione") or "")
            if frase:
                item["motivazione"] = frase[:220]
                item["citazione_anamnesi"] = frase[:220]
            item["termine_who_operatore"] = en_cond
            item["baseline_riallineato_da_storia"] = True

    out = [c for c in codici if not (isinstance(c, dict) and c.get("_baseline_soppresso_da_storia"))]
    for c in out:
        if isinstance(c, dict):
            c.pop("_baseline_soppresso_da_storia", None)

    if bilaterale and not visto_bilaterale:
        bi_entry = by_name.get("protesi_anca_bilaterale") or rule_bi
        bi_r, frase = _unpack_rule_frase(bi_entry, _regola_bilaterale_default())
        # Mai dumpare storia[:180] (APR+med mash) in motivazione: solo atomo IT.
        atom = (frase or "").strip() or str(bi_r.get("condition") or "").strip()
        row = _row_from_rule(bi_r, atom or "protesi anca bilaterale", primo_contatto=False)
        en_cond = str(bi_r.get("condition") or row.get("condizione") or "")
        if frase:
            row["motivazione"] = frase[:220]
            row["citazione_anamnesi"] = frase[:220]
        row["termine_who_operatore"] = en_cond
        row["baseline_riallineato_da_storia"] = True
        if not concetto_clinico_gia_presente(out, row):
            try:
                from core.codici_esclusi_operatore import row_e_escluso, stems_esclusi_operatore

                if db and paziente_id and row_e_escluso(
                    row, stems_esclusi_operatore(db, paziente_id)
                ):
                    pass
                else:
                    out.append(row)
            except Exception:
                out.append(row)

    return out


def _ha_sezioni_baseline_strutturate(storia: str) -> bool:
    return bool(
        _RX_SEZIONE_ANAMNESI_PATOLOGICA.search(storia)
        or _RX_SEZIONE_COMORBIDITA.search(storia)
    )


def _pulisci_voce_anamnesi_patologica(voce: str) -> str:
    s = str(voce or "").strip().lstrip("-•* ").strip()
    s = re.sub(r"^\d{4}\s*:\s*", "", s).strip()
    s = re.sub(
        r"(?i)^paziente\s+di\s+\d+\s+anni\s+con\s+anamnesi\s+di\s+",
        "",
        s,
    ).strip()
    # Tolgie tag [WHO:…] e coda «inserito da operatore/ricerca WHO» (canone Ripopola).
    s = _RX_WHO_TAG_INLINE.sub("", s)
    s = _RX_INSERITO_DA_META.sub("", s)
    # Parentisi codice isolate in coda: «… (5C80.0Z)» senza testo clinico residuo
    s = re.sub(
        r"(?i)\s*\(\s*[A-Z][A-Z0-9]{0,3}\d{0,4}(?:\.[A-Z0-9]+)?(?:&[A-Z0-9]+)?\s*\)\s*$",
        "",
        s,
    ).strip(" -–—;,.")
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


def _voce_e_meta_operatore_o_codice_nudo(voce: str) -> bool:
    """True se la voce è solo meta Ripopola/WHO o parentesi codice senza clinica."""
    s = str(voce or "").strip().lstrip("-•* ").strip()
    if not s:
        return True
    if _RX_VOCE_SOLO_META_OPERATORE.match(s) or _RX_VOCE_SOLO_CODICE_PAREN.match(s):
        return True
    cleaned = _pulisci_voce_anamnesi_patologica(s)
    if not cleaned or len(cleaned) < 8:
        return True
    if _RX_VOCE_SOLO_META_OPERATORE.match(cleaned) or _RX_VOCE_SOLO_CODICE_PAREN.match(
        cleaned
    ):
        return True
    # Dopo strip resta solo rumore tipo «inserito da…»
    if re.match(r"(?i)^inserito\s+da\b", cleaned):
        return True
    return False


def _stems_icd_da_testo_anamnesi(testo: str) -> set[str]:
    """Stem ICD/WHO citati in parentesi o tag [WHO: … · CODE] nel testo S."""
    out: set[str] = set()
    raw = str(testo or "")
    if not raw.strip():
        return out
    for m in _RX_CODE_PAREN.finditer(raw):
        stem = str(m.group(1) or "").strip().upper().replace(" ", "")
        if stem and stem not in ("N/D", "N/A"):
            out.add(stem.split("&")[0])
            out.add(stem)
    for m in _RX_WHO_CODE_IN_TAG.finditer(raw):
        stem = str(m.group(1) or "").strip().upper().replace(" ", "")
        if stem and stem not in ("N/D", "N/A"):
            out.add(stem.split("&")[0])
            out.add(stem)
    return out


def _stem_compatibile(a: str, b: str) -> bool:
    """True se due stem ICD sono lo stesso codice (ignora solo laterality &XK…).

    Non collassa foglie diverse dello stesso capitolo (ME84.0 ≠ ME84.2).
    Accetta match se uno è prefisso *senza* decimale dell'altro (NC12 ≈ NC12.20).
    """
    x = str(a or "").strip().upper().split("&")[0]
    y = str(b or "").strip().upper().split("&")[0]
    if not x or not y:
        return False
    if x == y:
        return True
    # Prefisso senza leaf: «NC12» vs «NC12.20» (testo S spesso omette il leaf)
    if "." not in x and y.startswith(x + ".") and len(x) >= 3:
        return True
    if "." not in y and x.startswith(y + ".") and len(y) >= 3:
        return True
    # Stesso capitolo+gruppo con leaf diversi (NC12.20 vs NC12.21) → stesso evento
    # solo se condividono lo stem fino al punto *e* hanno entrambi un leaf
    if "." in x and "." in y:
        xp, xl = x.split(".", 1)
        yp, yl = y.split(".", 1)
        if xp and xp == yp and len(xp) >= 4:
            # Evita ME84.0 vs ME84.2 (capitolo sintomo generico a 4 char con leaf corti)
            # Accetta solo se leaf condividono prefisso numerico ≥2 (12.20 vs 12.21)
            if xl[:2].isdigit() and yl[:2].isdigit() and xl[:2] == yl[:2]:
                return True
    return False


def _stem_voce_anamnesi(voce: str) -> str:
    low = re.sub(r"[^a-z0-9]+", " ", voce.lower())
    low = re.sub(
        r"\b(?:circa|anni|fa|seduta|baseline|remota|documentat\w*|verificare)\b",
        " ",
        low,
    )
    return " ".join(low.split())[:96]


def _voce_anamnesi_patologica_valida(voce: str) -> bool:
    s = _pulisci_voce_anamnesi_patologica(voce)
    if not s or len(s) < 20:
        return False
    if _voce_e_meta_operatore_o_codice_nudo(voce) or _voce_e_meta_operatore_o_codice_nudo(s):
        return False
    if _RX_SKIP_VOCE_ANAMNESI.match(s):
        return False
    try:
        from core.storia_clinica_format import _is_riga_esclusa_anamnesi_remota

        if _is_riga_esclusa_anamnesi_remota(s):
            return False
    except Exception:
        pass
    return True


def estrai_righe_anamnesi_patologica(storia: str) -> List[str]:
    """
    Estrae voci cliniche da anamnesi patologica remota e comorbidità in ``storia_clinica``.

    Usato per matching catalogo baseline; le voci restano in SOAP S se non mappabili a regola.
    """
    text = str(storia or "").strip()
    if not text:
        return []
    righe: List[str] = []
    in_baseline = not _ha_sezioni_baseline_strutturate(text)

    for raw_line in re.split(r"\r?\n", text):
        line = raw_line.strip()
        if not line:
            continue
        plain = re.sub(r"^#+\s*", "", line).strip()
        if _RX_SEZIONE_ANAMNESI_PATOLOGICA.match(plain) or _RX_SEZIONE_COMORBIDITA.match(plain):
            in_baseline = True
            continue
        if _RX_SEZIONE_NON_BASELINE.match(plain):
            in_baseline = False
            continue
        if not in_baseline:
            continue
        if re.match(r"^[-•*]\s+", line):
            righe.append(re.sub(r"^[-•*]\s+", "", line).strip())
        elif not re.match(r"^#", line):
            righe.append(line)

    if not righe and not _ha_sezioni_baseline_strutturate(text):
        righe = _frasi_storia(text)

    voci: List[str] = []
    stems: set[str] = set()
    for raw in righe:
        for chunk in re.split(r"(?<=\))\s+ e\s+(?=\w)|;\s+(?=\w)", raw):
            voce = _pulisci_voce_anamnesi_patologica(chunk)
            if not _voce_anamnesi_patologica_valida(voce):
                continue
            stem = _stem_voce_anamnesi(voce)
            if not stem or stem in stems:
                continue
            stems.add(stem)
            voci.append(voce)
    return voci


def _regola_catalogo_per_voce(frase: str) -> Optional[Dict[str, Any]]:
    for rule in _BASELINE_RULES:
        if _frase_da_storia_per_regola(frase, rule):
            return rule
        rx = str(rule.get("rx") or "")
        if rx and re.search(rx, frase, flags=re.IGNORECASE):
            return rule
    return None


def _tipologia_voce_anamnesi(frase: str) -> str:
    try:
        from core.codici_baseline_tipologia import _infer_tipologia_da_testo

        return _infer_tipologia_da_testo({"motivazione": frase, "condizione": frase})
    except Exception:
        return "morbidita"


def _atomizza_voci_apr_per_p2(voci: List[str]) -> List[str]:
    """Spezza mashup APR in atomi (un evento = una voce) prima del match catalogo/P2."""
    try:
        from core.soap_extract_quality import _spezza_atomi_apr
    except Exception:
        _spezza_atomi_apr = None  # type: ignore
    out: List[str] = []
    stems: set[str] = set()
    for raw in voci:
        chunks = _spezza_atomi_apr(raw) if _spezza_atomi_apr else [raw]
        if not chunks:
            chunks = [raw]
        for chunk in chunks:
            voce = _pulisci_voce_anamnesi_patologica(chunk)
            if _voce_e_meta_operatore_o_codice_nudo(chunk) or _voce_e_meta_operatore_o_codice_nudo(
                voce
            ):
                continue
            if not _voce_anamnesi_patologica_valida(voce):
                # Atomi brevi ma clinici (es. «Bite notturno»)
                if len(voce) < 12 or not _RX_MARKER_APR_P2.search(voce):
                    continue
                if _RX_SKIP_VOCE_ANAMNESI.match(voce):
                    continue
            stem = _stem_voce_anamnesi(voce)
            if not stem or stem in stems:
                continue
            stems.add(stem)
            out.append(voce)
    return out


def _atomo_apr_promuovibile_a_p2(frase: str) -> bool:
    """True se l'atomo è storia/APR/comorbidità attestata (non sintomo acuto nudo)."""
    if _voce_e_meta_operatore_o_codice_nudo(frase):
        return False
    s = _pulisci_voce_anamnesi_patologica(frase)
    if not s or len(s) < 12:
        return False
    if _RX_SKIP_VOCE_ANAMNESI.match(s):
        return False
    if not _RX_MARKER_APR_P2.search(s):
        return False
    # Sintomo dominante senza storia → non P2
    if re.search(
        r"(?i)\b(?:dolore|limitaz|rigidit|fastid|algia|cefalea)\b",
        s,
    ) and not re.search(
        r"(?i)\b(?:frattur|distorsion|trauma|intervent|protesi|chirurg|pregress|"
        r"in\s+et[aà]|anni\s+fa|bite|brux|diabet|ipertens|tiroid)\b",
        s,
    ):
        return False
    return True


def _row_da_voce_anamnesi_patologica(
    frase: str,
    *,
    primo_contatto: bool = False,
) -> Dict[str, Any]:
    """P2 evidence-gated da atomo APR in S (senza regola catalogo).

    Voce clinica IT = citazione attestata; niente prefisso «Clinical history» né
    descrizione «Pathological history» (quelle restano spazzatura e vengono droppate).
    """
    if _voce_e_meta_operatore_o_codice_nudo(frase):
        # Caller dovrebbe già filtrare; row sentinel non promuovibile.
        frase = ""
    try:
        from core.clinical_text_truncation import tronca_a_parola

        t = tronca_a_parola(
            _pulisci_voce_anamnesi_patologica(frase), 180, ellipsis=False
        )
    except Exception:
        t = _pulisci_voce_anamnesi_patologica(frase)[:180]
    t = t.strip().lstrip("-•* ").strip()
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    slug = re.sub(r"[^a-z0-9]+", "_", t.lower())[:48].strip("_") or "anamnesi"
    rname = f"apr_atom:{slug}"
    tipologia = _tipologia_voce_anamnesi(t)
    row = {
        "sezione_ui": "codici_soap",
        "condizione": t,
        "codice_icd11": "N/D",
        "descrizione_codice": t,
        "baseline_rule_name": rname,
        "baseline_tipologia": tipologia,
        "tipo": "pregresso",
        "fonte_codifica": "anamnesi_patologica_remota",
        "categoria": "Anamnesi remota",
        "confidenza": "media",
        # Motivazione IT = citazione attestata (seconda passata forza Termine WHO EN).
        "motivazione": t,
        "citazione_anamnesi": t,
        "vas_condizione": 0,
        "origine_codifica": "integrato_da_anamnesi_patologica",
        "stato_pipeline": "da_verificare_operatore",
        "ambito_ui": "p2_baseline",
    }
    if primo_contatto:
        row["fonte_codifica"] = "prima_seduta_anamnesi"
        row["categoria"] = "Anamnesi (primo colloquio)"
    return row


def _candidato_p2_gia_coperto_in_codici(esistenti: Any, candidato: dict) -> bool:
    """True se concetto clinico o overlap distretto/stem già in Codici (multi-visita)."""
    if concetto_clinico_gia_presente(esistenti, candidato):
        return True
    # Stem citati nella frase S / motivazione (es. [WHO: … · 5C80.0Z] o (NC12.21))
    blob_cand = " ".join(
        str(candidato.get(k) or "")
        for k in (
            "condizione",
            "motivazione",
            "citazione_anamnesi",
            "descrizione_codice",
            "descrizione",
        )
    )
    stems_txt = _stems_icd_da_testo_anamnesi(blob_cand)
    code_c = str(
        candidato.get("codice_icd11") or candidato.get("codice") or ""
    ).strip().upper()
    if code_c and code_c not in ("N/D", "N/A", "-", "—"):
        stems_txt.add(code_c.split("&")[0])
        stems_txt.add(code_c)
    if stems_txt:
        for row in esistenti or []:
            if not isinstance(row, dict):
                continue
            code_e = str(
                row.get("codice_icd11") or row.get("codice") or ""
            ).strip().upper()
            if not code_e or code_e in ("N/D", "N/A", "-", "—"):
                # anche stem solo nel testo della riga esistente
                blob_e = " ".join(
                    str(row.get(k) or "")
                    for k in ("condizione", "motivazione", "descrizione_codice")
                )
                for se in _stems_icd_da_testo_anamnesi(blob_e):
                    if any(_stem_compatibile(se, sc) for sc in stems_txt):
                        return True
                continue
            if any(_stem_compatibile(code_e, sc) for sc in stems_txt):
                return True
    try:
        from core.codici_overlap_controller import candidato_gia_presente_in_codici

        return bool(candidato_gia_presente_in_codici(esistenti, candidato))
    except Exception:
        return False


def integra_baseline_da_voci_anamnesi_patologica(
    soap: Any,
    codici: Any,
    *,
    storia: Optional[str] = None,
    db: Any = None,
    paziente_id: Optional[str] = None,
) -> Any:
    """Promuove a P2 le voci anamnesi: catalogo prima, altrimenti atomi APR attestati.

    Gli atomi senza regola catalogo diventano P2 ``apr_atom:…`` (voce IT evidence-gated).
    Header/spazzatura e sintomi acuti nudi non vengono promossi.
    """
    if not isinstance(codici, list):
        return codici
    storia_txt = str(storia or anamnesi_baseline_testo_da_soap(soap)).strip()
    if not storia_txt:
        return codici
    voci_raw = estrai_righe_anamnesi_patologica(storia_txt)
    if not voci_raw:
        return codici
    voci = _atomizza_voci_apr_per_p2(voci_raw)
    if not voci:
        return codici

    out = list(codici)
    n_coll = conta_colloqui_paziente(db, paziente_id) if db and paziente_id else 2
    primo_contatto = n_coll <= 1
    existing_rules: set[str] = set()
    for item in out:
        if not isinstance(item, dict):
            continue
        rname = str(item.get("baseline_rule_name") or "").strip()
        if rname:
            existing_rules.add(rname)
        rule = _regola_per_codice_baseline(item)
        if rule:
            existing_rules.add(str(rule.get("name") or ""))

    for frase in voci:
        if _voce_e_meta_operatore_o_codice_nudo(frase):
            continue
        frase_clean = _pulisci_voce_anamnesi_patologica(frase)
        if not frase_clean or _voce_e_meta_operatore_o_codice_nudo(frase_clean):
            continue
        if _intervento_gia_coperto(out, frase_clean):
            continue
        # Stem già in griglia (confermati/riportati) → non ripropone Da verif
        stems_frase = _stems_icd_da_testo_anamnesi(frase) | _stems_icd_da_testo_anamnesi(
            frase_clean
        )
        if stems_frase and any(
            _stem_compatibile(
                str(c.get("codice_icd11") or c.get("codice") or ""),
                sc,
            )
            for c in out
            if isinstance(c, dict)
            for sc in stems_frase
        ):
            continue
        catalog_rule = _regola_catalogo_per_voce(frase_clean) or _regola_catalogo_per_voce(
            frase
        )
        if catalog_rule:
            rname = str(catalog_rule.get("name") or "")
            if rname in existing_rules:
                continue
            row = _row_from_rule(catalog_rule, frase_clean, primo_contatto=primo_contatto)
            en_cond = str(catalog_rule.get("condition") or row.get("condizione") or "")
            row["motivazione"] = frase_clean[:180]
            row["origine_codifica"] = "integrato_da_anamnesi_patologica"
            row["citazione_anamnesi"] = frase_clean[:180]
            row["termine_who_operatore"] = en_cond
        else:
            if not _atomo_apr_promuovibile_a_p2(frase_clean):
                continue
            row = _row_da_voce_anamnesi_patologica(
                frase_clean, primo_contatto=primo_contatto
            )
            rname = str(row.get("baseline_rule_name") or "")
            if rname in existing_rules:
                continue
        if _candidato_p2_gia_coperto_in_codici(out, row):
            existing_rules.add(rname)
            continue
        if not str(row.get("condizione") or "").strip():
            existing_rules.add(rname)
            continue
        if _voce_e_meta_operatore_o_codice_nudo(str(row.get("condizione") or "")):
            existing_rules.add(rname)
            continue
        try:
            from core.codici_esclusi_operatore import row_e_escluso, stems_esclusi_operatore

            if db and paziente_id and row_e_escluso(row, stems_esclusi_operatore(db, paziente_id)):
                existing_rules.add(rname)
                continue
        except Exception:
            pass
        out.append(row)
        existing_rules.add(rname)

    return out


def integra_baseline_da_storia_clinica(
    soap: Any,
    codici: Any,
    *,
    db: Any = None,
    paziente_id: Optional[str] = None,
) -> Any:
    """Aggiunge righe baseline dedotte da ``storia_clinica`` (catalogo + regola generale anamnesi)."""
    if not isinstance(codici, list) or not isinstance(soap, dict):
        return codici
    storia = anamnesi_baseline_testo_da_soap(soap)
    if not storia.strip():
        return codici
    out = list(codici)
    hits = _regole_che_matchano_storia(storia)
    if hits:
        existing_rules: set[str] = set()
        for item in out:
            if not isinstance(item, dict):
                continue
            rule = _regola_per_codice_baseline(item)
            if rule:
                existing_rules.add(str(rule.get("name") or ""))
        bilaterale = _ha_protesi_anca_bilaterale_in_storia(storia, hits)
        for rule, frase in hits:
            rname = str(rule.get("name") or "")
            if rname in existing_rules:
                continue
            if bilaterale and rname in ("coxartrosi", "protesi_anca_sinistra", "protesi_anca_destra"):
                if "protesi_anca_bilaterale" in existing_rules:
                    continue
                if rname != "protesi_anca_bilaterale":
                    continue
            # Solo atomo regola/frase match — vietato storia[:180] mash APR+meds.
            atom = (frase or "").strip() or str(rule.get("condition") or "").strip()
            row = _row_from_rule(rule, atom or rname, primo_contatto=False)
            en_cond = str(rule.get("condition") or row.get("condizione") or "")
            if frase:
                row["motivazione"] = str(frase)[:220]
                row["citazione_anamnesi"] = str(frase)[:220]
            row["termine_who_operatore"] = en_cond
            row["origine_codifica"] = "integrato_da_storia_clinica"
            if _candidato_p2_gia_coperto_in_codici(out, row):
                existing_rules.add(rname)
                continue
            # Stem già presenti (anche da [WHO:] / parentesi nella frase)
            stems_f = _stems_icd_da_testo_anamnesi(frase or "")
            code_r = str(row.get("codice_icd11") or "").strip().upper()
            if code_r and code_r not in ("N/D", "N/A"):
                stems_f.add(code_r.split("&")[0])
            if stems_f and any(
                _stem_compatibile(str(c.get("codice_icd11") or c.get("codice") or ""), sc)
                for c in out
                if isinstance(c, dict)
                for sc in stems_f
            ):
                existing_rules.add(rname)
                continue
            try:
                from core.codici_esclusi_operatore import row_e_escluso, stems_esclusi_operatore

                if db and paziente_id and row_e_escluso(row, stems_esclusi_operatore(db, paziente_id)):
                    existing_rules.add(rname)
                    continue
            except Exception:
                pass
            out.append(row)
            existing_rules.add(rname)

    out = integra_baseline_da_voci_anamnesi_patologica(
        soap, out, storia=storia, db=db, paziente_id=paziente_id
    )
    return integra_interventi_chirurgici_da_soap(soap, out)


def _intervento_gia_coperto(codici: List[dict], testo: str) -> bool:
    low = testo.lower()
    for item in codici:
        if not isinstance(item, dict):
            continue
        blob = " ".join(
            str(item.get(k) or "")
            for k in ("condizione", "motivazione", "descrizione_codice")
        ).lower()
        if low in blob or blob in low:
            return True
        rule = _regola_per_codice_baseline(item)
        if rule and re.search(str(rule.get("rx") or ""), testo, flags=re.IGNORECASE):
            return True
    return False


def _row_intervento_libero(testo: str) -> Dict[str, Any]:
    t = str(testo or "").strip()[:180]
    slug = re.sub(r"[^a-z0-9]+", "_", t.lower())[:48].strip("_") or "intervento"
    rname = f"intervento_libero:{slug}"
    return {
        "sezione_ui": "codici_soap",
        "condizione": f"History of surgery: {t[:100]}",
        "codice_icd11": "N/D",
        "descrizione_codice": "Surgical history (documented)",
        "baseline_rule_name": rname,
        "baseline_tipologia": "chirurgico",
        "tipo": "pregresso",
        "fonte_codifica": "baseline_master",
        "categoria": "Anamnesi remota",
        "confidenza": "media",
        "motivazione": t,
        "citazione_anamnesi": t,
        "termine_who_operatore": f"History of surgery: {t[:100]}",
        "vas_condizione": 0,
        "origine_codifica": "integrato_da_interventi_chirurgici",
        "stato_pipeline": "da_verificare_operatore",
    }


def integra_interventi_chirurgici_da_soap(soap: Any, codici: Any) -> Any:
    """Promuove interventi strutturati a P2 solo se matchano catalogo baseline (no N/D libero)."""
    if not isinstance(codici, list) or not isinstance(soap, dict):
        return codici
    interventi = interventi_chirurgici_da_soap(soap)
    if not interventi:
        return codici
    out = list(codici)
    existing_rules = {
        str(_regola_per_codice_baseline(c).get("name") or "")
        for c in out
        if isinstance(c, dict) and _regola_per_codice_baseline(c)
    }
    for testo in interventi:
        if _intervento_gia_coperto(out, testo):
            continue
        catalog_rule = _regola_catalogo_per_voce(testo)
        if not catalog_rule:
            # Intervento resta in SOAP S / elenco interventi — niente «History of surgery» N/D
            continue
        rname = str(catalog_rule.get("name") or "")
        if rname in existing_rules:
            continue
        row = _row_from_rule(catalog_rule, testo, primo_contatto=False)
        en_cond = str(catalog_rule.get("condition") or row.get("condizione") or "")
        row["motivazione"] = str(testo)[:220]
        row["citazione_anamnesi"] = str(testo)[:220]
        row["termine_who_operatore"] = en_cond
        row["origine_codifica"] = "integrato_da_interventi_chirurgici"
        if _candidato_p2_gia_coperto_in_codici(out, row):
            existing_rules.add(rname)
            continue
        out.append(row)
        existing_rules.add(rname)
    return out


def _step1_parsed_per_codici(
    clinical_source_json: Any,
    *,
    db: Any = None,
    colloquio_id: Any = None,
) -> Optional[dict]:
    if not clinical_source_json:
        return None
    try:
        from models.analisi import AnalisiModel

        return AnalisiModel._step1_parsed_da_clinical_source(
            clinical_source_json, db=db, colloquio_id=colloquio_id
        )
    except Exception:
        return None


def _merge_storia_clinica(soap_storia: str, step1_storia: str) -> str:
    a = str(soap_storia or "").strip()
    b = str(step1_storia or "").strip()
    if not a:
        return b
    if not b:
        return a
    na = " ".join(a.split()).lower()
    nb = " ".join(b.split()).lower()
    if na in nb:
        return b
    if nb in na:
        return a
    return f"{b}\n\n{a}" if len(b) >= len(a) else f"{a}\n\n{b}"


def soap_arricchito_per_codici(
    soap: Any,
    *,
    clinical_source_json: Any = None,
    db: Any = None,
    colloquio_id: Any = None,
    paziente_id: Optional[str] = None,
) -> dict:
    """
    SOAP di lavoro per pipeline Codici: integra ``storia_clinica`` da Step 1
    (anamnesi patologica remota) se assente o incompleta rispetto al colloquio.
    """
    if not isinstance(soap, dict):
        return {}
    out = copy.deepcopy(soap)
    step1 = _step1_parsed_per_codici(clinical_source_json, db=db, colloquio_id=colloquio_id)
    if not step1 and isinstance(out.get("_step1_parsed"), dict):
        step1 = out["_step1_parsed"]
    if not step1:
        return out
    try:
        from core.step1_soap_sync import _storia_clinica_da_estratto, resolve_compose_mode

        compose_mode = resolve_compose_mode(out, step1)
        storia_step1 = _storia_clinica_da_estratto(
            step1,
            compose_mode=compose_mode,
            db=db,
            paziente_id=paziente_id,
            colloquio_id=colloquio_id,
        )
        if storia_step1.strip():
            sub = out.setdefault("subjective", {})
            if not isinstance(sub, dict):
                sub = {}
                out["subjective"] = sub
            sc_att = str(sub.get("storia_clinica") or "").strip()
            sub["storia_clinica"] = _merge_storia_clinica(sc_att, storia_step1)
    except Exception:
        pass
    return out
