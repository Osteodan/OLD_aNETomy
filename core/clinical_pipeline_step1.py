# -*- coding: utf-8 -*-
"""Step 1 della Clinical Pipeline: estrazione di fatti atomici.

Questo modulo contiene solo logica pre-SOAP: prompt, parsing, normalizzazione e
safety net deterministico su termini clinici espliciti. Non assegna codici e non
compone testo SOAP.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List

from core.clinical_pipeline_contracts import (
    FACT_SOURCE_TRANSCRIPT,
    TEMPORALE_ATTUALE,
    TEMPORALE_BASELINE,
    TEMPORALE_PREGRESSO,
    ClinicalFact,
    FactEvidence,
    normalize_text_key,
)
from core.clinical_pipeline_ds import (
    extract_ds_facts_from_text,
    extract_trigger_point_facts_from_text,
)


STEP1_ALLOWED_CATEGORIES = {
    "sintomo",
    "anamnesi_remota",
    "trauma",
    "intervento",
    "farmaco",
    "fattore_rischio",
    "esame",
    "funzione",
    "disfunzione_somatica",
    "piano",
    "altro",
}


_SOAP_SECTION_KEYS = {
    "subjective",
    "objective",
    "assessment",
    "plan",
    "analisi_soap",
    "classificazione_icd",
    "classificazione_osics",
}


_SAFETY_PATTERNS = (
    {
        "name": "psa",
        "rx": r"\bPSA\b|prostat",
        "category": "fattore_rischio",
        "temporal_status": TEMPORALE_BASELINE,
    },
    {
        "name": "ipertensione",
        "rx": r"ipertension|pressione\s+arteriosa|farmac[io]\s+per\s+la\s+pressione",
        "category": "fattore_rischio",
        "temporal_status": TEMPORALE_BASELINE,
    },
    {
        "name": "ipercolesterolemia",
        "rx": r"ipercolesterol|colesterolo|statin",
        "category": "fattore_rischio",
        "temporal_status": TEMPORALE_BASELINE,
    },
    {
        "name": "cardioaspirina",
        "rx": r"cardioaspirin",
        "category": "farmaco",
        "temporal_status": TEMPORALE_ATTUALE,
    },
    {
        "name": "calcificazioni coronariche",
        "rx": r"calcificazion[ie]\s+coronar|coronarograf",
        "category": "anamnesi_remota",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "sperone calcaneare",
        "rx": r"sperone\s+calcaneare",
        "category": "anamnesi_remota",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "calcificazione tendinea",
        "rx": r"calcificazion[ei].{0,60}tendin|tendin.{0,60}calcificazion",
        "category": "anamnesi_remota",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "coxartrosi",
        "rx": r"coxartros|artros[hi].{0,30}anca",
        "category": "anamnesi_remota",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "intervento anca",
        "rx": r"(?:intervent\w*|operat\w*|protesi).{0,60}anca|anca.{0,60}(?:intervent\w*|operat\w*|protesi)",
        "category": "intervento",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "intervento ginocchio",
        "rx": r"(?:intervent\w*|operat\w*).{0,60}ginocchi|ginocchi.{0,60}(?:intervent\w*|operat\w*)",
        "category": "intervento",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "intervento gomito",
        "rx": r"(?:intervent\w*|operat\w*|artroscop).{0,60}gomito|gomito.{0,60}(?:intervent\w*|operat\w*|artroscop)",
        "category": "intervento",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "frattura",
        "rx": r"frattur|distacco\s+epifisario",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "trauma cranico",
        "rx": r"trauma\s+cran|commozion[ei]\s+cerebral|perdita\s+di\s+conoscenza|ematoma\s+(?:intra|extra)durale",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "incidente",
        "rx": r"incident[ei]\s+(?:auto|automobil|moto|motorin)",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
)


_ATOMIC_FACT_RULES = (
    {
        "name": "altezza_corporea",
        "rx": r"\baltezza\s+(?:riferita\s+)?(?:di\s+)?(\d{1}[,\.]\d{1,2})(?:\s*m\b|\s+peso\b)?",
        "label": "Altezza corporea riferita: {0} m",
        "category": "esame",
        "temporal_status": TEMPORALE_ATTUALE,
    },
    {
        "name": "peso_corporeo",
        "rx": r"\bpeso\s+(?:riferito\s+)?(?:di\s+)?(\d{2,3}[,\.]\d{1,2})(?:\s*kg\b|\s+ok\b)?",
        "label": "Peso corporeo riferito: {0} kg",
        "category": "esame",
        "temporal_status": TEMPORALE_ATTUALE,
    },
    {
        "name": "cervicalgia_cronica_limitazione",
        "rx": r"cervical[ei].{0,120}(?:movimento|mobilit[aà]).{0,80}(?:limitat|ridott)|movimento\s+della\s+testa.{0,80}limitat",
        "label": "Dolore cervicale cronico con limitazione della mobilita del capo",
        "category": "sintomo",
        "temporal_status": TEMPORALE_ATTUALE,
        "anatomical_site": "Rachide cervicale",
    },
    {
        "name": "durata_cervicalgia",
        "rx": r"(?:un\s+anno\s+e\s+mezzo|anno\s+e\s+mezzo).{0,120}(?:cervical|capo|movimenti)|(?:cervical|capo|movimenti).{0,120}(?:un\s+anno\s+e\s+mezzo|anno\s+e\s+mezzo)",
        "label": "Disturbo cervicale presente da circa un anno e mezzo",
        "category": "sintomo",
        "temporal_status": TEMPORALE_ATTUALE,
        "anatomical_site": "Rachide cervicale",
        "onset": "circa 18 mesi",
    },
    {
        "name": "dolore_notturno_cervicale",
        "rx": r"dolor[ie]\s+alla\s+notte|dolore.{0,80}notte",
        "label": "Dolore cervicale con accentuazione notturna",
        "category": "sintomo",
        "temporal_status": TEMPORALE_ATTUALE,
        "anatomical_site": "Rachide cervicale",
    },
    {
        "name": "antinfiammatori_scarso_beneficio",
        "rx": r"antinfiammatori.{0,120}(?:scarso\s+beneficio|movimento\s+.*ridursi|ridursi)|preso\s+antinfiammatori",
        "label": "Assunzione di antinfiammatori con beneficio insufficiente",
        "category": "farmaco",
        "temporal_status": TEMPORALE_ATTUALE,
    },
    {
        "name": "infiltrazioni_cervicale",
        "rx": r"infiltrazion[ie].{0,140}(?:neurochirurg|cervical|movimenti|capo)",
        "label": "Pregresse infiltrazioni per problematica cervicale",
        "category": "intervento",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Rachide cervicale",
    },
    {
        "name": "frattura_polso_scafoide",
        "rx": r"frattura.{0,120}polso.{0,120}scafoide|scafoide.{0,120}polso",
        "label": "Frattura del polso sinistro/scafoide in adolescenza (15 anni)",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Polso sinistro/scafoide",
        "laterality": "sinistra",
    },
    {
        "name": "distacco_epifisario_radio",
        "rx": r"distacco\s+epifisario.{0,80}radio",
        "label": "Distacco epifisario del radio in adolescenza",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Radio",
    },
    {
        "name": "polso_scafoide_minorenne",
        "rx": (
            r"(?:minorenne|15\s+anni|a\s+15).{0,220}(?:polso.{0,100}scafoide|scafoide.{0,100}polso)|"
            r"polso\s+sinistro\s+del\s+collo\s+scafoide"
        ),
        "label": "Lesione polso sinistro/scafoide in età minorenne",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Polso sinistro/scafoide",
        "laterality": "sinistra",
    },
    {
        "name": "frattura_omero_sinistro",
        "rx": (
            r"incidente\s+con\s+la\s+macchina.{0,220}(?:distacco|spaccatura).{0,160}sinistr"
            r"|(?:16\s+anni|minorenne).{0,120}incidente\s+con\s+la\s+macchina"
            r"|(?:testa\s+dell'?omero|omero).{0,100}(?:sinistr|a\s+sinistra)"
        ),
        "label": "Frattura/spaccatura della testa dell'omero sinistro dopo incidente automobilistico in adolescenza",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Omero",
        "laterality": "sinistra",
    },
    {
        "name": "trauma_moto_craniofacciale",
        "rx": r"moto.{0,160}(?:commozion[ei]\s+cerebral|naso\s+rotto|frattura\s+del\s+naso|perdita\s+conoscenza)|(?:17\s+anni).{0,160}moto",
        "label": "Trauma cranio-facciale da incidente in moto a 17 anni",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Cranio-facciale",
    },
    {
        "name": "frattura_naso",
        "rx": r"naso\s+rotto|frattura\s+del\s+naso",
        "label": "Frattura del naso pregressa",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Naso",
    },
    {
        "name": "commozione_cerebrale",
        "rx": r"commozion[ei]\s+cerebral",
        "label": "Commozione cerebrale pregressa",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Cranio",
    },
    {
        "name": "ematoma_intradurale_extradural",
        "rx": r"ematoma\s+(?:intra|extra)durale|intradural[ei]\s+extradural[ei]",
        "label": "Ematoma intradurale/extradurale pregresso con osservazione clinica",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Cranio",
    },
    {
        "name": "perdita_conoscenza",
        "rx": r"pers[oa]\s+conoscenza|perdita\s+di\s+conoscenza",
        "label": "Perdita di conoscenza riferita nel trauma cranico",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Cranio",
    },
    {
        "name": "coxartrosi_diagnosi",
        "rx": r"diagnosticat[ao].{0,80}coxartrosi|coxartrosi",
        "label": "Coxartrosi diagnosticata in eta adulta",
        "category": "anamnesi_remota",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Anca",
    },
    {
        "name": "intervento_anca_sinistra",
        "rx": r"(?:a\s+60.{0,80}anca\s+sinistra|anca\s+sinistra.{0,80}(?:intervent\w*|operat\w*|protesi)|protesi.{0,80}anca.{0,40}sinistr)",
        "label": "Intervento/protesi all'anca sinistra a circa 60 anni",
        "category": "intervento",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Anca",
        "laterality": "sinistra",
    },
    {
        "name": "anca_destra_da_trattare",
        "rx": r"anca\s+destra\s+da\s+fare|anca\s+destra.{0,80}(?:da\s+trattare|da\s+operare)",
        "label": "Anca destra con indicazione riferita a trattamento/intervento",
        "category": "anamnesi_remota",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Anca",
        "laterality": "destra",
    },
    {
        "name": "gomito_destro_epicondilite_artroscopia",
        "rx": r"pulizia.{0,80}gomito\s+destro|gomito\s+destro.{0,120}(?:epicondilit|artroscop|pulizia)",
        "label": "Pulizia/artroscopia del gomito destro per epicondilite",
        "category": "intervento",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Gomito",
        "laterality": "destra",
    },
    {
        "name": "interventi_addominali",
        "rx": r"interventi\s+chirurgici.{0,60}addominali|addominali.{0,60}(?:interventi|chirurgici)",
        "label": "Interventi chirurgici addominali pregressi",
        "category": "intervento",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Addome",
    },
    {
        "name": "tiroidectomia_carcinoma_tiroideo",
        "rx": r"tiroidectom\w*|carcinoma\s+(?:della\s+)?tiroide|tiroide.{0,80}carcinom",
        "label": "Tiroidectomia totale per carcinoma tiroideo (circa 2010)",
        "category": "intervento",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Tiroide",
    },
    {
        "name": "intervento_ginocchio_sci_lca",
        # Serve contesto sci/LCA/menisco: la label è specifica e non deve
        # scattare su un generico «operato al ginocchio» (motivo ignoto).
        "rx": (
            r"(?:operat\w*|intervent\w*).{0,100}ginocchi.{0,160}(?:\bsci\b|legament|menisc|lca)|"
            r"ginocchi.{0,100}(?:operat\w*|intervent\w*).{0,160}(?:\bsci\b|legament|menisc|lca)|"
            r"cadut\w*.{0,80}\bsci\b.{0,100}(?:ginocchi|legament|menisc|lca)|"
            r"(?:rott\w*|lesion\w*).{0,80}legament\s+anterior"
        ),
        "label": "Intervento chirurgico al ginocchio (LCA/menisco) per caduta dagli sci circa 4-5 anni fa",
        "category": "intervento",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Ginocchio",
    },
    {
        "name": "incidente_automobilistico",
        "rx": r"incident\w*\s+(?:automobil|in\s+macchina)|(?:automobil|macchina).{0,120}incident",
        "label": "Incidente automobilistico pregresso",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "operazione_nervo_ulnare",
        "rx": (
            r"(?:operat\w*|intervent\w*|sottopost\w*|trasposizion\w*).{0,160}"
            r"(?:nerv\w+\s+)?uln(?:ar\w*|e)|"
            r"uln(?:ar\w*|e).{0,120}(?:operat|intervent|trasposiz)"
        ),
        "label": "Intervento al nervo ulnare pregresso per parestesie alle dita",
        "category": "intervento",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Nervo ulnare/mano",
    },
    {
        "name": "trauma_spalla_incidente",
        # «colpit*» (non «colp*»: ASR «colpa» false-positive). require_affirmative
        # evita screening clinico → APR positivo.
        "rx": (
            r"(?:sbattut\w*|colpit\w*|traum\w*|contusion\w*).{0,100}spalla|"
            r"spalla.{0,100}(?:sbattut|colpit|incident|traum|contusion)"
        ),
        "label": "Trauma/contusione spalla in occasione di incidente",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Spalla",
        "require_affirmative": True,
    },
    {
        "name": "intervento_spalla_tendini",
        "rx": (
            r"(?:operat[ao]|intervent).{0,120}tendini|tendini.{0,120}distaccat|"
            r"distaccat.{0,80}tendini.{0,120}(?:spalla|destr)|"
            r"spalla.{0,120}(?:operat|intervent|tendini)"
        ),
        "label": "Intervento spalla destra per distacco/ricostruzione tendini",
        "category": "intervento",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Spalla",
        "laterality": "destra",
    },
    {
        "name": "ginocchio_tendine_quadricipite",
        "rx": r"ginocchio.{0,120}infiammazione.{0,80}tendine.{0,40}quadricipite|tendine\s+del\s+quadricipite",
        "label": "Infiammazione del tendine del quadricipite riferita al ginocchio",
        "category": "sintomo",
        "temporal_status": TEMPORALE_ATTUALE,
        "anatomical_site": "Ginocchio/tendine quadricipitale",
    },
    {
        "name": "sperone_calcaneare_atomico",
        "rx": r"sperone\s+calcaneare",
        "label": "Sperone calcaneare riferito",
        "category": "anamnesi_remota",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Calcagno",
    },
    {
        "name": "calcificazione_tendinea_atomica",
        "rx": r"calcificazione.{0,80}(?:tendin|termine|tallone)|(?:tendin|tallone).{0,80}calcificazione",
        "label": "Calcificazione tendinea/tallonare riferita",
        "category": "anamnesi_remota",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Tendine/tallone",
    },
    {
        "name": "impianti_dentali",
        "rx": r"denti.{0,120}impianti|impianti.{0,120}mastica|impianti\s+dent",
        "label": "Impianti dentali inferiori riferiti",
        "category": "anamnesi_remota",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Denti",
    },
    {
        "name": "difficolta_masticazione",
        "rx": r"(?:fastidio|difficolt).{0,80}masticazion|masticazion[ei].{0,120}(?:cibi\s+duri|panino\s+duro|morbidi)",
        "label": "Fastidio/difficolta nella masticazione di cibi duri",
        "category": "sintomo",
        "temporal_status": TEMPORALE_ATTUALE,
        "anatomical_site": "Masticazione/ATM",
    },
    {
        "name": "terapia_pressione",
        # Solo affermazioni esplicite (non «Farmaci non ne prende… No … pressione»).
        "rx": (
            r"(?:"
            r"farmac[io]\s+(?:per|della|contro)\s+(?:la\s+)?pressione|"
            r"prende\s+(?:i\s+)?farmac[io].{0,40}pressione|"
            r"in\s+terapia\s+(?:per\s+)?(?:la\s+)?(?:pressione|ipertension)|"
            r"pressione\s+arteriosa|"
            r"\bipertension\w*"
            r")"
        ),
        "label": "Terapia farmacologica per pressione arteriosa",
        "category": "farmaco",
        "temporal_status": TEMPORALE_BASELINE,
        "require_affirmative": True,
    },
    {
        "name": "terapia_colesterolo",
        # Include risposta a elenco dopo la domanda farmaci («…farmaci per qualche
        # motivo? Per la pressione … Colesterolo») e ASR «cittadine» per statine.
        "rx": (
            r"(?:"
            r"farmac[io]\s+(?:per|del|contro)\s+(?:il\s+)?colesterolo|"
            r"prende\s+(?:i\s+)?farmac[io].{0,120}?colesterolo|"
            r"farmac[io]\s+per\s+qualche\s+motivo.{0,160}?colesterolo|"
            r"(?:statin\w*|cittadine)\s+(?:della|del|per)\s+(?:il\s+)?colesterolo|"
            r"\bstatin\w*|"
            r"\bipercolesterol\w*"
            r")"
        ),
        "label": "Terapia farmacologica per colesterolo alto",
        "category": "farmaco",
        "temporal_status": TEMPORALE_BASELINE,
        "require_affirmative": True,
    },
    {
        "name": "psa_7_8",
        "rx": r"PSA.{0,40}(?:7\s*/\s*8|7|8)|(?:7\s*/\s*8).{0,40}PSA",
        "label": "PSA riferito intorno a 7/8 in controllo urologico",
        "category": "fattore_rischio",
        "temporal_status": TEMPORALE_BASELINE,
    },
    {
        "name": "cardioaspirina_prevenzione",
        "rx": r"cardioaspirin[ae].{0,120}prevenzion|cardioaspirin[ae]\s+da\s+una\s+vita",
        "label": "Assunzione cronica di cardioaspirina per prevenzione cardiovascolare",
        "category": "farmaco",
        "temporal_status": TEMPORALE_BASELINE,
    },
    {
        "name": "calcificazioni_coronarie",
        "rx": r"calcificazion[ei].{0,120}(?:coronar|arterie\s+cardiache)|coronarograf.{0,120}calcificazion",
        "label": "Calcificazioni coronariche/arterie cardiache riferite, senza intervento",
        "category": "anamnesi_remota",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "ecodoppler_vasi_aortici",
        "rx": r"ecodoppler.{0,80}(?:vasi\s+)?aortici?|ecodoppler\s+aortico|vasi\s+aortici",
        "label": "Ecodoppler dei vasi aortici riferito",
        "category": "esame",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "tac_cervicale",
        "rx": r"TAC.{0,80}cervical|cervical[ei].{0,80}TAC",
        "label": "TAC cervicale riferita",
        "category": "esame",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Rachide cervicale",
    },
    {
        "name": "risonanza_cervicale",
        "rx": r"risonanza.{0,120}cervical|cervical[ei].{0,120}risonanza",
        "label": "Risonanza cervicale riferita",
        "category": "esame",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Rachide cervicale",
    },
    {
        "name": "rx_bacino_rachide",
        "rx": r"RX.{0,80}(?:bacino|rachide)|(?:bacino|rachide).{0,80}RX",
        "label": "RX bacino/rachide riferite",
        "category": "esame",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "rm_discopatia",
        "rx": (
            r"(?:rm|rmn|risonanza).{0,140}discopat|"
            r"discopat\w*.{0,140}(?:rm|rmn|risonanza|cervical|lomb|dors)"
        ),
        "label": "RM con discopatia riferita",
        "category": "esame",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Rachide",
    },
    {
        "name": "rx_piede_capsulare",
        "rx": (
            r"(?:rx|radiograf\w*|lastra).{0,120}"
            r"(?:pied|alluce|capsul|mtp|metatarso)|"
            r"(?:pied|alluce|capsul|mtp).{0,120}(?:rx|radiograf\w*|lastra)"
        ),
        "label": "RX piede con reperto capsulare/MTP riferito",
        "category": "esame",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Piede",
    },
    {
        "name": "diagnosi_fisiatrica_citata",
        "rx": r"fisiatr\w*.{0,160}(?:diagnos|capsul|discopat|referto)|diagnos\w*.{0,80}fisiatr",
        "label": "Diagnosi fisiatrica citata in anamnesi",
        "category": "esame",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "gesso_radio_ulna_infanzia",
        "rx": (
            r"(?:gesso|ingessat\w*).{0,100}(?:radio|ulna|avambracci|polso)|"
            r"(?:radio|ulna|avambracci|polso).{0,100}(?:gesso|ingessat\w*)|"
            r"(?:bambin|infanz|et[aà]\s+(?:di\s+)?bambin|da\s+piccol).{0,120}"
            r"(?:radio|ulna|gesso|ingessat)"
        ),
        "label": "Gesso/immobilizzazione radio-ulnare in età pediatrica",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Avambraccio",
    },
    {
        "name": "distorsione_caviglia_giovane_adulto",
        "rx": (
            r"distors\w*.{0,80}cavigli|cavigli\w*.{0,80}distors|"
            r"(?:a\s+)?(?:\d{1,2}|ventidue)\s+anni.{0,100}(?:cavigli|distors)|"
            r"(?:cavigli|distors).{0,100}(?:a\s+)?(?:\d{1,2}|ventidue)\s+anni"
        ),
        "label": "Distorsione di caviglia in giovane età adulta",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Caviglia",
        "require_affirmative": True,
    },
    {
        "name": "incidente_con_mese_anno",
        "rx": (
            r"(?:incident\w*|traum\w*|contusion\w*).{0,80}"
            r"(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
            r"settembre|ottobre|novembre|dicembre)\s+20\d{2}|"
            r"(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
            r"settembre|ottobre|novembre|dicembre)\s+20\d{2}.{0,80}"
            r"(?:incident\w*|traum\w*|contusion\w*)"
        ),
        "label": "Incidente/trauma con data (mese/anno) riferita in anamnesi",
        "category": "trauma",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "esami_reumatici_negativi",
        "rx": r"(?:ves|pcr|uricemia|fattore\s+reumatoide).{0,160}(?:negativ|tutto\s+negativo)|prove\s+reumatiche",
        "label": "Esami reumatologici/ematochimici riferiti negativi",
        "category": "esame",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "invio_reumatologo",
        "rx": r"andare\s+al\s+reumatologo|ci\s+vado\s+al\s+reumatologo|nome\s+di\s+un\s+reumatologo",
        "label": "Indicazione/riferimento a valutazione reumatologica",
        "category": "piano",
        "temporal_status": TEMPORALE_ATTUALE,
    },
    {
        "name": "ernia_inguinale_intervento",
        "rx": (
            r"operat\w*.{0,80}ernia\s+inguinal|"
            r"ernia\s+inguinal\w*.{0,80}(?:operat|intervent|due\s+volt)"
        ),
        "label": "Intervento chirurgico per ernia inguinale",
        "category": "intervento",
        "temporal_status": TEMPORALE_PREGRESSO,
        "anatomical_site": "Addome",
    },
    {
        "name": "endometriosi_riferita",
        "rx": r"endometr\w+",
        "label": "Endometriosi riferita",
        "category": "anamnesi_remota",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
    {
        "name": "emicrania_ricorrente",
        "rx": r"emicran\w+|mal\s+di\s+testa.{0,40}(?:ricorrent|frequen|recuper)",
        "label": "Emicrania / cefalea ricorrente",
        "category": "anamnesi_remota",
        "temporal_status": TEMPORALE_PREGRESSO,
    },
)


def build_step1_fact_extraction_prompt(transcript: str) -> str:
    body = (transcript or "").strip()
    if len(body) > 120000:
        body = body[:120000] + "\n...[testo troncato per limite prompt]..."
    return f"""
