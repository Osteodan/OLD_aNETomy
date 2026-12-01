# -*- coding: utf-8 -*-
"""
Criteri generali e contratti per sezione SOAP (SOAP-BUILD v2).

Consolida regole sparse (ATTR/O-01, NARR-SOAP, S-LAT, referto, evolutiva)
in un unico catalogo eseguibile. I moduli legacy restano implementazione;
questo modulo definisce **cosa** deve produrre l'analisi.

Gerarchia:
  BUILD-*  principi trasversali (pipeline, fonti, coerenza)
  S-* / O-* / A-* / P-*  vincoli per box (allineati a soap_step1_invariants)
  MODE-*   deroghe per archetype colloquio
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, FrozenSet, List, Optional, Tuple

# Re-export catalogo legacy per compatibilità test/log
try:
    from core.soap_step1_invariants import SOAP_STEP1_INVARIANTS
except Exception:
    SOAP_STEP1_INVARIANTS: Dict[str, str] = {}

try:
    from core.step1_soap_sync import STEP1_SOAP_SYNC_RULES

    _SYNC = STEP1_SOAP_SYNC_RULES
except Exception:
    _SYNC = {}


class SoapSection(str, Enum):
    SUBJECTIVE = "subjective"
    OBJECTIVE = "objective"
    ASSESSMENT = "assessment"
    PLAN = "plan"


# --- Criteri generali (BUILD-*) ---

BUILD_GENERAL_CRITERIA: Dict[str, str] = {
    "BUILD-01": (
        "Una sola logica di sezioni S/O/A/P per profilo (vedi docs/SOAP_PROFILI_REGOLE.md). "
        "Pipeline default produzione: grezzo → SOAP Gemini (direct) → polish/scrub → persist; "
        "alternativa opt-in: Step 1 strutturato → compila → validazione → polish. "
        "Niente merge implicito LLM+compila senza regole di precedenza."
    ),
    "BUILD-02": (
        "Con pipeline Step 1-first: Step 1 è la fonte strutturata primaria "
        "(`estratto_strutturato`, `clinical_facts`) e va persistito (anche degraded) prima del save. "
        "Con pipeline direct: la SOAP Gemini è la fonte primaria; il referto a sezioni "
        "ANAMNESI/O/A/P si ricostruisce dalla SOAP."
    ),
    "BUILD-03": (
        "Il profilo di analisi (prima_visita / follow_up × live / referto / copia × "
        "standard / sportiva × direct / step1) determina **quali fonti** e **cosa** "
        "è ammesso in ogni sezione — prima di compilare O o merge evolutivo. "
        "Catalogo: docs/SOAP_PROFILI_REGOLE.md."
    ),
    "BUILD-04": (
        "Costruzione semantica (cosa va in S/O/A/P) separata da polish (NARR-SOAP: registro, "
        "punteggiatura). Il formatter referto O non deve inventare reperti da testo piano/evoluzione."
    ),
    "BUILD-05": (
        "Coerenza cross-box: trend evolutivo, S e O non possono contraddirsi "
        "(es. peggioramento in S vs miglioramento in O)."
    ),
    "BUILD-06": (
        "Stato vuoto esplicito ammesso: O vuota se nessun reperto seduta né esito strumentale "
        "strutturato; vietati placeholder e loop ASR."
    ),
    "BUILD-07": (
        "Validazione pre-persist: ogni sezione passa validatori del contratto; errori bloccanti "
        "o sanificazione deterministica documentata (log regola)."
    ),
    "BUILD-08": (
        "Lateralità (S-LAT): nessuna propagazione dx/sx ambigua; chiarimenti pending o "
        "conferme master/baseline prima di scrivere lateralità in S/A."
    ),
    "BUILD-09": (
        "Codici: S/anamnesi → P1/P2; reperti O/DS → P3. Assessment allineato ai codici finali, "
        "non duplicazione integrale di S."
    ),
    "BUILD-10": (
        "Lock operatore: `sintomi_riferiti_operatore` impedisce riscrittura automatica di "
        "`descrizione_sintomi` (NARR-06)."
    ),
}

# Regole per box — merge invarianti legacy + BUILD
SOAP_BUILD_RULES: Dict[str, str] = {
    **BUILD_GENERAL_CRITERIA,
    **SOAP_STEP1_INVARIANTS,
    **_SYNC,
    # NARR-SOAP (sintesi)
    "NARR-01": "Registro referto clinico; no dialogo verbatim.",
    "NARR-02": "Depura ASR/junk e leak titoli sezione.",
    "NARR-05": "Forma per box: S prosa; O bullet distretto:reperto; A giudizio; P azioni.",
    # S-LAT (sintesi)
    "S-LAT-04": "Con lateralità pending/ambigua: no inventare dx/sx.",
    "S-LAT-05": "Distretto bilaterale senza conferma → chiarimento pending.",
    # Modalità colloquio
    "MODE-LIVE-01": (
        "Seduta live: O solo da `reperti_obiettivi_terapista` + ROM/test osservati in seduta."
    ),
    "MODE-EVO-01": (
        "Evolutiva: S/A descrivono delta vs N-1; O accoda **solo** nuovi reperti seduta, "
        "non refill da `evoluzione_rispetto_seduta_precedente` generica."
    ),
    "MODE-REF-01": (
        "Referto integrato: S dal preambolo operatore; esiti RM/gait in bucket esami/storia; "
        "O da esiti strumentali strutturati, **non** da § piano terapeutico referto."
    ),
    "MODE-REF-02": (
        "Referto integrato senza palpazione: `reperti_obiettivi_terapista` vuoto → "
        "O non riempita con testo piano/evoluzione (O-01)."
    ),
    "MODE-PRIMO-01": "Primo colloquio: baseline S; categorizzazione A «persistenti» vuota (A-02).",
    "MODE-COP-01": (
        "Copia operatore: bootstrap Step 1 da transcript ANAMNESI/OBIETTIVO/PLAN "
        "(bridge + reconcile + sanitize), non estratto LLM grezzo."
    ),
    "S-COP-01": (
        "Copia operatore: `storia_clinica` e `descrizione_sintomi` da parse deterministica "
        "del transcript; `sintomi_riferiti_operatore=True` (lock NARR-06)."
    ),
    "MODE-COP-02": (
        "Copia operatore: O da `reperti_obiettivi_terapista` Step 1 (palpazione/ROM in seduta)."
    ),
    "P-COP-01": "Copia operatore: P da `piano_esplicito` se plan vuoto.",
    "EVO-SOP-01": (
        "Salvataggio S con lock operatore: allinea `step1_clinical_extract_json` e baseline "
        "evolutiva successiva (anamnesi, comorbidità, esami, iter, sintomi)."
    ),
}

# Ordine canonico fasi finalizzazione (sostituisce accretion implicito in analisi.py)
BUILD_PIPELINE_PHASES: Tuple[str, ...] = (
    "classify",  # archetype colloquio
    "builders",  # costruzione sezione per MODE
    "enforce",  # applica contratti semantici (es. O referto)
    "validate",  # QA pre-persist
    "invariants",  # apply_compiled_soap_invariants
    "section_guards",  # normalize_soap_section_boundaries
    "objective_referto",  # pulisci osservazioni_esame (solo se O valida)
    "disfunzioni_sync",  # DS da note esame
    "core_anamnesi",  # master + core S
    "memoria_anamnestica",  # anamnesi stabile operatore (profilo paziente) → S
    "codici",  # normalizza codici sessione
    "narrativa",  # finalizza_narrazione_soap
    "anamnesi_operatore",  # rete di sicurezza: voci profilo paziente non filtrabili
)


@dataclass(frozen=True)
class SectionContract:
    """Contratto eseguibile per un box SOAP."""

    section: SoapSection
    allowed_step1_keys: FrozenSet[str] = frozenset()
    forbidden_step1_keys: FrozenSet[str] = frozenset()
    allowed_empty: bool = False
    description: str = ""


_SECTION_CONTRACTS: Dict[SoapSection, SectionContract] = {
    SoapSection.SUBJECTIVE: SectionContract(
        section=SoapSection.SUBJECTIVE,
        allowed_step1_keys=frozenset(
            {
                "sintomi_attuali",
                "sintomi_invariati_rispetto_baseline",
                "storia_recente_problema_attuale",
                "anamnesi_patologica_remota",
                "farmaci_comorbidita_fattori_rischio",
                "esami_referti_citati",
            }
        ),
        forbidden_step1_keys=frozenset(
            {
                "reperti_obiettivi_terapista",
                "piano_esplicito",
                "evoluzione_rispetto_seduta_precedente",
            }
        ),
        allowed_empty=False,
        description="Voce paziente + baseline; no reperti terapista né piano (ATTR-01, S-*).",
    ),
    SoapSection.OBJECTIVE: SectionContract(
        section=SoapSection.OBJECTIVE,
        allowed_step1_keys=frozenset(
            {
                "reperti_obiettivi_terapista",
                "esami_referti_citati",  # solo modalità referto, come esiti strumentali
            }
        ),
        forbidden_step1_keys=frozenset(
            {
                "piano_esplicito",
                "evoluzione_rispetto_seduta_precedente",
                "sintomi_attuali",
                "anamnesi_patologica_remota",
            }
        ),
        allowed_empty=True,
        description="Reperti seduta o esiti strumentali strutturati; O-01, MODE-*.",
    ),
    SoapSection.ASSESSMENT: SectionContract(
        section=SoapSection.ASSESSMENT,
        allowed_step1_keys=frozenset({"clinical_medical_reasoning"}),
        forbidden_step1_keys=frozenset(),
        allowed_empty=False,
        description="Giudizio clinico + problemi; no copia integrale S (A-01).",
    ),
    SoapSection.PLAN: SectionContract(
        section=SoapSection.PLAN,
        allowed_step1_keys=frozenset({"piano_esplicito"}),
        forbidden_step1_keys=frozenset({"reperti_obiettivi_terapista"}),
        allowed_empty=True,
        description="Azioni terapeuta / follow-up espliciti (P-01).",
    ),
}


def section_contract(section: SoapSection) -> SectionContract:
    return _SECTION_CONTRACTS[section]


@dataclass
class ValidationIssue:
    rule_id: str
    section: Optional[SoapSection]
    message: str
    severity: str = "error"  # error | warning


@dataclass
class SoapBuildReport:
    mode: str = ""
    phases_run: List[str] = field(default_factory=list)
    issues: List[ValidationIssue] = field(default_factory=list)
    enforced: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(i.severity == "error" for i in self.issues)
