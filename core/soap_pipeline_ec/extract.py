# -*- coding: utf-8
"""
Step 1 EC — pre-processing, parsing, normalizzazione (LLM).

Trasforma grezzo ASR in JSON strutturato cronologico con clinical mapping.
Nessuna prosa SOAP.
"""

from __future__ import annotations

from typing import Any, Dict

from core.soap_pipeline_ec.adapters import normalized_to_extract
from core.soap_pipeline_ec.step1_normalize_schema import (
    normalize_step1_payload,
    normalized_has_content,
)

EXTRACT_SYSTEM = (
    "Sei un parser clinico su transcript de-identificati (osteopatia/referto). "
    "Compito: normalizzare il parlato in JSON strutturato MASSIMAMENTE completo. "
    "Preserva il racconto clinico del paziente (voce propria) oltre ai fatti. "
    "Non scrivi referti SOAP. Non inventi. Emetti SOLO JSON valido."
)


def build_extract_user_prompt(grezzo: str, *, evolutiva: bool = False) -> str:
    body = (grezzo or "").strip()
    if len(body) > 28000:
        body = body[:28000] + "\n[…troncato…]"
    evo = ""
    if evolutiva:
        evo = (
            "\nFollow-up: in sintomi_attuali privilegia ciò che è nuovo/cambiato oggi; "
            "timeline_anamnesi solo aggiunte non già note.\n"
        )
    return f"""STEP 1 — Pre-processing, parsing e normalizzazione del dato clinico.

OBIETTIVO: massimizzare i fatti clinici attestati NEL grezzo + il racconto del paziente in S.
Non inventare. Non omettere domini/eventi/indicazioni se detti.

══════════════════════════════════════════════════════════════════
1) FILTRO RUMORE E DIARIZZAZIONE
══════════════════════════════════════════════════════════════════
- Separa PAZIENTE vs TERAPISTA (speaker).
- Escludi solo digressioni sociali/cortesia/battute senza valore clinico.
- Conserva aneddoti se hanno valenza clinica (es. professione/voce dopo trauma, ADL).
- Indicazioni/esercizi del terapista → ragionamento_terapista / indicazioni_terapista, MAI in sintomi_attuali.
- Rumore: preprocessing.rumore_escluso max 5 etichette brevi.

══════════════════════════════════════════════════════════════════
2) RICOSTRUZIONE CRONOLOGICO-ANAMNESTICA (completa)
══════════════════════════════════════════════════════════════════
- timeline_anamnesi: TUTTI gli eventi attestati (traumi, interventi, fratture, patologie, trattamenti,
  referti) dal più remoto al più recente (ordine 1..N). Un evento = un oggetto.
- periodo: età/anno/mese se detti («a 17 anni», «gennaio 2024», «da un anno e mezzo»).
- Distretti bilaterali: lati diversi → oggetti separati con `lato`.
- tipo: trauma|intervento|frattura|lesione|patologia|trattamento|referto|farmaco|altro
- voce_paziente sull'evento: come lo racconta il paziente (1–2 frasi, attestato).

══════════════════════════════════════════════════════════════════
3) BIOMETRIA E PROFILO SISTEMICO
══════════════════════════════════════════════════════════════════
- biometria: eta, altezza, peso solo se detti.
- profilo_sistemico: farmaci, patologie croniche, comorbidità.

══════════════════════════════════════════════════════════════════
4) CLINICAL MAPPING + RACCONTO PAZIENTE (essenziale per S)
══════════════════════════════════════════════════════════════════
Per ogni sintomo/dominio:
- voce_paziente: **racconto attestato** (1–3 frasi nelle parole del paziente: onset, notte,
  lavoro, masticazione, lingua/voce, limitazioni ADL). Non stub telegraphici tipo «dolore cervicale».
- terminologia_clinica: traduzione osteopatica/clinica sintetica.
- hpi: elenco di fatti HPI distinti (durata, notte, FANS, path, impatto) se detti.
- socrates: riempi ogni slot attestato; lascia "" se non detto.
- Non inventare. Se incerto, privilegia voce_paziente fedele al grezzo.

══════════════════════════════════════════════════════════════════
5) SMISTAMENTO CONTENUTI (non SOAP, solo dati)
══════════════════════════════════════════════════════════════════
- sintomi_attuali: TUTTI i domini paziente-reported (cervicale, lombare, spalla, mano, masticazione,
  voce/lingua, anca, piede, …) non solo il motivo dominante.
- Motivo primario = distretto con durata/intensità/impatto attestati.
- reperti_esame_seduta / test_funzionali_seduta: SOLO reperti del TERAPISTA (palpazione, TART, test).
  Vietato mettere frasi paziente («io sento…», «mi dà fastidio…») in O.
- referti_strumentali: RM/TAC/rx con esito se detto (discopatia, capsulare…), non solo «RM».
- indicazioni_terapista: piano completo (carichi, tempi 24–48h, fisio, esercizi, FU, onde d'urto…).
- percorso_cure: iter (ortopedico, fisiatra, RM, fisio…).

Vietato: ICD, codici, prosa referto SOAP, titoli ###, meta «se riferito».
Non omettere eventi per brevità. Deduplica solo se davvero identici.
voce_paziente / evento: fino a ~80–120 parole se il racconto lo richiede (no romanzo).
{evo}
Schema JSON (radice step1_normalized):
{{
  "step1_normalized": {{
    "preprocessing": {{
      "turni_paziente_n": 0,
      "turni_terapista_n": 0,
      "rumore_escluso": []
    }},
    "timeline_anamnesi": [
      {{
        "ordine": 1,
        "periodo": "17 anni",
        "tipo": "trauma",
        "evento": "...",
        "lato": "",
        "voce_paziente": "...",
        "terminologia_clinica": "...",
        "speaker": "paziente"
      }}
    ],
    "biometria": {{"eta": "", "altezza": "", "peso": ""}},
    "profilo_sistemico": {{
      "farmaci": [],
      "patologie_croniche": [],
      "comorbidita": []
    }},
    "sintomi_attuali": [
      {{
        "dominio": "Cervicale",
        "lato": "",
        "voce_paziente": "...",
        "terminologia_clinica": "cervicalgia notturna con limitazione ROM",
        "socrates": {{
          "site": "", "onset": "", "character": "", "radiation": "",
          "associations": "", "timing": "", "exacerbating_relieving": "", "severity": ""
        }},
        "hpi": [],
        "speaker": "paziente"
      }}
    ],
    "percorso_cure": [],
    "reperti_esame_seduta": [],
    "referti_strumentali": [],
    "test_funzionali_seduta": [],
    "ragionamento_terapista": [],
    "indicazioni_terapista": [],
    "strategia_terapeutica": "",
    "fattori_aggravanti": [],
    "fattori_allevianti": []
  }}
}}

TRASCRITTO:
\"\"\"
{body}
\"\"\"
"""


def extract_from_llm_raw(raw: str) -> Dict[str, Any]:
    """Ritorna extract flat (per compile) + step1_normalized embedded."""
    normalized = normalize_step1_payload(raw)
    if not normalized_has_content(normalized):
        # fallback: prova schema legacy S/O/A/P
        from core.soap_pipeline_ec.schema import normalize_extract_payload

        legacy = normalize_extract_payload(raw)
        from core.soap_pipeline_ec.adapters import legacy_extract_to_normalized

        normalized = legacy_extract_to_normalized(legacy)
    return normalized_to_extract(normalized)