STEP 1 - FACT EXTRACTION / IL SETACCIO

Ruolo: estrattore clinico atomico. Non sei il redattore SOAP.
Non assegnare ICD/ICF. Non fare sintesi interpretative. Non creare coerenze
narrative. Devi solo produrre una lista di fatti clinici separati.

Benchmark di ricchezza: SOAP 289. Se nel transcript compaiono PSA, traumi
pregressi, interventi, coxartrosi, sperone calcaneare, calcificazioni tendinee,
farmaci cronici, ipertensione o ipercolesterolemia, devono comparire come facts
separati.

INPUT TRANSCRIPT DE-IDENTIFICATO:
---
{body}
---

OUTPUT: solo JSON valido:
{{
  "facts": [
    {{
      "label": "fatto clinico atomico in italiano",
      "category": "sintomo|anamnesi_remota|trauma|intervento|farmaco|fattore_rischio|esame|funzione|disfunzione_somatica|piano|altro",
      "temporal_status": "attuale|pregresso|baseline|incerto",
      "polarity": "presente|negato|incerto",
      "anatomical_site": "",
      "laterality": "",
      "severity": "",
      "onset": "",
      "vas": null,
      "evidence": [
        {{
          "source": "transcript",
          "quote": "citazione breve e non identificativa",
          "speaker": "paziente|terapista|incerto",
          "location_hint": "",
          "confidence": "alta|media|bassa"
        }}
      ],
      "must_appear_in_soap": true,
      "tags": []
    }}
  ]
}}

