# -*- coding: utf-8 -*-
"""
Catalogo **pattern clinici** per distribuzione P1 / P2 / P3.

Ogni voce ha:
  - ``pid``: identificativo pattern (PAT-*)
  - ``blocco``: ``p1`` | ``p2`` | ``p3`` | ``escluso_p2`` (forza P1, mai baseline)
  - ``categoria``: raggruppamento nosologico
  - ``descrizione``: testo per catalogo COD / prompt
  - ``rx``: regex opzionale sul blob codice/problema
  - ``icd_stems``: prefissi ICD-11 (MAIUSCOLO, senza spazi)
  - ``icf_stems``: prefissi ICF (minuscolo)
  - ``keywords``: sotto-stringhe (blob lower) — almeno una deve matchare se presenti
  - ``fonti``: fonte_codifica ammesse (opzionale filtro)

La funzione ``codice_corrisponde_pattern`` valuta un codice contro il catalogo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple

BloccoPattern = str  # p1 | p2 | p3 | escluso_p2


@dataclass(frozen=True)
class ClinPattern:
    pid: str
    blocco: BloccoPattern
    categoria: str
    descrizione: str
    rx: Optional[str] = None
    icd_stems: Tuple[str, ...] = ()
    icf_stems: Tuple[str, ...] = ()
    keywords: Tuple[str, ...] = ()
    fonti: Tuple[str, ...] = ()
    require_all_keywords: bool = False


def _kw(*words: str) -> Tuple[str, ...]:
    return words


# ---------------------------------------------------------------------------
# P1 — condizioni attuali / motivo seduta (anamnesi soggettiva)
# ---------------------------------------------------------------------------
_P1_SINTOMI_MUSCO: Tuple[ClinPattern, ...] = (
    ClinPattern(
        "PAT-P1-DOL-01", "p1", "dolore_muscolo_scheletrico",
        "Dolore muscolo-scheletrico attuale (distretto in consulto)",
        rx=r"(?i)\b(dolore|pain|algia|lombalgia|cervicalgia|gonalgia|"
        r"omalgia|torn|ache|soreness)\b",
    ),
    ClinPattern(
        "PAT-P1-DOL-02", "p1", "dolore_muscolo_scheletrico",
        "Dolore con pattern meccanico / posturale / in carico",
        rx=r"(?i)\b(mecanic|postur|in\s+carico|al\s+movimento|"
        r"flexion|extension|rotation|carico)\b",
    ),
    ClinPattern(
        "PAT-P1-RIG-01", "p1", "rigidita_limitazione",
        "Rigidità o limitazione articolare riferita dal paziente",
        rx=r"(?i)\b(rigidit[aà]|stiffness|bloccat|limitaz|ipomobil|"
        r"non\s+riesco\s+a|difficolt[aà]\s+(?:a|nel))\b",
    ),
    ClinPattern(
        "PAT-P1-ATM-01", "p1", "atm_masticazione",
        "Disfunzione ATM / masticazione / apertura bocca",
        rx=r"(?i)\b(atm|temporomandibol|mandibol|masticaz|apertura\s+bocca|"
        r"chewing|jaw\s+pain|trigemin)\b",
    ),
    ClinPattern(
        "PAT-P1-CEF-01", "p1", "cefalea",
        "Cefalea / mal di testa attuale",
        rx=r"(?i)\b(cefalea|mal\s+di\s+testa|headache|emicrania|migraine)\b",
    ),
    ClinPattern(
        "PAT-P1-NOT-01", "p1", "sintomo_notturno_attuale",
        "Sintomo notturno **attuale** (dolore/limitazione che disturba il sonno)",
        rx=r"(?i)\b(notturn|di\s+notte|durante\s+la\s+notte|risvegl|"
        r"sleep\s+disturb)\b",
        keywords=_kw("dolore", "pain", "limit", "rigid", "alg"),
        require_all_keywords=False,
    ),
    ClinPattern(
        "PAT-P1-ESAC-01", "p1", "esacerbazione",
        "Esacerbazione / riacutizzazione su distretto noto",
        rx=r"(?i)\b(esacerb|riacutizz|peggior|flare|recrudesc|"
        r"peggioramento|in\s+aumento)\b",
    ),
    ClinPattern(
        "PAT-P1-NUOV-01", "p1", "nuova_insorgenza",
        "Nuova insorgenza documentata",
        rx=r"(?i)\b(nuov[oa]|recent[ei]|da\s+poco|da\s+(\d+\s+)?(giorni|settimane|mesi)|"
        r"new\s+onset|started\s+(?:recently|last))\b",
    ),
    ClinPattern(
        "PAT-P1-ICF-01", "p1", "icf_paziente",
        "ICF da limitazione **riferita** dal paziente (S)",
        icf_stems=("d4", "d5", "d6", "d7", "d8", "d9", "b1", "b2", "b7"),
        fonti=("icf_paziente", "sintomi_anamnesi", ""),
    ),
    ClinPattern(
        "PAT-P1-VERT-01", "p1", "vertigini_attuali",
        "Vertigini / capogiri attuali",
        rx=r"(?i)\b(vertigin|capogiro|dizziness|lightheaded)\b",
    ),
    ClinPattern(
        "PAT-P1-DISP-01", "p1", "dispnea_attuale",
        "Dispnea / fiato corto attuale",
        rx=r"(?i)\b(dispnea|fiato\s+corto|shortness\s+of\s+breath|dyspnea)\b",
    ),
    ClinPattern(
        "PAT-P1-EDEM-01", "p1", "edema_attuale",
        "Edema / gonfiore attuale",
        rx=r"(?i)\b(edema|gonfiore|swelling|accumulo\s+di\s+liquidi)\b",
    ),
)

# ---------------------------------------------------------------------------
# escluso_p2 — mai baseline (forza P1)
# ---------------------------------------------------------------------------
_P1_ESCLUSIONI_P2: Tuple[ClinPattern, ...] = (
    ClinPattern(
        "PAT-EX-PAR-01", "escluso_p2", "parestesia_transitoria",
        "Parestesia / intorpidimento / formicolio / numbness",
        rx=r"(?i)\b(parestes\w*|intorpid\w*|numbness|formicol\w*|addorment\w*|"
        r"tingling|pins\s+and\s+needles)\b",
    ),
    ClinPattern(
        "PAT-EX-EPIS-01", "escluso_p2", "episodio_transitorio",
        "Sintomo episodico / transitorio / in decubito / durante il sonno (senza cronica)",
        rx=r"(?i)\b(transitor\w*|episod\w*|in\s+decubito|durante\s+il\s+sonno|"
        r"posizional|al\s+alzarsi)\b",
    ),
    ClinPattern(
        "PAT-EX-MIG-01", "escluso_p2", "migliorato_risolto",
        "Sintomo migliorato / attenuato / risolto / non più presente",
        rx=r"(?i)\b(migliorat\w*|attenuat\w*|risolt\w*|non\s+pi[uù]\s+present\w*|"
        r"scomparso|passato|guarito)\b",
    ),
    ClinPattern(
        "PAT-EX-ACU-01", "escluso_p2", "episodio_acuto_risolto",
        "Episodio acuto già risolto o in remissione",
        rx=r"(?i)\b(episodio\s+acuto|attacco\s+acuto|crisi\s+(?:passata|risolta)|"
        r"remissione|in\s+remissione)\b",
    ),
)

# ---------------------------------------------------------------------------
# P2 — baseline cronica / pregresso stabile
# ---------------------------------------------------------------------------
_P2_COMORB_CARDIO: Tuple[ClinPattern, ...] = (
    ClinPattern(
        "PAT-P2-HTN-01", "p2", "comorbilita_cardiovascolare",
        "Ipertensione arteriosa",
        rx=r"(?i)\b(ipertensione|hypertension|pressione\s+alta|"
        r"hypertensive\s+disorder|high\s+blood\s+pressure)\b",
        icd_stems=("BA00", "BA0"),
    ),
    ClinPattern(
        "PAT-P2-CHOL-01", "p2", "comorbilita_metabolica",
        "Ipercolesterolemia / dislipidemia",
        rx=r"(?i)\b(ipercolesterolemia|hypercholesterol\w*|colesterolo\s+alto|"
        r"dislipidem|statine|statin)\b",
    ),
    ClinPattern(
        "PAT-P2-DM-01", "p2", "comorbilita_metabolica",
        "Diabete mellito",
        rx=r"(?i)\b(diabete|diabetes\s+mellitus|glicemia|insulina|metformin|ozempic)\b",
        icd_stems=("5A1", "4A4"),
    ),
    ClinPattern(
        "PAT-P2-ARR-01", "p2", "comorbilita_cardiovascolare",
        "Aritmia cardiaca",
        rx=r"(?i)\b(aritmia|arrhythmia|fibrillazione|flutter|cardiac\s+arrhythmia)\b",
    ),
    ClinPattern(
        "PAT-P2-COR-01", "p2", "comorbilita_cardiovascolare",
        "Calcificazioni coronariche / cardiopatia ischemica storica",
        rx=r"(?i)\b(calcificaz\w*\s+coronar|coronar\w*\s+(?:artery|arteries)|"
        r"coronary\s+(?:artery\s+)?calcif|cardioaspirina|infarto\s+(?:precedente|passato)|"
        r"history\s+of\s+myocardial)\b",
    ),
)

_P2_COMORB_ALTRO: Tuple[ClinPattern, ...] = (
    ClinPattern(
        "PAT-P2-ALL-01", "p2", "allergia_cronica",
        "Rinite allergica / pollinosi / hay fever",
        rx=r"(?i)\b(rinite\s+allerg|pollinos|hay\s+fever|allergic\s+rhinitis|"
        r"allergica\s+stagionale|stagionale.*rinite)\b",
        icd_stems=("4A80", "CA08", "FA20"),
    ),
    ClinPattern(
        "PAT-P2-PSA-01", "p2", "urologia_cronica",
        "PSA elevato / ipertrofia prostatica",
        rx=r"(?i)\b(\bpsa\b|volume\s+prostatico|ipertrofia\s+prostatica|"
        r"elevated\s+prostate|prostate\s+enlargement)\b",
    ),
    ClinPattern(
        "PAT-P2-GAS-01", "p2", "gastroenterologia_cronica",
        "Gastrite / reflusso cronico / patologia digestiva stabile",
        rx=r"(?i)\b(gastrit|reflusso\s+gastro|gerd|colon\s+irritabile|"
        r"irritable\s+bowel)\b",
    ),
    ClinPattern(
        "PAT-P2-RESP-01", "p2", "patologia_respiratoria_cronica",
        "Asma / BPCO / patologia respiratoria cronica",
        rx=r"(?i)\b(asma|asthma|bpco|copd|bronchite\s+cronica|"
        r"respiratory\s+disease)\b",
    ),
    ClinPattern(
        "PAT-P2-TIRO-01", "p2", "endocrinologia_cronica",
        "Patologia tiroidea cronica",
        rx=r"(?i)\b(tiroide|thyroid|ipotiroid|ipertiroid|eutirox|levotirox)\b",
    ),
    ClinPattern(
        "PAT-P2-PSI-01", "p2", "patologia_psichiatrica_stabile",
        "Disturbo ansioso/depressivo in terapia stabilizzata",
        rx=r"(?i)\b(depression|ansia\s+(?:general|cronica)|anxiety\s+disorder|"
        r"disturbo\s+(?:ansioso|depressivo))\b",
    ),
    ClinPattern(
        "PAT-P2-ONCO-01", "p2", "anamnesi_oncologica",
        "Neoplasia pregressa / in remissione / follow-up oncologico",
        rx=r"(?i)\b(neoplasia|tumor|carcinoma|chemioterap|radioterap|"
        r"remissione\s+(?:oncolog|tumor)|history\s+of\s+(?:cancer|malignancy))\b",
    ),
    ClinPattern(
        "PAT-P2-OSTEO-01", "p2", "osteoporosi_metabolismo_osseo",
        "Osteoporosi / osteopenia",
        rx=r"(?i)\b(osteoporos|osteopenia|densitometria\s+(?:ossea|dexa))\b",
    ),
    ClinPattern(
        "PAT-P2-VAR-01", "p2", "patologia_vascolare_cronica",
        "Insufficienza venosa / varici / storia vascolare cronica",
        rx=r"(?i)\b(varic|insufficienza\s+venosa|venous\s+insufficiency|"
        r"stent\s+(?:carotideo|vascolare))\b",
    ),
    ClinPattern(
        "PAT-P2-REN-01", "p2", "nefrologia_cronica",
        "Insufficienza renale cronica / nefropatia",
        rx=r"(?i)\b(insufficienza\s+renale|nefropat|renal\s+(?:failure|disease|"
        r"insufficiency)|creatinina\s+cronica)\b",
    ),
    ClinPattern(
        "PAT-P2-TBC-01", "p2", "terapia_cronica",
        "Terapia cronica / farmaci di fondo (marker comorbidità)",
        rx=r"(?i)\b(terapia\s+cronica|farmaci\s+cronici|assume\s+(?:da\s+anni|"
        r"cronicamente)|in\s+terapia\s+per)\b",
        keywords=_kw(
            "ipertension",
            "diabet",
            "statine",
            "cardioaspirina",
            "metformin",
            "antiplatelet",
            "antiaggregant",
            "mugiaro",
        ),
    ),
)

_P2_ORTOP_POST: Tuple[ClinPattern, ...] = (
    ClinPattern(
        "PAT-P2-PRO-01", "p2", "protesi_dispositivo",
        "Protesi articolare / artroplastica (Z96/Z97)",
        rx=r"(?i)\b(protesi|prosthes|artroplast\w*|arthroplast\w*|"
        r"joint\s+replacement|hip\s+replacement|knee\s+replacement)\b",
        icd_stems=("Z96", "Z97"),
    ),
    ClinPattern(
        "PAT-P2-PRO-02", "p2", "protesi_dispositivo",
        "Stato post-protesi / post-intervento articolare",
        rx=r"(?i)\b(post[\-\s]?protes|post[\-\s]?intervent|status\s+post|"
        r"history\s+of.*(?:arthroplast|replacement|surgery))\b",
        keywords=_kw("anca", "hip", "ginocchio", "knee", "spalla", "shoulder", "hip"),
    ),
    ClinPattern(
        "PAT-P2-ART-01", "p2", "artrosi_cronica",
        "Artrosi / coxartrosi / gonartrosi cronica",
        rx=r"(?i)\b(coxartros|osteoarthr|artrosi|gonartros|"
        r"spondiloarth|spondilosi|discopatia\s+cronica)\b",
        icd_stems=("FA00", "FA01", "FA02"),
    ),
    ClinPattern(
        "PAT-P2-EPIC-01", "p2", "tendinopatia_storica",
        "Epicondilite / tendinopatia storica",
        rx=r"(?i)\b(epicondilit|tendinopatia\s+(?:cronica|storica)|"
        r"tennis\s+elbow|golf\s+elbow)\b",
    ),
    ClinPattern(
        "PAT-P2-SPER-01", "p2", "patologia_piede_cronica",
        "Sperone calcaneare / fascite plantare cronica",
        rx=r"(?i)\b(sperone\s+calcane|fascite\s+plantar|plantar\s+fasciitis|"
        r"heel\s+spur)\b",
    ),
)

_P2_TRAUMA_STORIA: Tuple[ClinPattern, ...] = (
    ClinPattern(
        "PAT-P2-FR-01", "p2", "frattura_storica",
        "Frattura pregressa (omero, polso, scafoide, naso…)",
        rx=r"(?i)\b(frattura|fracture|rottura\s+ossea|broken\s+(?:bone|wrist|arm))\b",
    ),
    ClinPattern(
        "PAT-P2-FR-02", "p2", "frattura_storica",
        "Frattura omero / testa dell'omero",
        rx=r"(?i)\b(omero\s+sinistr|testa\s+dell['’]?\s*omero|humerus)\b",
    ),
    ClinPattern(
        "PAT-P2-FR-03", "p2", "frattura_storica",
        "Frattura scafoide / polso",
        rx=r"(?i)\b(scafoide|scaphoid|polso\s+sinistr|wrist\s+fracture)\b",
    ),
    ClinPattern(
        "PAT-P2-FR-04", "p2", "frattura_storica",
        "Distacco epifisario radio",
        rx=r"(?i)\b(distacco\s+epifisario.*radio|radio.*distacco\s+epifisario|"
        r"epiphyseal\s+injury\s+of\s+radius)\b",
    ),
    ClinPattern(
        "PAT-P2-FR-05", "p2", "frattura_storica",
        "Frattura naso",
        rx=r"(?i)\b(frattura\s+del\s+naso|naso\s+rotto|nasal\s+fracture)\b",
    ),
    ClinPattern(
        "PAT-P2-TCE-01", "p2", "trauma_cranico_storico",
        "Trauma cranio-facciale / commozione cerebrale pregressa",
        rx=r"(?i)\b(trauma\s+cran(?:ico|io)|cranio[\-\s]?facciale|commozion[ei]\s+cerebral|"
        r"concussion|loss\s+of\s+consciousness|perdita\s+(?:di\s+)?coscienza)\b",
    ),
    ClinPattern(
        "PAT-P2-EMA-01", "p2", "trauma_cranico_storico",
        "Ematoma intracranico pregresso",
        rx=r"(?i)\b(ematoma\s+(?:intra|extra)durale|intracranial\s+hematoma)\b",
    ),
    ClinPattern(
        "PAT-P2-CHIR-01", "p2", "intervento_chirurgico",
        "Interventi chirurgici addominali / storici",
        rx=r"(?i)\b(intervent(?:o|i)\s+(?:chirurgic|addominal)|"
        r"abdominal\s+surgery|history\s+of\s+surgery|post[\-\s]?operatorio\s+(?:remoto|storico))\b",
    ),
)

_P2_ICD_CHRONIC: Tuple[ClinPattern, ...] = (
    ClinPattern(
        "PAT-P2-ICD-Z-01", "p2", "icd_stato_pregresso",
        "ICD Z-codes — stato post-procedura / presenza dispositivo",
        icd_stems=("Z87", "Z90", "Z91", "Z92", "Z93", "Z94", "Z95", "Z96", "Z97", "Z98"),
    ),
    ClinPattern(
        "PAT-P2-ICD-FA-01", "p2", "icd_artrosi",
        "ICD FA* — artrosi / patologia articolare degenerativa cronica",
        icd_stems=("FA0", "FA1", "FA2"),
    ),
    ClinPattern(
        "PAT-P2-FONTE-01", "p2", "fonte_baseline",
        "Fonte anamnesi master / prima seduta",
        fonti=("baseline_master", "prima_seduta_anamnesi", "core_anamnesi_baseline",
               "core_anamnesi_primo_colloquio"),
    ),
    ClinPattern(
        "PAT-P2-TEMP-01", "p2", "temporalita_cronica",
        "Marcatori temporali di cronica / pluriennalità",
        rx=r"(?i)\b(da\s+(?:anni|sempre|oltre|più\s+di\s+\d+\s+anni)|"
        r"pluriennale|cronica|cronico|in\s+anamnesi\s+remota|"
        r"in\s+storia\s+clinica|in\s+et[aà]\s+minor|da\s+minor|in\s+adolescenz|"
        r"in\s+infanzia|childhood|baseline|comorbidit)\b",
    ),
)

# ---------------------------------------------------------------------------
# P3 — valutazione obiettivo (O / DS / ICF terapista)
# ---------------------------------------------------------------------------
_P3_ICF_O: Tuple[ClinPattern, ...] = (
    ClinPattern(
        "PAT-P3-FONTE-01", "p3", "fonte_terapista",
        "Fonte icf_terapista / funzionamento_o_a / esame_obiettivo",
        fonti=("icf_terapista", "funzionamento_o_a", "esame_obiettivo"),
    ),
    ClinPattern(
        "PAT-P3-ORIG-01", "p3", "origine_ds",
        "Origine disfunzione somatica accorpata",
        fonti=(),
        keywords=_kw("accorpato_nodo_regione", "disfunzione_somatica", "ds_strutturata"),
    ),
    ClinPattern(
        "PAT-P3-ICF-B7-01", "p3", "icf_mobilita",
        "ICF B710–B779 — mobilità articolare / funzioni muscoloscheletriche",
        icf_stems=("b710", "b715", "b720", "b730", "b760", "b770", "b780"),
    ),
    ClinPattern(
        "PAT-P3-ICF-B2-01", "p3", "icf_dolore_o",
        "ICF B280 — dolore osservato / evocabile in seduta",
        icf_stems=("b280",),
        fonti=("icf_terapista", "funzionamento_o_a", "esame_obiettivo", ""),
    ),
    ClinPattern(
        "PAT-P3-ICF-D4-01", "p3", "icf_mobilita_o",
        "ICF D450–D499 — mobilità misurata dal terapista",
        icf_stems=("d450", "d455", "d460", "d470", "d475", "d480"),
        fonti=("icf_terapista", "funzionamento_o_a", ""),
    ),
    ClinPattern(
        "PAT-P3-DS-01", "p3", "testo_limitazione_o",
        "Limitazione funzionale da O (B710 accorpato DS)",
        rx=r"(?i)\b(limitazione\s+funzionale|b710|tc\s+max|"
        r"accorpato\s+nodo|disfunzione\s+somatica)\b",
    ),
    ClinPattern(
        "PAT-P3-ESAM-01", "p3", "reperto_esame",
        "Reperto palpatorio / ROM / test in motivazione O",
        rx=r"(?i)\b(palpaz|palpazione|mobilit[aà]|rom\b|range\s+of\s+motion|"
        r"test\s+(?:positivo|negativo)|rigidit[aà]|restrizione|"
        r"dolorabilit[aà]|asimmetria|ipomobil|blocco\s+articolare|"
        r"all['’]?\s*esame|in\s+sede\s+di\s+esame)\b",
        fonti=("icf_terapista", "funzionamento_o_a", "esame_obiettivo", ""),
    ),
    ClinPattern(
        "PAT-P3-ICF-B3-01", "p3", "icf_sensazione_o",
        "ICF B3* — funzioni sensoriali osservate",
        icf_stems=("b260", "b265", "b270", "b280"),
        fonti=("icf_terapista", "funzionamento_o_a", ""),
    ),
    ClinPattern(
        "PAT-P3-DIST-01", "p3", "distretti_anatomici_o",
        "Distretti tipici valutazione O (capsula, modulo, nodo master)",
        rx=r"(?i)\b(capsula\s+articolare|modulo\s+(?:occipito|podalico|scapolo|"
        r"costo|addomino)|nodo\s+master|tart\s+[0123]|tc\s+max)\b",
    ),
)

CLIN_PATTERN_CATALOG: Tuple[ClinPattern, ...] = (
    *_P1_ESCLUSIONI_P2,
    *_P1_SINTOMI_MUSCO,
    *_P2_COMORB_CARDIO,
    *_P2_COMORB_ALTRO,
    *_P2_ORTOP_POST,
    *_P2_TRAUMA_STORIA,
    *_P2_ICD_CHRONIC,
    *_P3_ICF_O,
)

_COMPILED: Dict[str, re.Pattern] = {}


def _compiled_rx(rx: str) -> re.Pattern:
    if rx not in _COMPILED:
        _COMPILED[rx] = re.compile(rx)
    return _COMPILED[rx]


def _stem_icd(codice: dict) -> str:
    raw = (
        codice.get("codice_icd11")
        or codice.get("codice_icf")
        or codice.get("codice_osics")
        or codice.get("codice")
        or ""
    )
    return str(raw).strip().upper().replace(" ", "")


def _stem_icf(codice: dict) -> str:
    raw = codice.get("codice_icf") or codice.get("codice") or ""
    return str(raw).strip().lower().replace(" ", "")


def _blob(codice: dict) -> str:
    return " ".join(
        str(codice.get(k) or "")
        for k in (
            "condizione",
            "descrizione_codice",
            "descrizione",
            "motivazione",
            "citazione_colloquio",
            "diagnosis",
            "origine_codifica",
            "fonte_codifica",
        )
    ).lower()


def _fonte(codice: dict) -> str:
    return str(codice.get("fonte_codifica") or "").strip().lower()


def _origine(codice: dict) -> str:
    return str(codice.get("origine_codifica") or "").strip().lower()


def pattern_match_codice(
    codice: dict,
    pattern: ClinPattern,
    *,
    blob: Optional[str] = None,
) -> bool:
    if not isinstance(codice, dict):
        return False
    b = blob if blob is not None else _blob(codice)
    fc = _fonte(codice)
    orig = _origine(codice)

    if pattern.fonti and fc not in pattern.fonti and orig not in pattern.fonti:
        # PAT-P3-ORIG usa keywords su origine nel blob
        if not any(f in b for f in pattern.fonti):
            if pattern.blocco != "p3" or pattern.pid != "PAT-P3-ORIG-01":
                return False

    if pattern.icd_stems:
        stem = _stem_icd(codice)
        if not any(stem.startswith(s.upper()) for s in pattern.icd_stems):
            if not pattern.rx and not pattern.keywords:
                return False
            elif pattern.rx or pattern.keywords:
                pass  # può matchare anche via testo
            else:
                return False
        else:
            return True

    if pattern.icf_stems:
        stem = _stem_icf(codice)
        if any(stem.startswith(s.lower()) for s in pattern.icf_stems):
            if pattern.fonti and fc not in pattern.fonti and fc != "":
                if fc in ("icf_terapista", "funzionamento_o_a", "esame_obiettivo"):
                    return True
                if pattern.blocco == "p1" and fc in ("icf_paziente", "sintomi_anamnesi"):
                    return True
                if pattern.blocco == "p3":
                    return True
            return True

    if pattern.pid == "PAT-P3-ORIG-01":
        return orig in ("accorpato_nodo_regione", "disfunzione_somatica", "ds_strutturata")

    if pattern.keywords:
        hits = [k.lower() in b for k in pattern.keywords]
        if pattern.require_all_keywords:
            if not all(hits):
                if not pattern.rx:
                    return False
        elif not any(hits):
            if not pattern.rx:
                return False

    if pattern.rx:
        return bool(_compiled_rx(pattern.rx).search(b))
    if pattern.fonti and fc in pattern.fonti:
        return True
    return False


def codici_match_blocco(codice: dict, blocco: BloccoPattern) -> List[ClinPattern]:
    """Tutti i pattern del blocco che matchano il codice."""
    b = _blob(codice)
    return [p for p in CLIN_PATTERN_CATALOG if p.blocco == blocco and pattern_match_codice(codice, p, blob=b)]


def codice_escluso_da_baseline(codice: dict) -> bool:
    """True se almeno un pattern ``escluso_p2`` matcha (COD-P1-02/03)."""
    return bool(codici_match_blocco(codice, "escluso_p2"))


def codice_e_baseline_cronica_catalogo(codice: dict) -> bool:
    """
    True se il codice descrive baseline P2 e **non** è escluso (transitorio/risolto).
    Sostituisce/estende ``codice_e_baseline_cronico_fallback``.
    """
    if not isinstance(codice, dict):
        return False
    if codice_escluso_da_baseline(codice):
        return False
    return bool(codici_match_blocco(codice, "p2"))


def codice_e_valutazione_o_catalogo(codice: dict) -> bool:
    return bool(codici_match_blocco(codice, "p3"))


def codice_e_attuale_sintomo_catalogo(codice: dict) -> bool:
    if codice_escluso_da_baseline(codice):
        return True
    return bool(codici_match_blocco(codice, "p1"))


def pattern_per_pid(pid: str) -> Optional[ClinPattern]:
    for p in CLIN_PATTERN_CATALOG:
        if p.pid == pid:
            return p
    return None


def catalogo_per_categoria() -> Dict[str, List[ClinPattern]]:
    out: Dict[str, List[ClinPattern]] = {}
    for p in CLIN_PATTERN_CATALOG:
        out.setdefault(p.categoria, []).append(p)
    return out


def genera_cod_regole_da_catalogo() -> Dict[str, str]:
    """Genera voci COD-* aggregate dal catalogo PAT-*."""
    regole: Dict[str, str] = {
        "COD-META-01": (
            "Catalogo pattern: ``core.codici_pattern_clinici_catalog`` — "
            f"{len(CLIN_PATTERN_CATALOG)} pattern PAT-* verificabili a runtime."
        ),
        "COD-P1-01": (
            "P1 (attuali): ICD-11 / ICF paziente da **S** — `fonte_codifica` "
            "`sintomi_anamnesi` o `icf_paziente`; `tipo`/`tipo_problema_suggested`: `attuale`."
        ),
        "COD-P1-02": (
            "P1: pattern **escluso_p2** (PAT-EX-*) — parestesia, episodio transitorio, "
            "in decubito, migliorato/risolto: **mai** baseline."
        ),
        "COD-P1-03": (
            "P1: sintomi muscolo-scheletrici attuali (PAT-P1-DOL/RIG/ATM/CEF/ESAC/NUOV) "
            "e ICF paziente (PAT-P1-ICF-01)."
        ),
        "COD-P2-01": (
            "P2 (baseline): comorbidità cardiometaboliche (PAT-P2-HTN/CHOL/DM/ARR/COR), "
            "allergie croniche, artrosi, protesi (PAT-P2-PRO/ART), trauma/storia chirurgica "
            "(PAT-P2-FR/TCE/CHIR), ICD Z/FA*, fonti baseline_master."
        ),
        "COD-P2-02": (
            "P2: `fonte_codifica` ammesse: `sintomi_anamnesi`, `icf_paziente`, "
            "`baseline_master`, `prima_seduta_anamnesi` — **mai** `icf_terapista`."
        ),
        "COD-P2-03": (
            "P2 **vietato** quando matcha PAT-EX-* (transitori, risolti, episodi acuti passati)."
        ),
        "COD-P3-01": (
            "P3 (O): `icf_terapista` / `funzionamento_o_a` (PAT-P3-FONTE-01); "
            "motivazione da **O** soltanto."
        ),
        "COD-P3-02": (
            "P3: DS accorpate (PAT-P3-ORIG/DS-01) → `origine_codifica: accorpato_nodo_regione`, "
            "ICF B710/B280/D450 (Tc max per distretto)."
        ),
        "COD-P3-03": (
            "P3: **vietato** ICD-11 e baseline; reperti palpatori/ROM (PAT-P3-ESAM-01)."
        ),
        "COD-SO-01": (
            "Separazione S/O: reperti palpatorii / test / ROM → **O** + P3; "
            "racconto paziente → **S** + P1/P2. Mai ICD-11 motivato solo da O."
        ),
        "COD-PC-01": (
            "`assessment.problemi_clinici[].tipo` allineato ai codici dello stesso "
            "`problema_n` dopo normalizzazione (transitorio → attuale, cronico → pregresso)."
        ),
        "COD-DEDUP-01": (
            "Un solo codice per **concetto clinico** (chiave PAT) per seduta: es. ipertensione "
            "da `sintomi_anamnesi` + `baseline_master` → una riga (preferisce ICD reale)."
        ),
    }
    by_cat = catalogo_per_categoria()
    idx = 1
    for cat, patterns in sorted(by_cat.items()):
        pids = ", ".join(p.pid for p in patterns[:8])
        extra = f" (+{len(patterns) - 8})" if len(patterns) > 8 else ""
        regole[f"COD-PAT-{idx:02d}"] = f"Categoria **{cat}**: {pids}{extra}."
        idx += 1
    return regole


def prompt_elenco_pattern_per_blocco() -> str:
    """Elenco compatto PAT per prompt Gemini."""
    lines: List[str] = []
    for blocco, titolo in (
        ("escluso_p2", "Mai baseline (→ P1)"),
        ("p1", "P1 — attuali"),
        ("p2", "P2 — baseline"),
        ("p3", "P3 — valutazione O"),
    ):
        items = [p for p in CLIN_PATTERN_CATALOG if p.blocco == blocco]
        if not items:
            continue
        lines.append(f"**{titolo}** ({len(items)} pattern):")
        for p in items:
            lines.append(f"  - `{p.pid}` ({p.categoria}): {p.descrizione}")
        lines.append("")
    return "\n".join(lines).strip()
