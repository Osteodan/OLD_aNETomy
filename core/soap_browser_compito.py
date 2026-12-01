# -*- coding: utf-8 -*-
"""
COMPITO corto + schema hint filled per path browser_grezzo.

Separato da soap_browser_path per non perdere il testo in race di edit.
Niente REGOLE CLINICHE ED ESTRAZIONE (RIGIDE). Niente campi schema "".
"""
from __future__ import annotations

from typing import Any, Dict

BROWSER_SYSTEM_PROMPT_MAX_CHARS = 2800

BROWSER_COMPITO = """COMPITO:
Estrai SOAP completa dal colloquio; non inventare; non omettere.
S: voce paziente; descrizione_sintomi in 2-4 paragrafi di prosa continua completa (motivo, onset, decorso, concomitanti, impatto). Parole separate da spazi (mai concatenare). Vietati bullet/etichette a distretto (- Cervicale:, Cervicale:, - Spalla:) e loop/ripetizioni. Sintomi attuali e anamnesi remota separati; APR/traumi remoti in storia_clinica.
storia_clinica: bullet atomici completi (un fatto clinico per riga, frase autonoma). Vietati frammenti/timing orfani (Cinque anni, Molti anni fa, Ha effettuato), meta (Nessuna specificata, Non ricostruita) e dialogo terapista; se manca il dettaglio ometti la riga.
O: solo esame in seduta; scrivi per esteso, evita abbreviazioni non espanse (ROM, ATM, TART, DS, HRV).
A/ICD: solo problemi attivi di seduta; traumi/cure remote non in A/ICD attivi. vah/PHS e vas_condizione solo se numerici nel grezzo (non inventare 0). Nessun mapping distretto sbagliato.
Codici: ICD da S/anamnesi; ICF da O/DS; allinea a problemi_clinici.
P: indicazioni terapista; mobilizzazione assistita se paziente collabora/segue, passiva solo se arto inerte.
Ogni frase nei campi JSON deve essere sintatticamente completa: non troncare a meta parola o frase.
Niente simboli $ ne ~. SOLO JSON compilato (campi stringa non vuoti se il fatto e attestato).
Sei un Medical Scribe in osteopatia e fisioterapia. Testo de-identificato: solo fatti clinici."""

BROWSER_COMPITO_RETRY = """COMPITO (riprova - risposta precedente incompleta, troppo sintetica o vuota):
Compila TUTTI i campi SOAP attestati nel colloquio. Non restituire stringhe vuote ne JSON scheletrico.
S = prosa continua ricca (2-4 paragrafi), spazi tra parole, senza bullet/etichette a distretto ne loop; tutti i sintomi attestati; anamnesi remota separata.
storia_clinica = bullet atomici completi (niente frammenti Cinque anni/Ha effettuato/Nessuna specificata/Non ricostruita).
O = esame per esteso (no abbreviazioni non espanse); A/ICD = solo problemi attivi (traumi remoti fuori); vah/vas solo se attestati; P = indicazioni terapista (assistita se collabora).
Frasi JSON complete (niente troncamenti a meta parola/frase).
SOLO JSON filled (analisi_soap + classificazione_icd). Niente $ / ~.
Sei un Medical Scribe in osteopatia e fisioterapia."""