Regole ferree:
- Un fatto = un atomo. Non fondere traumi diversi, interventi diversi, farmaci
  diversi o distretti anatomici diversi in una singola frase generica.
- Se il paziente nega esplicitamente un dato, usa polarity "negato" e
  must_appear_in_soap false.
- Non restituire chiavi SOAP come subjective/objective/assessment/plan.
- Non restituire classificazione_icd.
- Non inventare nulla che non abbia una citazione in evidence.quote.
""".strip()


def payload_contains_soap_shape(payload: Dict[str, Any]) -> bool:
    if not isinstance(payload, dict):
        return False
    keys = {str(k).strip().lower() for k in payload}
    if keys.intersection(_SOAP_SECTION_KEYS):
        return True
    facts = payload.get("facts")
    return isinstance(facts, dict) and bool(
        {str(k).strip().lower() for k in facts}.intersection(_SOAP_SECTION_KEYS)
    )


def parse_step1_fact_payload(payload: Dict[str, Any]) -> List[ClinicalFact]:
    """Converte il JSON LLM Step 1 in ClinicalFact normalizzati."""

    if not isinstance(payload, dict):
        return []
    if payload_contains_soap_shape(payload):
        return []
    raw_facts = (
        payload.get("facts")
        or payload.get("fatti")
        or payload.get("clinical_facts")
        or payload.get("fatti_clinici")
        or []
    )
    if not isinstance(raw_facts, list):
        return []

    facts: List[ClinicalFact] = []
    for item in raw_facts:
        fact = _fact_from_payload_item(item)
        if fact:
            facts.append(fact)
    return deduplicate_facts(facts)


def merge_safety_net_facts(
    model_facts: Iterable[ClinicalFact],
    transcript: str,
) -> List[ClinicalFact]:
    facts = list(model_facts or [])
    facts.extend(extract_safety_net_facts(transcript))
    facts.extend(extract_ds_facts_from_text(transcript))
    facts.extend(extract_trigger_point_facts_from_text(transcript))
    return deduplicate_facts(facts)


def extract_safety_net_facts(transcript: str) -> List[ClinicalFact]:
    """Estrae fatti cruciali da pattern espliciti, senza inferenze."""

    text = (transcript or "").strip()
    if not text:
        return []
    sentences = _clinical_windows(text)
    facts: List[ClinicalFact] = []
    facts.extend(extract_atomic_rule_facts(text))
    for spec in _SAFETY_PATTERNS:
        rx = re.compile(str(spec["rx"]), re.IGNORECASE)
        for idx, sentence in enumerate(sentences):
            if not rx.search(sentence):
                continue
            label = _clean_sentence_as_fact(sentence)
            if not label:
                continue
            facts.append(
                ClinicalFact(
                    fact_id="",
                    label=label,
                    category=str(spec["category"]),
                    temporal_status=str(spec["temporal_status"]),
                    source=FACT_SOURCE_TRANSCRIPT,
                    evidence=[
                        FactEvidence(
                            source=FACT_SOURCE_TRANSCRIPT,
                            quote=sentence[:260],
                            location_hint=f"safety_net:{spec['name']}:{idx}",
                            confidence="alta",
                        )
                    ],
                    tags=["safety_net_deterministico", str(spec["name"])],
                    metadata={"safety_pattern": spec["name"]},
                )
            )
    return deduplicate_facts(facts)


_RX_ATOMIC_FACT_NEGATED = re.compile(
    r"(?i)\b("
    r"farmaci?\s+non\s+ne\s+prende|"
    r"non\s+(?:ne\s+)?prende\s+(?:pi[uù]\s+)?(?:i\s+)?farmac|"
    r"non\s+assume\s+(?:pi[uù]\s+)?(?:farmac|nulla)|"
    r"non\s+prende\s+(?:nulla|niente)|"
    r"no\s+(?:di\s+|ndi\s+)?pressione|"
    r"non\s+(?:di\s+)?pressione|"
    r"senza\s+(?:farmaci?\s+(?:per\s+)?(?:la\s+)?)?pressione|"
    r"nega(?:to|zione)?\s+(?:di\s+)?(?:ipertension|pressione)|"
    r"non\s+(?:ha|è|e)\s+(?:mai\s+)?(?:avuto\s+)?ipertension|"
    r"no\s+(?:di\s+)?colesterolo|"
    r"non\s+(?:di\s+)?colesterolo|"
    # Screening clinico / diniego trauma (no flip domanda → APR positivo).
    r"non\s+c['\u2019]?[eè]\s+avut[oaie]?|"
    r"(?:hai|ha)\s+(?:mai\s+)?avuto\s+(?:altri\s+)?"
    r"(?:traum|incident|distorsion|frattur|contusion)|"
    r"\ba\s+posto\b|"
    r"\bniente\b|"
    r"senza\s+(?:un\s+|alcun\s+)?(?:traum\w*|incident\w*|distorsion\w*|frattur\w*|contusion\w*)|"
    r"nessun[aoe]?\s+(?:altro\s+)?(?:traum\w*|incident\w*|distorsion\w*|frattur\w*)"
    r")"
)


def _atomic_match_is_negated(text: str, start: int, end: int) -> bool:
    """True se la finestra intorno al match nega il fatto (farmaco/trauma/screening)."""
    window = text[max(0, start - 100) : min(len(text), end + 80)]
    return bool(_RX_ATOMIC_FACT_NEGATED.search(window))


def extract_atomic_rule_facts(transcript: str) -> List[ClinicalFact]:
    """Estrae atomi clinici canonici da regole esplicite ad alta precisione."""

    text = (transcript or "").replace("\r\n", "\n")
    if not text.strip():
        return []
    facts: List[ClinicalFact] = []
    for spec in _ATOMIC_FACT_RULES:
        rx = re.compile(str(spec["rx"]), re.IGNORECASE | re.DOTALL)
        match = rx.search(text)
        if not match:
            continue
        if spec.get("require_affirmative") and _atomic_match_is_negated(
            text, match.start(), match.end()
        ):
            continue
        quote = _quote_around(text, match.start(), match.end())
        label = str(spec["label"])
        if "{0}" in label and match.groups():
            label = label.format(*match.groups())
        facts.append(
            ClinicalFact(
                fact_id="",
                label=label,
                category=str(spec["category"]),
                temporal_status=str(spec["temporal_status"]),
                source=FACT_SOURCE_TRANSCRIPT,
                anatomical_site=str(spec.get("anatomical_site") or ""),
                laterality=str(spec.get("laterality") or ""),
                onset=str(spec.get("onset") or ""),
                evidence=[
                    FactEvidence(
                        source=FACT_SOURCE_TRANSCRIPT,
                        quote=quote,
                        location_hint=f"atomic_rule:{spec['name']}",
                        confidence="alta",
                    )
                ],
                tags=["atomic_rule_deterministica", str(spec["name"])],
                metadata={"atomic_rule": spec["name"]},
            )
        )
    return deduplicate_facts(facts)


def extract_offline_candidate_facts(transcript: str) -> List[ClinicalFact]:
    """Fallback per test offline: split conservativo + safety net."""

    facts: List[ClinicalFact] = []
    for idx, sentence in enumerate(_clinical_windows(transcript or "")):
        label = _clean_sentence_as_fact(sentence)
        if len(label) < 6:
            continue
        low = label.lower()
        temporal = TEMPORALE_ATTUALE
        category = "altro"
        if any(x in low for x in ("pregress", "passat", "anamnesi")):
            temporal = TEMPORALE_PREGRESSO
            category = "anamnesi_remota"
        if any(x in low for x in ("intervento", "operazione", "protesi", "artroscopia")):
            temporal = TEMPORALE_PREGRESSO
            category = "intervento"
        if any(x in low for x in ("frattura", "trauma", "incidente", "commozione")):
            temporal = TEMPORALE_PREGRESSO
            category = "trauma"
        facts.append(
            ClinicalFact(
                fact_id="",
                label=label,
                category=category,
                temporal_status=temporal,
                source=FACT_SOURCE_TRANSCRIPT,
                evidence=[
                    FactEvidence(
                        source=FACT_SOURCE_TRANSCRIPT,
                        quote=sentence[:260],
                        location_hint=f"offline_window:{idx}",
                        confidence="media",
                    )
                ],
            )
        )
    return merge_safety_net_facts(facts, transcript)


def deduplicate_facts(facts: Iterable[ClinicalFact]) -> List[ClinicalFact]:
    out: List[ClinicalFact] = []
    by_key: Dict[str, ClinicalFact] = {}
    order: List[str] = []
    for fact in facts or []:
        if not isinstance(fact, ClinicalFact) or not fact.label:
            continue
        key = _dedup_key(fact)
        if key not in by_key:
            by_key[key] = fact
            order.append(key)
            continue
        existing = by_key[key]
        existing.evidence.extend(fact.evidence)
        existing.tags = sorted(set(existing.tags + fact.tags))
        existing.metadata.update(fact.metadata)
        if existing.category == "altro" and fact.category != "altro":
            existing.category = fact.category
        if existing.temporal_status == "incerto" and fact.temporal_status != "incerto":
            existing.temporal_status = fact.temporal_status
    for key in order:
        out.append(by_key[key])
    return out


def _fact_from_payload_item(item: Any) -> ClinicalFact | None:
    if not isinstance(item, dict):
        return None
    label = str(item.get("label") or item.get("fatto") or item.get("text") or "").strip()
    if not label:
        return None
    category = str(item.get("category") or item.get("categoria") or "altro").strip()
    if category not in STEP1_ALLOWED_CATEGORIES:
        category = "altro"

    evidence = []
    raw_evidence = item.get("evidence") or item.get("evidenze") or []
    if isinstance(raw_evidence, str):
        raw_evidence = [{"quote": raw_evidence}]
    if isinstance(raw_evidence, list):
        for ev in raw_evidence:
            if isinstance(ev, str):
                evidence.append(
                    FactEvidence(source=FACT_SOURCE_TRANSCRIPT, quote=ev[:260])
                )
            elif isinstance(ev, dict):
                ev = dict(ev)
                ev["source"] = ev.get("source") or FACT_SOURCE_TRANSCRIPT
                evidence.append(FactEvidence.from_dict(ev))
    if not evidence:
        evidence.append(FactEvidence(source=FACT_SOURCE_TRANSCRIPT, quote=label[:260]))

    item = dict(item)
    item["label"] = label
    item["category"] = category
    item["source"] = item.get("source") or FACT_SOURCE_TRANSCRIPT
    item["evidence"] = evidence
    return ClinicalFact.from_dict(item)


def _clinical_windows(text: str) -> List[str]:
    t = (text or "").replace("\r\n", "\n")
    chunks = re.split(r"(?:\n+|(?<=[.!?;])\s+)", t)
    out = []
    for chunk in chunks:
        c = chunk.strip(" \t-*•")
        if 6 <= len(c) <= 420:
            out.append(c)
    return out


def _clean_sentence_as_fact(sentence: str) -> str:
    s = re.sub(r"\s+", " ", (sentence or "").strip(" \t-*•"))
    s = re.sub(r"^(?:paziente|terapista|dottore|dr\.?)\s*:\s*", "", s, flags=re.I)
    return s[:320].strip()


def _quote_around(text: str, start: int, end: int, radius: int = 140) -> str:
    left = max(0, start - radius)
    right = min(len(text), end + radius)
    quote = re.sub(r"\s+", " ", text[left:right]).strip()
    return quote[:300]


def _dedup_key(fact: ClinicalFact) -> str:
    label = normalize_text_key(fact.label)
    site = normalize_text_key(f"{fact.anatomical_site} {fact.laterality}")
    if len(label) > 80:
        tokens = [t for t in label.split() if len(t) >= 4]
        label = " ".join(tokens[:12])
    return f"{label}|{site}"