BROWSER_JSON_SCHEMA_HINT = """
SCHEMA JSON (riempi se attestato - non lasciare ""):

{
  "analisi_soap": {
    "subjective": {
      "descrizione_sintomi": "stringa non vuota se attestato - motivo + sintomi",
      "storia_clinica": "bullet APR completi (un fatto/riga; no stub timing/meta)",
      "fattori_aggravanti": "stringa non vuota se attestato",
      "fattori_allevianti": "stringa non vuota se attestato",
      "medicazioni_attuali": "stringa non vuota se attestato"
    },
    "objective": {
      "limitazioni_funzionali": "stringa non vuota se attestato",
      "fattori_rischio": "stringa non vuota se attestato",
      "segni_clinici": "stringa non vuota se attestato",
      "osservazioni_esame": ["es. se detti in seduta"]
    },
    "assessment": {
      "vah": null,
      "vas_medio": null,
      "priorita_clinica": "stringa non vuota se attestato",
      "problemi_clinici": [{"problema_n": 1, "descrizione": "es. cervicale dx", "tipo": "attuale"}],
      "valutazione_interpretativa": {"sintesi_interpretativa": "stringa non vuota se attestato"},
      "ipotesi_diagnostiche": []
    },
    "plan": {
      "interventi_in_seduta": ["es. se indicato dal terapista"],
      "esercizi_autocura": [],
      "esami_da_prescrivere": [],
      "monitoraggio_followup": [],
      "monitoraggio": "stringa non vuota se attestato",
      "numero_sedute": 0
    }
  },
  "classificazione_icd": [{"codice": "es. M54.2", "descrizione": "...", "tipo": "attuale", "vas_condizione": null}]
}

SOLO JSON. tipo problemi/codici: "attuale" | "pregresso".
vah/vas_condizione: numero 0-10 SOLO se attestato nel grezzo; altrimenti null (non inventare).
""".strip()

_BROWSER_SUBJECTIVE_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "descrizione_sintomi": {"type": "STRING"},
        "storia_clinica": {"type": "STRING"},
        "fattori_aggravanti": {"type": "STRING"},
        "fattori_allevianti": {"type": "STRING"},
        "medicazioni_attuali": {"type": "STRING"},
    },
    "required": ["descrizione_sintomi", "storia_clinica"],
}
_BROWSER_OBJECTIVE_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "limitazioni_funzionali": {"type": "STRING"},
        "fattori_rischio": {"type": "STRING"},
        "segni_clinici": {"type": "STRING"},
        "osservazioni_esame": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
}
_BROWSER_ASSESSMENT_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "vah": {"type": "NUMBER"},
        "vas_medio": {"type": "NUMBER"},
        "priorita_clinica": {"type": "STRING"},
        "problemi_clinici": {"type": "ARRAY", "items": {"type": "OBJECT"}},
        "valutazione_interpretativa": {"type": "OBJECT"},
        "ipotesi_diagnostiche": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
}
_BROWSER_PLAN_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "interventi_in_seduta": {"type": "ARRAY", "items": {"type": "STRING"}},
        "esercizi_autocura": {"type": "ARRAY", "items": {"type": "STRING"}},
        "esami_da_prescrivere": {"type": "ARRAY", "items": {"type": "STRING"}},
        "monitoraggio_followup": {"type": "ARRAY", "items": {"type": "STRING"}},
        "monitoraggio": {"type": "STRING"},
        "numero_sedute": {"type": "NUMBER"},
    },
}

BROWSER_RESPONSE_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "analisi_soap": {
            "type": "OBJECT",
            "properties": {
                "subjective": _BROWSER_SUBJECTIVE_SCHEMA,
                "objective": _BROWSER_OBJECTIVE_SCHEMA,
                "assessment": _BROWSER_ASSESSMENT_SCHEMA,
                "plan": _BROWSER_PLAN_SCHEMA,
            },
            "required": ["subjective", "objective", "assessment", "plan"],
        },
        "classificazione_icd": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "codice": {"type": "STRING"},
                    "descrizione": {"type": "STRING"},
                    "tipo": {"type": "STRING"},
                    "vas_condizione": {"type": "NUMBER"},
                },
            },
        },
    },
    "required": ["analisi_soap", "classificazione_icd"],
}


def build_browser_system_instruction(
    *,
    extra_context: str = "",
    include_followup_rules: bool = False,
    clearer_compito: bool = False,
    followup_block: str = "",
) -> str:
    compito = BROWSER_COMPITO_RETRY if clearer_compito else BROWSER_COMPITO
    parts = [compito.strip(), "", BROWSER_JSON_SCHEMA_HINT.strip()]
    if include_followup_rules and (followup_block or "").strip():
        parts.extend(["", followup_block.strip()])
    ctx = (extra_context or "").strip()
    if ctx:
        parts.extend(
            [
                "",
                "CONTESTO CARTELLA (opzionale, non inventare oltre il transcript):",
                ctx,
            ]
        )
    return "\n".join(parts)
